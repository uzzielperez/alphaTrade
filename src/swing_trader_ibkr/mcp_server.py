"""MCP server: fetch prices and provide LLM-ready recommendation context."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from mcp.server.fastmcp import FastMCP
import yfinance as yf

from swing_trader_ibkr.memo import MemoConfig, _parse_watchlist
from swing_trader_ibkr.research import fetch_price_history, run_research_agents

mcp = FastMCP("swing-trader-research")

_POSITIVE_TOKENS = {
    "beat",
    "beats",
    "strong",
    "surge",
    "rally",
    "up",
    "growth",
    "upgrade",
    "record",
    "bullish",
    "profit",
}
_NEGATIVE_TOKENS = {
    "miss",
    "misses",
    "weak",
    "drop",
    "down",
    "fall",
    "cut",
    "downgrade",
    "lawsuit",
    "probe",
    "bearish",
    "loss",
}


def _headline_sentiment_score(text: str) -> int:
    t = text.lower()
    score = 0
    for tok in _POSITIVE_TOKENS:
        if tok in t:
            score += 1
    for tok in _NEGATIVE_TOKENS:
        if tok in t:
            score -= 1
    return score


def _sentiment_label(score: int) -> str:
    if score >= 2:
        return "bullish"
    if score <= -2:
        return "bearish"
    return "neutral"


def _extract_news_item(raw: dict) -> dict:
    """Normalize yfinance news object across nested/flat shapes."""
    if "content" in raw:
        c = raw.get("content") or {}
        title = c.get("title", "No title")
        summary = c.get("summary", "")
        provider = (c.get("provider") or {}).get("displayName", "Unknown")
        url_obj = c.get("canonicalUrl") or c.get("clickThroughUrl") or {}
        link = url_obj.get("url", "")
        pub_date = c.get("pubDate", "")
    else:
        title = raw.get("title", "No title")
        summary = raw.get("summary", "")
        provider = raw.get("publisher", "Unknown")
        link = raw.get("link", "")
        pub_date = raw.get("providerPublishTime", "")
    return {
        "title": title,
        "summary": summary,
        "provider": provider,
        "link": link,
        "published_at": str(pub_date),
    }


def _tradingagents_root() -> Path:
    """Checkout containing TradingAgents scripts (capitol CSV pipeline, Alpaca mirror)."""
    env = os.environ.get("TRADINGAGENTS_HOME", "").strip()
    if env:
        p = Path(env).expanduser().resolve()
        if p.is_dir():
            return p
    here_desktop = Path.home() / "Desktop" / "tradingagents"
    if here_desktop.is_dir():
        return here_desktop.resolve()
    raise FileNotFoundError(
        "TradingAgents repo not found. Set TRADINGAGENTS_HOME to your checkout "
        "(directory containing scripts/). Example: /Users/you/Desktop/tradingagents"
    )


def _ta_python(ta_root: Path) -> Path:
    venv_py = ta_root / ".venv" / "bin" / "python"
    if venv_py.is_file():
        return venv_py
    # Fallback: MCP server's interpreter (may lack pandas — prefer TA .venv).
    return Path(sys.executable)


def _run_ta_script(
    script_name: str,
    script_args: list[str],
    *,
    timeout: int = 180,
) -> dict:
    ta_root = _tradingagents_root()
    script = ta_root / "scripts" / script_name
    if not script.is_file():
        return {
            "ok": False,
            "error": f"Script not found: {script}. Clone/sync TradingAgents or fix TRADINGAGENTS_HOME.",
        }
    py = _ta_python(ta_root)
    proc = subprocess.run(
        [str(py), str(script)] + script_args,
        cwd=str(ta_root),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "tradingagents_home": str(ta_root),
        "python": str(py),
    }


def _portfolio_site_dir() -> Path:
    """Resolve portfolio-reveal-site next to the repo (editable) or cwd."""
    pkg = Path(__file__).resolve().parent
    # .../repo/src/swing_trader_ibkr/mcp_server.py -> repo root is pkg.parent.parent
    repo_root = pkg.parent.parent
    site = repo_root / "portfolio-reveal-site"
    if site.is_dir():
        return site
    env = os.environ.get("SWING_TRADER_IBKR_ROOT")
    if env:
        p = Path(env).expanduser().resolve() / "portfolio-reveal-site"
        if p.is_dir():
            return p
    cwd = Path.cwd() / "portfolio-reveal-site"
    if cwd.is_dir():
        return cwd
    raise FileNotFoundError(
        "portfolio-reveal-site not found. Set SWING_TRADER_IBKR_ROOT or run from the repo."
    )


@mcp.tool()
def fetch_latest_prices(
    watchlist_csv: str = "SPY,QQQ,AAPL,MSFT,NVDA",
    lookback_days: int = 30,
) -> dict:
    """Fetch latest close prices for a watchlist."""
    tickers = _parse_watchlist(watchlist_csv)
    history = fetch_price_history(tickers=tickers, lookback_days=lookback_days)
    prices: list[dict] = []
    for ticker in tickers:
        df = history.get(ticker)
        if df is None or df.empty:
            prices.append({"ticker": ticker, "status": "no_data"})
            continue
        close_col = df["Close"]
        if hasattr(close_col, "ndim") and close_col.ndim > 1:
            close_col = close_col.iloc[:, 0]
        prices.append(
            {
                "ticker": ticker,
                "last_close": round(float(close_col.iloc[-1]), 4),
                "bars": int(len(df)),
                "date": str(date.today()),
                "status": "ok",
            }
        )
    return {"watchlist": tickers, "prices": prices}


@mcp.tool()
def build_recommendation_context(
    watchlist_csv: str = "SPY,QQQ,AAPL,MSFT,NVDA",
    cadence_days: int = 3,
    monthly_budget: float = 200.0,
    max_new_positions: int = 2,
    min_hold_days: int = 15,
    score_threshold: int = 80,
) -> dict:
    """Build agentic scorecard + prompt for LLM recommendation."""
    cfg = MemoConfig(
        cadence_days=cadence_days,
        monthly_budget_usd=monthly_budget,
        max_new_positions_per_cycle=max_new_positions,
        min_hold_days=min_hold_days,
        score_threshold=score_threshold,
    )
    watchlist = _parse_watchlist(watchlist_csv)
    scores = run_research_agents(cfg, watchlist)

    score_rows = [
        {
            "ticker": s.ticker,
            "last_close": s.close,
            "technical_score": s.technical_score,
            "momentum_score": s.momentum_score,
            "risk_score": s.risk_score,
            "conviction": s.conviction,
            "action": s.action,
            "entry_zone": s.entry_zone,
            "invalidation": s.invalidation,
            "size_pct": s.size_pct,
            "notes": s.notes,
        }
        for s in scores
    ]

    llm_prompt = (
        "You are a tax-aware swing-trading assistant. "
        "Using the score_rows, provide a concise recommendation for manual execution. "
        "Respect: cadence every {cad} days, budget ${budget}/month, max {max_new} new positions per cycle, "
        "minimum hold {hold} days. "
        "Output sections: (1) Top 3 actions, (2) Risk warnings, (3) What not to trade today."
    ).format(
        cad=cadence_days,
        budget=int(monthly_budget),
        max_new=max_new_positions,
        hold=min_hold_days,
    )

    return {
        "generated_on": str(date.today()),
        "settings": {
            "cadence_days": cadence_days,
            "monthly_budget": monthly_budget,
            "max_new_positions": max_new_positions,
            "min_hold_days": min_hold_days,
            "score_threshold": score_threshold,
        },
        "score_rows": score_rows,
        "llm_prompt": llm_prompt,
    }


@mcp.tool()
def build_quick_wins_context(
    watchlist_csv: str = "NVDA,MSFT,EQQQ.L,XDWT.L,IONQ",
    cadence_days: int = 2,
    monthly_budget: float = 200.0,
    max_new_positions: int = 3,
    min_hold_days: int = 5,
    score_threshold: int = 72,
) -> dict:
    """Short-term / quick-wins scorecard: tighter cadence, shorter minimum hold, more tactical positions."""
    cfg = MemoConfig(
        cadence_days=cadence_days,
        monthly_budget_usd=monthly_budget,
        max_new_positions_per_cycle=max_new_positions,
        min_hold_days=min_hold_days,
        score_threshold=score_threshold,
    )
    watchlist = _parse_watchlist(watchlist_csv)
    scores = run_research_agents(cfg, watchlist)

    score_rows = [
        {
            "ticker": s.ticker,
            "last_close": s.close,
            "technical_score": s.technical_score,
            "momentum_score": s.momentum_score,
            "risk_score": s.risk_score,
            "conviction": s.conviction,
            "action": s.action,
            "entry_zone": s.entry_zone,
            "invalidation": s.invalidation,
            "size_pct": s.size_pct,
            "notes": s.notes,
        }
        for s in scores
    ]

    llm_prompt = (
        "You are a short-term swing trader focused on quick wins (days to weeks). "
        "Using score_rows, suggest up to 3 highest-conviction tactical actions. "
        "Respect: cadence every {cad} days, budget ${budget}/month, max {max_new} new positions per cycle, "
        "minimum hold {hold} days (can exit sooner if invalidation hits). "
        "Output: (1) Top picks, (2) Risk / gap warnings, (3) What to skip."
    ).format(
        cad=cadence_days,
        budget=int(monthly_budget),
        max_new=max_new_positions,
        hold=min_hold_days,
    )

    return {
        "strategy": "quick_wins",
        "generated_on": str(date.today()),
        "settings": {
            "cadence_days": cadence_days,
            "monthly_budget": monthly_budget,
            "max_new_positions": max_new_positions,
            "min_hold_days": min_hold_days,
            "score_threshold": score_threshold,
        },
        "score_rows": score_rows,
        "llm_prompt": llm_prompt,
    }


@mcp.tool()
def scan_quick_wins_news_sentiment(
    watchlist_csv: str = "NVDA,MSFT,EQQQ.L,XDWT.L,IONQ",
    lookback_days: int = 7,
    per_ticker_limit: int = 8,
) -> dict:
    """Scan recent ticker news and compute a lightweight sentiment signal for quick wins."""
    tickers = _parse_watchlist(watchlist_csv)
    per_ticker_limit = max(1, min(per_ticker_limit, 20))
    start_cutoff = datetime.utcnow() - timedelta(days=max(1, lookback_days))

    sentiment_rows: list[dict] = []
    for ticker in tickers:
        try:
            raw_news = yf.Ticker(ticker).get_news(count=per_ticker_limit * 2) or []
        except Exception as exc:  # network/rate-limit/provider issues
            sentiment_rows.append(
                {
                    "ticker": ticker,
                    "status": "error",
                    "error": str(exc),
                    "sentiment_score": 0,
                    "sentiment": "neutral",
                    "headline_count": 0,
                    "headlines": [],
                }
            )
            continue

        normalized: list[dict] = []
        for item in raw_news:
            n = _extract_news_item(item)
            pub = n.get("published_at", "")
            # Keep parser forgiving; if date parsing fails we keep the item.
            if pub:
                try:
                    dt = datetime.fromisoformat(pub.replace("Z", "+00:00"))
                    if dt.replace(tzinfo=None) < start_cutoff:
                        continue
                except Exception:
                    pass
            normalized.append(n)
            if len(normalized) >= per_ticker_limit:
                break

        total_score = 0
        scored: list[dict] = []
        for n in normalized:
            headline_score = _headline_sentiment_score(
                f"{n.get('title', '')} {n.get('summary', '')}"
            )
            total_score += headline_score
            scored.append(
                {
                    "title": n.get("title", ""),
                    "provider": n.get("provider", ""),
                    "published_at": n.get("published_at", ""),
                    "score": headline_score,
                    "link": n.get("link", ""),
                }
            )

        sentiment_rows.append(
            {
                "ticker": ticker,
                "status": "ok",
                "sentiment_score": total_score,
                "sentiment": _sentiment_label(total_score),
                "headline_count": len(scored),
                "headlines": scored,
            }
        )

    ranked = sorted(
        [r for r in sentiment_rows if r.get("status") == "ok"],
        key=lambda x: x.get("sentiment_score", 0),
        reverse=True,
    )

    return {
        "strategy": "quick_wins_news_sentiment",
        "generated_on": str(date.today()),
        "settings": {
            "lookback_days": lookback_days,
            "per_ticker_limit": per_ticker_limit,
        },
        "watchlist": tickers,
        "rows": sentiment_rows,
        "top_bullish": ranked[:3],
        "top_bearish": list(reversed(ranked[-3:])),
    }


@mcp.tool()
def capitol_trades_download_page(
    page: int = 1,
    html_out_path: str = "",
) -> dict:
    """Download one Capitol Trades listing HTML page (for offline CSV conversion).

    Respect https://www.capitoltrades.com/terms-and-conditions — automated bulk downloads may not be allowed.

    Writes raw HTML to ``html_out_path`` (absolute or ~/ path). Default when empty:
    ``<TRADINGAGENTS_HOME>/data/capitol_trades_page_{page}.html`` (creates ``data/`` if needed).
    """
    ta_root = _tradingagents_root()
    out = Path(html_out_path).expanduser() if html_out_path.strip() else ta_root / "data" / f"capitol_trades_page_{page}.html"
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    url = f"https://www.capitoltrades.com/trades?page={max(1, page)}"
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
        method="GET",
    )
    try:
        with urlopen(req, timeout=60) as resp:
            raw = resp.read()
        out.write_bytes(raw)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        return {"ok": False, "error": str(exc), "url": url, "path": str(out)}

    return {"ok": True, "url": url, "bytes": len(raw), "path": str(out)}


@mcp.tool()
def capitol_trades_html_to_csv(
    html_path: str,
    csv_out_path: str,
) -> dict:
    """Parse saved Capitol Trades HTML into CSV (runs TradingAgents ``capitol_trades_html_to_csv.py``)."""
    hp = Path(html_path).expanduser().resolve()
    cp = Path(csv_out_path).expanduser().resolve()
    res = _run_ta_script(
        "capitol_trades_html_to_csv.py",
        ["--html", str(hp), "-o", str(cp)],
    )
    res["html_path"] = str(hp)
    res["csv_out_path"] = str(cp)
    return res


@mcp.tool()
def political_trade_digest(
    csv_path: str,
    days: int = 14,
    limit: int = 40,
) -> dict:
    """Markdown digest from a political-trades CSV (``political_trade_digest.py``)."""
    p = Path(csv_path).expanduser().resolve()
    res = _run_ta_script(
        "political_trade_digest.py",
        ["--csv", str(p), "--days", str(days), "--limit", str(limit)],
    )
    res["csv_path"] = str(p)
    res["markdown"] = res.get("stdout", "") if res.get("ok") else ""
    return res


@mcp.tool()
def alpaca_mirror_csv_preview(
    csv_path: str,
    limit: int = 10,
    days: int = 365,
    side_filter: str = "buy",
    notional: str = "25",
) -> dict:
    """Dry-run Alpaca paper mirror plan from CSV (JSON on stdout). ``side_filter``: buy | sell | all."""
    p = Path(csv_path).expanduser().resolve()
    sf = side_filter if side_filter in ("buy", "sell", "all") else "buy"
    res = _run_ta_script(
        "alpaca_mirror_csv_trades.py",
        [
            "--csv",
            str(p),
            "--limit",
            str(limit),
            "--days",
            str(days),
            "--side-filter",
            sf,
            "--notional",
            str(notional),
        ],
    )
    res["csv_path"] = str(p)
    return res


@mcp.tool()
def alpaca_mirror_csv_execute(
    csv_path: str,
    limit: int = 3,
    days: int = 30,
    side_filter: str = "buy",
    notional: str = "25",
    sell_fraction: float = 1.0,
    ack_delayed_public_disclosures: bool = False,
) -> dict:
    """Submit Alpaca **paper** orders from CSV. Requires ``ack_delayed_public_disclosures=true``.

    Uses APCA_* keys from your TradingAgents ``.env``. Keep ``limit`` tiny until you trust sizing.
    """
    if not ack_delayed_public_disclosures:
        return {
            "ok": False,
            "error": "Refused: set ack_delayed_public_disclosures=true after reading disclosures lag warnings.",
        }
    p = Path(csv_path).expanduser().resolve()
    sf = side_filter if side_filter in ("buy", "sell", "all") else "buy"
    res = _run_ta_script(
        "alpaca_mirror_csv_trades.py",
        [
            "--csv",
            str(p),
            "--limit",
            str(limit),
            "--days",
            str(days),
            "--side-filter",
            sf,
            "--notional",
            str(notional),
            "--sell-fraction",
            str(sell_fraction),
            "--execute",
            "--ack-delayed-public-disclosures",
        ],
        timeout=300,
    )
    res["csv_path"] = str(p)
    return res


@mcp.tool()
def deploy_portfolio_site(domain: str | None = None) -> dict:
    """Publish portfolio-reveal-site via Surge (npx surge). Requires `surge` login on the machine."""
    site_dir = _portfolio_site_dir()
    deploy_sh = site_dir / "deploy.sh"
    if not deploy_sh.is_file():
        return {"ok": False, "error": f"deploy.sh missing under {site_dir}"}

    cmd: list[str] = ["bash", str(deploy_sh)]
    if domain:
        cmd.append(domain)

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(site_dir),
            capture_output=True,
            text=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "deploy timed out after 120s"}

    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "site_dir": str(site_dir),
        "domain_arg": domain,
    }


def main() -> None:
    mcp.run()

