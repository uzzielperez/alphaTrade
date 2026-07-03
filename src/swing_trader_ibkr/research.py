"""Real-price research with lightweight multi-agent scoring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf

from swing_trader_ibkr.memo import MemoConfig


@dataclass(frozen=True)
class AgentScore:
    ticker: str
    close: float
    technical_score: int
    momentum_score: int
    risk_score: int
    conviction: int
    action: str
    entry_zone: str
    invalidation: str
    size_pct: int
    notes: str


def _close_series(df: pd.DataFrame) -> pd.Series:
    """Return a 1D close-price series across yfinance output shapes."""
    close = df["Close"]
    if isinstance(close, pd.DataFrame):
        # Multi-index or grouped output can yield a 2D frame for Close.
        close = close.iloc[:, 0]
    if not isinstance(close, pd.Series):
        close = pd.Series(close)
    return close.astype(float)


def _rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))
    return rsi.fillna(50)


def fetch_price_history(tickers: list[str], lookback_days: int = 180) -> dict[str, pd.DataFrame]:
    out: dict[str, pd.DataFrame] = {}
    for ticker in tickers:
        df = yf.download(ticker, period=f"{lookback_days}d", auto_adjust=True, progress=False)
        if df.empty:
            continue
        out[ticker] = df
    return out


def _technical_agent(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    ma20 = close.rolling(20).mean().iloc[-1]
    ma50 = close.rolling(50).mean().iloc[-1]
    last = float(close.iloc[-1])
    rsi14 = float(_rsi(close, 14).iloc[-1])
    score = 50
    score += 20 if last > ma20 else -15
    score += 20 if ma20 > ma50 else -15
    if rsi14 < 35:
        score += 10
    elif rsi14 > 70:
        score -= 10
    return max(0, min(100, score)), {"ma20": ma20, "ma50": ma50, "rsi14": rsi14, "close": last}


def _momentum_agent(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    ret_10 = float(close.iloc[-1] / close.iloc[-11] - 1) if len(close) > 11 else 0.0
    ret_30 = float(close.iloc[-1] / close.iloc[-31] - 1) if len(close) > 31 else 0.0
    score = 50
    score += 25 if ret_30 > 0.05 else (-20 if ret_30 < -0.05 else 0)
    score += 15 if ret_10 > 0.02 else (-10 if ret_10 < -0.02 else 0)
    return max(0, min(100, score)), {"ret10": ret_10, "ret30": ret_30}


def _risk_agent(df: pd.DataFrame) -> tuple[int, dict[str, Any]]:
    close = _close_series(df)
    rets = close.pct_change().dropna()
    vol20 = float(rets.tail(20).std() * (252**0.5)) if not rets.empty else 0.0
    drawdown = float(close.iloc[-1] / close.cummax().iloc[-1] - 1)
    score = 70
    if vol20 > 0.45:
        score -= 30
    elif vol20 > 0.30:
        score -= 15
    if drawdown < -0.20:
        score -= 25
    elif drawdown < -0.10:
        score -= 10
    return max(0, min(100, score)), {"vol20": vol20, "drawdown": drawdown}


def _portfolio_manager(
    ticker: str,
    cfg: MemoConfig,
    close: float,
    tech: int,
    mom: int,
    risk: int,
    ctx: dict[str, Any],
) -> AgentScore:
    conviction = int(round(0.4 * tech + 0.35 * mom + 0.25 * risk))
    if conviction >= cfg.score_threshold + 8:
        action = "Buy"
    elif conviction >= cfg.score_threshold:
        action = "Add"
    elif conviction >= max(45, cfg.score_threshold - 20):
        action = "Hold"
    elif conviction >= 35:
        action = "Trim"
    else:
        action = "Exit"

    ma20 = float(ctx["tech"]["ma20"])
    entry_low = round(min(close, ma20) * 0.99, 2)
    entry_high = round(min(close, ma20) * 1.01, 2)
    stop = round(close * 0.93, 2)
    size = 0
    if action in ("Buy", "Add"):
        size = min(25, max(5, int(conviction / 4)))
    elif action == "Hold":
        size = 10

    note = (
        f"Tech={tech}, Mom={mom}, Risk={risk}; "
        f"RSI14={ctx['tech']['rsi14']:.1f}, "
        f"30d={ctx['mom']['ret30']*100:.1f}%, "
        f"Vol20={ctx['risk']['vol20']*100:.1f}%"
    )
    return AgentScore(
        ticker=ticker,
        close=round(close, 2),
        technical_score=tech,
        momentum_score=mom,
        risk_score=risk,
        conviction=conviction,
        action=action,
        entry_zone=f"{entry_low} - {entry_high}",
        invalidation=f"< {stop}",
        size_pct=size,
        notes=note,
    )


def run_research_agents(cfg: MemoConfig, watchlist: list[str]) -> list[AgentScore]:
    history = fetch_price_history(watchlist)
    results: list[AgentScore] = []
    for ticker in watchlist:
        df = history.get(ticker)
        if df is None or df.empty or len(df) < 60:
            continue
        tech, tech_ctx = _technical_agent(df)
        mom, mom_ctx = _momentum_agent(df)
        risk, risk_ctx = _risk_agent(df)
        close = float(_close_series(df).iloc[-1])
        results.append(
            _portfolio_manager(
                ticker=ticker,
                cfg=cfg,
                close=close,
                tech=tech,
                mom=mom,
                risk=risk,
                ctx={"tech": tech_ctx, "mom": mom_ctx, "risk": risk_ctx},
            )
        )
    return sorted(results, key=lambda x: x.conviction, reverse=True)


def render_research_memo(cfg: MemoConfig, watchlist: list[str], scores: list[AgentScore]) -> str:
    d = date.today()
    next_review = d + timedelta(days=cfg.cadence_days)
    universe = "\n".join(f"- {t}" for t in watchlist)
    rows = "\n".join(
        f"| {s.ticker} | {s.close} | {s.conviction} | {s.action} | {s.entry_zone} | {s.invalidation} | {s.size_pct}% |"
        for s in scores
    ) or "| N/A | N/A | N/A | Hold | N/A | N/A | 0% |"
    notes = "\n".join(f"- {s.ticker}: {s.notes}" for s in scores[:8]) or "- Not enough data to score universe."
    return f"""# Agentic Decision Memo ({d.isoformat()})

## Objective
- Cadence: every {cfg.cadence_days} day(s), manual TradingView execution.
- Budget policy: add up to ${cfg.monthly_budget_usd:.0f}/month.
- Turnover guardrails: min hold {cfg.min_hold_days} days, max {cfg.max_new_positions_per_cycle} new positions per cycle.

## Universe
{universe}

## Agent Stack
- Technical Agent: trend and RSI context.
- Momentum Agent: 10-day and 30-day returns.
- Risk Agent: volatility and drawdown penalties.
- Portfolio Manager Agent: weighted conviction + action decision.

## Action Sheet (Auto-filled)
| Ticker | Last Close | Conviction (0-100) | Action | Entry Zone | Stop/Invalidation | Size % |
|---|---:|---:|---|---|---|---:|
{rows}

## Agent Notes
{notes}

## Next Review
- {next_review.isoformat()}
"""


def write_research_memo_file(
    output_dir: Path,
    cfg: MemoConfig,
    watchlist: list[str],
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    scores = run_research_agents(cfg, watchlist)
    path = output_dir / f"agentic-memo-{date.today().isoformat()}.md"
    path.write_text(render_research_memo(cfg, watchlist, scores), encoding="utf-8")
    return path

