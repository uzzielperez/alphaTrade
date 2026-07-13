"""20-day paper trial for the autoresearch opportunistic sleeve.

Scores picks from autoresearch/strategy.py, tracks virtual positions with stops
and hold windows, and optionally compares to IBKR paper account positions.

This is the bridge between backtest (evaluate.py) and live paper validation.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from swing_trader_ibkr.research import _close_series, fetch_price_history


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _ar_dir() -> Path:
    return _repo_root() / "autoresearch"


def _default_state_path() -> Path:
    return _repo_root() / "reports" / "paper-trial-state.json"


def _import_autoresearch():
    ar = _ar_dir()
    if str(ar) not in sys.path:
        sys.path.insert(0, str(ar))
    import prepare  # noqa: WPS433
    import strategy  # noqa: WPS433

    return prepare, strategy


@dataclass
class PaperPosition:
    ticker: str
    entry_date: str
    entry_price: float
    stop_price: float
    hold_until: str
    notional_eur: float
    shares: float = 0.0
    rationale: str = ""
    pick_note: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PaperTrialState:
    trial_id: str
    started_on: str
    ends_on: str
    budget_eur: float
    benchmark: str
    hold_days: int
    rebalance_days: int
    last_rebalance_on: str | None = None
    positions: list[PaperPosition] = field(default_factory=list)
    closed_trades: list[dict[str, Any]] = field(default_factory=list)
    cash_eur: float = 0.0
    cycles: list[dict[str, Any]] = field(default_factory=list)
    journal: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["positions"] = [p.to_dict() if isinstance(p, PaperPosition) else p for p in self.positions]
        return d


def load_state(path: Path | None = None) -> PaperTrialState | None:
    p = path or _default_state_path()
    if not p.is_file():
        return None
    raw = json.loads(p.read_text(encoding="utf-8"))
    positions = [PaperPosition(**pos) for pos in raw.get("positions", [])]
    return PaperTrialState(
        trial_id=raw["trial_id"],
        started_on=raw["started_on"],
        ends_on=raw["ends_on"],
        budget_eur=raw["budget_eur"],
        benchmark=raw["benchmark"],
        hold_days=raw["hold_days"],
        rebalance_days=raw["rebalance_days"],
        last_rebalance_on=raw.get("last_rebalance_on"),
        positions=positions,
        closed_trades=raw.get("closed_trades", []),
        cash_eur=raw.get("cash_eur", 0.0),
        cycles=raw.get("cycles", []),
        journal=raw.get("journal", []),
    )


def save_state(state: PaperTrialState, path: Path | None = None) -> Path:
    p = path or _default_state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state.to_dict(), indent=2), encoding="utf-8")
    return p


def init_trial(
    *,
    days: int = 20,
    budget_eur: float = 20.0,
    path: Path | None = None,
) -> PaperTrialState:
    prepare, _strategy = _import_autoresearch()
    cfg = prepare.default_config()
    today = date.today()
    state = PaperTrialState(
        trial_id=f"trial-{today.isoformat()}",
        started_on=today.isoformat(),
        ends_on=(today + timedelta(days=days)).isoformat(),
        budget_eur=budget_eur,
        benchmark=cfg.benchmark,
        hold_days=cfg.hold_days,
        rebalance_days=cfg.rebalance_days,
        cash_eur=budget_eur,
    )
    save_state(state, path)
    return state


def _latest_close(ticker: str) -> float | None:
    df = fetch_price_history([ticker], lookback_days=10).get(ticker)
    if df is None or df.empty:
        return None
    return float(_close_series(df).iloc[-1])


def _watchlist_meta_path() -> Path:
    return _ar_dir() / "watchlist.json"


def _load_news_context() -> dict[str, dict[str, Any]]:
    """Map ticker → news theme row from autoresearch/watchlist.json."""
    path = _watchlist_meta_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}

    out: dict[str, dict[str, Any]] = {}
    for _theme_id, theme in (data.get("theme_summaries") or {}).items():
        for row in theme.get("top") or []:
            ticker = str(row.get("ticker", "")).upper()
            if ticker and ticker not in out:
                out[ticker] = {
                    "theme": row.get("theme_label") or theme.get("label"),
                    "headline_count": row.get("headline_count"),
                    "keyword_hits": row.get("keyword_hits"),
                    "sentiment_score": row.get("sentiment_score"),
                    "composite_score": row.get("composite_score"),
                    "sample_headlines": [
                        h.get("title", "") for h in (row.get("sample_headlines") or [])[:4]
                    ],
                }
    return out


def _round_ctx(ctx: dict[str, Any]) -> dict[str, Any]:
    rounded: dict[str, Any] = {}
    for agent, values in ctx.items():
        rounded[agent] = {k: round(v, 4) if isinstance(v, float) else v for k, v in values.items()}
    return rounded


def _agent_notes(tech: int, mom: int, risk: int, ctx: dict[str, Any]) -> dict[str, Any]:
    tech_ctx, mom_ctx, risk_ctx = ctx["tech"], ctx["mom"], ctx["risk"]
    tech_bullets: list[str] = []
    if tech_ctx["close"] > tech_ctx["ma20"]:
        tech_bullets.append("Price above 20-day MA")
    else:
        tech_bullets.append("Price below 20-day MA")
    if tech_ctx["ma20"] > tech_ctx["ma50"]:
        tech_bullets.append("20-day MA above 50-day MA (uptrend structure)")
    else:
        tech_bullets.append("20-day MA below 50-day MA")
    rsi = tech_ctx["rsi14"]
    if rsi < 35:
        tech_bullets.append(f"RSI {rsi:.0f} — oversold bounce setup")
    elif rsi > 70:
        tech_bullets.append(f"RSI {rsi:.0f} — overbought (caution)")
    else:
        tech_bullets.append(f"RSI {rsi:.0f} — neutral")

    mom_bullets: list[str] = []
    ret10, ret30 = mom_ctx["ret10"], mom_ctx["ret30"]
    mom_bullets.append(f"10-day return {ret10 * 100:+.1f}%")
    mom_bullets.append(f"30-day return {ret30 * 100:+.1f}%")
    if ret30 > 0.05:
        mom_bullets.append("Strong 30-day momentum")
    elif ret30 < -0.05:
        mom_bullets.append("Weak 30-day momentum")

    risk_bullets: list[str] = []
    vol, dd = risk_ctx["vol20"], risk_ctx["drawdown"]
    risk_bullets.append(f"20-day annualized vol {vol * 100:.0f}%")
    risk_bullets.append(f"Drawdown from peak {dd * 100:+.1f}%")
    if vol > 0.45:
        risk_bullets.append("High volatility — risk agent penalized")
    elif vol > 0.30:
        risk_bullets.append("Elevated volatility — moderate penalty")

    return {
        "technical": {"score": tech, "notes": tech_bullets},
        "momentum": {"score": mom, "notes": mom_bullets},
        "risk": {"score": risk, "notes": risk_bullets},
    }


def _why_selected(
    *,
    conviction: int,
    rank: int,
    threshold: int,
    max_positions: int,
    is_pick: bool,
) -> str:
    if is_pick:
        return (
            f"Rank #{rank} with conviction {conviction} (≥ {threshold}); "
            f"among top {max_positions} eligible names this cycle."
        )
    if conviction < threshold:
        return f"Conviction {conviction} below threshold {threshold}."
    return (
        f"Conviction {conviction} cleared threshold but rank #{rank} "
        f"— only top {max_positions} positions taken."
    )


_COMPANY_NAMES: dict[str, str] = {
    "ABBV": "AbbVie",
    "AMD": "AMD",
    "NVDA": "NVIDIA",
    "MSFT": "Microsoft",
    "IONQ": "IonQ",
    "QBTS": "D-Wave Quantum",
    "MRNA": "Moderna",
    "PLTR": "Palantir",
    "ENPH": "Enphase Energy",
    "CEG": "Constellation Energy",
}


def _company_name(ticker: str) -> str:
    return _COMPANY_NAMES.get(ticker.upper(), ticker)


def _plain_language_rationale(
    *,
    ticker: str,
    conviction: int,
    rank: int,
    tech: int,
    mom: int,
    risk: int,
    ctx: dict[str, Any],
    threshold: int,
    max_positions: int,
    is_pick: bool,
) -> str:
    name = _company_name(ticker)
    tech_ctx, mom_ctx, risk_ctx = ctx["tech"], ctx["mom"], ctx["risk"]
    ret10, ret30 = mom_ctx["ret10"], mom_ctx["ret30"]
    rsi = tech_ctx["rsi14"]
    vol = risk_ctx["vol20"]

    if is_pick:
        opener = (
            f"We picked {name} ({ticker}) because it scored {conviction}/100 — above our "
            f"{threshold}+ bar and ranked #{rank} this cycle (we take at most {max_positions} names)."
        )
    elif conviction < threshold:
        opener = (
            f"{name} ({ticker}) scored {conviction}/100, below our {threshold} minimum, so we did not buy it."
        )
    else:
        opener = (
            f"{name} ({ticker}) scored {conviction}/100 (above {threshold}) but ranked #{rank} — "
            f"only the top {max_positions} slots get capital this week."
        )

    chart: list[str] = []
    if tech_ctx["close"] > tech_ctx["ma20"]:
        chart.append("price is above its 20-day moving average")
    else:
        chart.append("price is below its 20-day average (weaker near-term trend)")
    if tech_ctx["ma20"] > tech_ctx["ma50"]:
        chart.append("the 20-day average is still above the 50-day (classic uptrend shape)")
    else:
        chart.append("the 20-day has slipped below the 50-day (trend less clean)")
    chart_line = f"On the chart, {' and '.join(chart)}."

    mom_line = ""
    if ret30 > 0.08:
        mom_line = (
            f"Momentum is strong: about {ret30 * 100:.0f}% over the last month "
            f"and {ret10 * 100:+.0f}% over the last two weeks."
        )
    elif ret30 > 0.02:
        mom_line = f"Recent returns are positive ({ret30 * 100:.0f}% over 30 days), which boosted the momentum score."
    elif ret30 < -0.05:
        mom_line = f"Recent performance is soft ({ret30 * 100:.0f}% over 30 days), which hurt the score."

    rsi_line = ""
    if rsi > 70:
        rsi_line = "RSI is stretched (overbought) — the trend is hot, but pullbacks happen quickly at these levels."
    elif rsi < 35:
        rsi_line = "RSI is low (oversold), which sometimes attracts short-term bounce traders."

    risk_line = ""
    if vol > 0.45:
        risk_line = "Volatility is very high, so we keep size small and lean on the 7% stop."
    elif vol > 0.30:
        risk_line = "Volatility is elevated versus calmer large caps, which trimmed the risk score."

    parts = [opener, chart_line]
    if mom_line:
        parts.append(mom_line)
    if rsi_line:
        parts.append(rsi_line)
    if risk_line:
        parts.append(risk_line)
    if is_pick:
        parts.append(
            f"Blend in one line: technical {tech}/100, momentum {mom}/100, risk {risk}/100 → conviction {conviction}."
        )
    return " ".join(parts)


def _company_context_plain(
    ticker: str,
    news: dict[str, Any] | None,
    ctx: dict[str, Any],
) -> str:
    name = _company_name(ticker)
    ret30 = ctx["mom"]["ret30"]
    ret10 = ctx["mom"]["ret10"]

    if not news:
        if ret30 > 0.05:
            return (
                f"No major headline cluster for {name} in this week's theme scan, but the stock is still up "
                f"~{ret30 * 100:.0f}% over the last month. Performance looks driven by price momentum and "
                f"sector flow rather than a single story we flagged — buyers may be riding the trend."
            )
        return (
            f"We don't have a rich news story for {name} in the current watchlist. "
            f"The case here is mostly technical: trend, momentum, and volatility vs other candidates."
        )

    theme = news.get("theme", "its sector")
    headlines = [h for h in (news.get("sample_headlines") or []) if h]
    sentiment = int(news.get("sentiment_score") or 0)

    intro = (
        f"{name} is active in our {theme} bucket "
        f"({news.get('headline_count', 0)} headlines tracked this week)."
    )

    story: list[str] = []
    if headlines:
        quoted = "; ".join(f'"{h}"' for h in headlines[:3])
        story.append(f"What's in the news lately: {quoted}.")

    if sentiment >= 8:
        story.append(
            "Headline tone skews positive — think upgrades, sector tailwinds, or upbeat catalyst language."
        )
    elif sentiment >= 3:
        story.append("News tone is mildly positive on balance.")
    elif sentiment <= -3:
        story.append(
            "Some coverage is cautious or negative; price can still run if momentum traders outweigh the narrative."
        )
    else:
        story.append("Headlines are mixed — price action is doing as much talking as the stories.")

    if ret30 > 0.10:
        story.append(
            f"The stock is already up ~{ret30 * 100:.0f}% in 30 days, so 'why it's working' likely includes "
            f"good news and trend-following already in the price — not a promise it keeps going."
        )
    elif ret30 > 0.03:
        story.append(
            f"The ~{ret30 * 100:.0f}% monthly gain suggests the market is rewarding this news flow and trend."
        )
    elif ret10 > 0.05:
        story.append(
            f"Even with a choppy month, the last two weeks are +{ret10 * 100:.0f}% — a possible near-term turn."
        )

    return intro + " " + " ".join(story)


def build_pick_note(
    *,
    ticker: str,
    conviction: int,
    rank: int,
    tech: int,
    mom: int,
    risk: int,
    ctx: dict[str, Any],
    threshold: int,
    max_positions: int,
    is_pick: bool,
    news: dict[str, Any] | None = None,
) -> dict[str, Any]:
    agents = _agent_notes(tech, mom, risk, ctx)
    why = _why_selected(
        conviction=conviction,
        rank=rank,
        threshold=threshold,
        max_positions=max_positions,
        is_pick=is_pick,
    )
    summary_parts = [
        f"{ticker}: conviction {conviction}",
        f"tech {tech} / mom {mom} / risk {risk}",
    ]
    if news:
        summary_parts.append(f"news theme {news.get('theme')}")
    summary = "; ".join(summary_parts) + f". {why}"
    plain_language = _plain_language_rationale(
        ticker=ticker,
        conviction=conviction,
        rank=rank,
        tech=tech,
        mom=mom,
        risk=risk,
        ctx=ctx,
        threshold=threshold,
        max_positions=max_positions,
        is_pick=is_pick,
    )
    company_context = _company_context_plain(ticker, news, ctx)

    note: dict[str, Any] = {
        "ticker": ticker,
        "rank": rank,
        "conviction": conviction,
        "selected": is_pick,
        "summary": summary,
        "why": why,
        "plain_language": plain_language,
        "company_context": company_context,
        "agents": agents,
    }
    if news:
        note["news"] = news
    return note


def _enrich_open_positions(state: PaperTrialState, signal: dict[str, Any]) -> None:
    """Refresh rationale and plain-language notes on open positions from latest scores."""
    notes_by_ticker = {n["ticker"]: n for n in signal.get("pick_notes", [])}
    scores_by_ticker = {s["ticker"]: s for s in signal.get("scores", [])}
    for pos in state.positions:
        note = notes_by_ticker.get(pos.ticker)
        score = scores_by_ticker.get(pos.ticker)
        source = note or score
        if not source:
            continue
        if note:
            pos.rationale = note["summary"]
            pos.pick_note = note
        elif pos.pick_note:
            pos.pick_note["plain_language"] = score.get("plain_language")
            pos.pick_note["company_context"] = score.get("company_context")
        else:
            pos.rationale = score.get("rationale", "")
            pos.pick_note = {
                "ticker": pos.ticker,
                "summary": score.get("rationale"),
                "why": score.get("why"),
                "plain_language": score.get("plain_language"),
                "company_context": score.get("company_context"),
                "agents": score.get("agents"),
                "news": score.get("news"),
                "conviction": score.get("conviction"),
                "rank": score.get("rank"),
                "selected": score.get("selected", False),
            }


def _append_journal(state: PaperTrialState, entry: dict[str, Any]) -> None:
    state.journal.append(entry)


def _score_row_from_pick_note(note: dict[str, Any], last_close: float, stop: float) -> dict[str, Any]:
    agents = note["agents"]
    return {
        "ticker": note["ticker"],
        "conviction": note["conviction"],
        "rank": note["rank"],
        "last_close": last_close,
        "stop": stop,
        "technical": agents["technical"]["score"],
        "momentum": agents["momentum"]["score"],
        "risk": agents["risk"]["score"],
        "selected": note["selected"],
        "rationale": note["summary"],
        "why": note["why"],
        "plain_language": note.get("plain_language"),
        "company_context": note.get("company_context"),
        "agents": agents,
        "news": note.get("news"),
    }


def score_current_picks() -> dict[str, Any]:
    prepare, strategy = _import_autoresearch()
    cfg = prepare.default_config()
    history = prepare.load_history(cfg)
    today = date.today()
    news_by_ticker = _load_news_context()
    raw_scores: list[dict[str, Any]] = []

    for ticker in cfg.watchlist:
        df = history.get(ticker)
        if df is None or df.empty:
            continue
        slice_df = df
        if len(slice_df) < prepare.MIN_HISTORY_BARS:
            continue
        conv, detail = strategy.conviction(slice_df)
        last = float(_close_series(slice_df).iloc[-1])
        ctx = _round_ctx(detail["ctx"])
        raw_scores.append(
            {
                "ticker": ticker,
                "conviction": conv,
                "last_close": round(last, 4),
                "stop": round(last * (1.0 - strategy.STOP_PCT), 4),
                "technical": detail["tech"],
                "momentum": detail["mom"],
                "risk": detail["risk"],
                "ctx": ctx,
            }
        )

    raw_scores.sort(key=lambda x: x["conviction"], reverse=True)
    picks = strategy.select_positions([(s["ticker"], s["conviction"]) for s in raw_scores])
    pick_set = set(picks)

    scores: list[dict[str, Any]] = []
    pick_notes: list[dict[str, Any]] = []
    for rank, row in enumerate(raw_scores, start=1):
        is_pick = row["ticker"] in pick_set
        note = build_pick_note(
            ticker=row["ticker"],
            conviction=row["conviction"],
            rank=rank,
            tech=row["technical"],
            mom=row["momentum"],
            risk=row["risk"],
            ctx=row["ctx"],
            threshold=strategy.SCORE_THRESHOLD,
            max_positions=strategy.MAX_POSITIONS,
            is_pick=is_pick,
            news=news_by_ticker.get(row["ticker"]),
        )
        scores.append(_score_row_from_pick_note(note, row["last_close"], row["stop"]))
        if is_pick:
            pick_notes.append(note)

    return {
        "as_of": today.isoformat(),
        "benchmark": cfg.benchmark,
        "score_threshold": strategy.SCORE_THRESHOLD,
        "max_positions": strategy.MAX_POSITIONS,
        "hold_days": cfg.hold_days,
        "scores": scores,
        "picks": picks,
        "pick_notes": pick_notes,
    }


def _should_rebalance(state: PaperTrialState, today: date) -> bool:
    if state.last_rebalance_on is None:
        return True
    last = date.fromisoformat(state.last_rebalance_on)
    return (today - last).days >= state.rebalance_days


def _close_position(
    state: PaperTrialState,
    pos: PaperPosition,
    exit_price: float,
    reason: str,
    today: date,
) -> None:
    ret = (exit_price / pos.entry_price) - 1.0
    pnl = pos.notional_eur * ret
    state.cash_eur += pos.notional_eur + pnl
    state.closed_trades.append(
        {
            "ticker": pos.ticker,
            "entry_date": pos.entry_date,
            "exit_date": today.isoformat(),
            "entry_price": pos.entry_price,
            "exit_price": round(exit_price, 4),
            "return_pct": round(ret * 100, 2),
            "pnl_eur": round(pnl, 2),
            "reason": reason,
            "rationale": pos.rationale,
            "pick_note": pos.pick_note,
        }
    )


def run_trial_cycle(state: PaperTrialState | None = None, path: Path | None = None) -> dict[str, Any]:
    state = state or load_state(path)
    if state is None:
        raise ValueError("No paper trial state. Run: swing-ibkr paper-trial init --days 20")

    today = date.today()
    if today > date.fromisoformat(state.ends_on):
        return {"ok": False, "error": f"Trial ended on {state.ends_on}", "state": state.to_dict()}

    actions: list[str] = []

    # 1) Check stops and hold expiry on open positions
    still_open: list[PaperPosition] = []
    for pos in state.positions:
        px = _latest_close(pos.ticker)
        if px is None:
            still_open.append(pos)
            continue
        if px <= pos.stop_price:
            _close_position(state, pos, pos.stop_price, "stop", today)
            actions.append(f"STOP {pos.ticker} @ {pos.stop_price:.2f}")
            _append_journal(
                state,
                {
                    "date": today.isoformat(),
                    "event": "close",
                    "ticker": pos.ticker,
                    "reason": "stop",
                    "summary": f"Stopped out {pos.ticker} at {pos.stop_price:.2f}",
                    "rationale": pos.rationale,
                    "pick_note": pos.pick_note,
                },
            )
            continue
        if today >= date.fromisoformat(pos.hold_until):
            _close_position(state, pos, px, "hold_expired", today)
            actions.append(f"EXIT {pos.ticker} @ {px:.2f} (hold ended)")
            _append_journal(
                state,
                {
                    "date": today.isoformat(),
                    "event": "close",
                    "ticker": pos.ticker,
                    "reason": "hold_expired",
                    "summary": f"Hold expired — exited {pos.ticker} at {px:.2f}",
                    "rationale": pos.rationale,
                    "pick_note": pos.pick_note,
                },
            )
            continue
        still_open.append(pos)

    state.positions = still_open

    # 2) Rebalance if due
    signal = score_current_picks()
    _enrich_open_positions(state, signal)
    opened: list[str] = []

    if _should_rebalance(state, today) and state.cash_eur > 1.0:
        picks = [t for t in signal["picks"] if t not in {p.ticker for p in state.positions}]
        notes_by_ticker = {n["ticker"]: n for n in signal.get("pick_notes", [])}
        if picks:
            deploy = state.cash_eur
            per = deploy / len(picks)
            hold_until = (today + timedelta(days=state.hold_days)).isoformat()
            for ticker in picks:
                px = _latest_close(ticker)
                if px is None or px <= 0:
                    continue
                prepare, strategy = _import_autoresearch()
                stop = px * (1.0 - strategy.STOP_PCT)
                pick_note = notes_by_ticker.get(ticker)
                rationale = pick_note["summary"] if pick_note else ""
                state.positions.append(
                    PaperPosition(
                        ticker=ticker,
                        entry_date=today.isoformat(),
                        entry_price=px,
                        stop_price=round(stop, 4),
                        hold_until=hold_until,
                        notional_eur=round(per, 2),
                        shares=round(per / px, 4),
                        rationale=rationale,
                        pick_note=pick_note,
                    )
                )
                state.cash_eur -= per
                opened.append(ticker)
                actions.append(f"BUY {ticker} ~€{per:.0f} @ {px:.2f}, stop {stop:.2f}, until {hold_until}")
                _append_journal(
                    state,
                    {
                        "date": today.isoformat(),
                        "event": "open",
                        "ticker": ticker,
                        "summary": rationale or f"Opened {ticker}",
                        "pick_note": pick_note,
                        "notional_eur": round(per, 2),
                        "entry_price": round(px, 4),
                        "stop_price": round(stop, 4),
                        "hold_until": hold_until,
                    },
                )

        state.last_rebalance_on = today.isoformat()
        cycle = {
            "date": today.isoformat(),
            "picks": signal["picks"],
            "opened": opened,
            "scores": signal["scores"],
            "pick_notes": signal.get("pick_notes", []),
            "summary": "; ".join(n["summary"] for n in signal.get("pick_notes", [])) or "No picks above threshold",
        }
        state.cycles.append(cycle)
        _append_journal(
            state,
            {
                "date": today.isoformat(),
                "event": "rebalance",
                "summary": cycle["summary"],
                "picks": signal["picks"],
                "opened": opened,
                "pick_notes": signal.get("pick_notes", []),
            },
        )

    save_state(state, path)

    return {
        "ok": True,
        "date": today.isoformat(),
        "trial_ends": state.ends_on,
        "actions": actions,
        "signal": signal,
        "cash_eur": round(state.cash_eur, 2),
        "open_positions": [p.to_dict() for p in state.positions],
        "state_path": str(path or _default_state_path()),
    }


def trial_report(state: PaperTrialState | None = None, path: Path | None = None) -> dict[str, Any]:
    state = state or load_state(path)
    if state is None:
        raise ValueError("No paper trial state.")

    prepare, _ = _import_autoresearch()
    cfg = prepare.default_config()
    hist = prepare.load_history(cfg)
    bench = prepare.benchmark_close(hist, cfg)
    start = date.fromisoformat(state.started_on)
    bench_slice = bench.loc[bench.index >= pd.Timestamp(start)]
    bench_ret = 0.0
    if len(bench_slice) >= 2:
        bench_ret = float(bench_slice.iloc[-1] / bench_slice.iloc[0] - 1.0)

    deployed = sum(p.notional_eur for p in state.positions)
    realized_pnl = sum(t["pnl_eur"] for t in state.closed_trades)
    mtm = 0.0
    for pos in state.positions:
        px = _latest_close(pos.ticker)
        if px:
            mtm += pos.notional_eur * (px / pos.entry_price - 1.0)

    sleeve_value = state.cash_eur + deployed + mtm
    sleeve_ret = (sleeve_value / state.budget_eur) - 1.0
    alpha = sleeve_ret - bench_ret

    return {
        "trial_id": state.trial_id,
        "started_on": state.started_on,
        "ends_on": state.ends_on,
        "budget_eur": state.budget_eur,
        "sleeve_value_eur": round(sleeve_value, 2),
        "sleeve_return_pct": round(sleeve_ret * 100, 2),
        "benchmark_return_pct": round(bench_ret * 100, 2),
        "alpha_pct": round(alpha * 100, 2),
        "alpha_target_pct": round(prepare.ALPHA_TARGET_ANNUAL * 100, 1),
        "meets_alpha_target": alpha >= prepare.ALPHA_TARGET_ANNUAL,
        "closed_trades": state.closed_trades,
        "open_positions": [p.to_dict() for p in state.positions],
        "cash_eur": round(state.cash_eur, 2),
        "journal": state.journal,
        "latest_cycle": state.cycles[-1] if state.cycles else None,
    }


def ibkr_position_compare() -> dict[str, Any]:
    """Compare paper-trial tickers to IBKR paper portfolio (read-only)."""
    from swing_trader_ibkr.broker import connect_ib, disconnect_safe, portfolio_snapshot, run_until_idle

    state = load_state()
    trial_tickers = {p.ticker for p in state.positions} if state else set()
    ib = connect_ib()
    try:
        run_until_idle(ib)
        positions = portfolio_snapshot(ib)
        matched = [p for p in positions if p.get("symbol") in {t.split(".")[0] for t in trial_tickers}]
        return {"ok": True, "trial_open_tickers": sorted(trial_tickers), "ibkr_positions": positions, "matched": matched}
    finally:
        disconnect_safe(ib)
