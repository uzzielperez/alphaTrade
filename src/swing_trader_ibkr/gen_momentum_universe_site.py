"""Generate portfolio-reveal-site/data/momentum-universe.json for the Momentum & Universe slide."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _out_path() -> Path:
    return _repo_root() / "portfolio-reveal-site" / "data" / "momentum-universe.json"


def _round(v: float, n: int = 4) -> float:
    return round(float(v), n)


def _improvement_tips(
    tickers: list[dict[str, Any]],
    themes: list[dict[str, Any]],
    metrics: dict[str, Any],
) -> list[dict[str, str]]:
    tips: list[dict[str, str]] = []

    high_vol = [t for t in tickers if (t.get("vol20") or 0) > 0.45]
    if high_vol:
        names = ", ".join(t["ticker"] for t in high_vol[:4])
        tips.append(
            {
                "priority": "high",
                "title": "Trim high-volatility names",
                "body": (
                    f"{names} have annualized vol >45%. They inflate backtest alpha but worsen "
                    f"Sharpe and drawdown. Consider swapping for steadier large caps in "
                    f"config/news_themes.json seeds."
                ),
            }
        )

    below = [t for t in tickers if not t.get("eligible")]
    if len(below) >= len(tickers) // 2:
        tips.append(
            {
                "priority": "medium",
                "title": "Watchlist is mostly below threshold",
                "body": (
                    f"Only {metrics.get('eligible_count', 0)} of {len(tickers)} names clear "
                    f"conviction {metrics.get('score_threshold', 72)}. Add fresher momentum "
                    f"candidates via news scan or new theme seeds."
                ),
            }
        )

    weak_mom = sorted(tickers, key=lambda x: x.get("ret30", 0))[:2]
    if weak_mom and weak_mom[0].get("ret30", 0) < -0.05:
        tips.append(
            {
                "priority": "medium",
                "title": "Rotate weak momentum",
                "body": (
                    f"{weak_mom[0]['ticker']} is down ~{abs(weak_mom[0]['ret30'] * 100):.0f}% "
                    f"over 30 days — momentum agent penalizes this. Re-run "
                    f"swing-ibkr news apply after updating seeds."
                ),
            }
        )

    if themes:
        thin = [th for th in themes if (th.get("headline_count") or 0) < 6]
        if thin:
            tips.append(
                {
                    "priority": "low",
                    "title": "Thin news coverage",
                    "body": (
                        f"Themes with few headlines ({', '.join(th['label'] for th in thin)}): "
                        f"add keywords or seeds in config/news_themes.json so the scanner "
                        f"surfaces more liquid names."
                    ),
                }
            )

    tips.append(
        {
            "priority": "info",
            "title": "Improve momentum signal (strategy.py)",
            "body": (
                "Raise MOM_WEIGHT (currently 35%) to favor trend; use relative momentum "
                "(stock vs benchmark) in autoresearch experiments. Run swing-ibkr autoresearch run "
                "and KEEP only if risk_adjusted_alpha improves."
            ),
        }
    )

    tips.append(
        {
            "priority": "info",
            "title": "Universe workflow",
            "body": (
                "Edit config/news_themes.json → swing-ibkr news apply → "
                "swing-ibkr autoresearch prepare --refresh-data → autoresearch run → redeploy site."
            ),
        }
    )
    return tips


def build_payload() -> dict[str, Any]:
    sys.path.insert(0, str(_repo_root() / "src"))
    ar = _repo_root() / "autoresearch"
    sys.path.insert(0, str(ar))

    import prepare  # noqa: WPS433
    import strategy  # noqa: WPS433

    from swing_trader_ibkr.news_watchlist import scan_theme_news
    from swing_trader_ibkr.paper_trial import _load_news_context, score_current_picks
    from swing_trader_ibkr.research import _close_series

    signal = score_current_picks()
    news_ctx = _load_news_context()
    cfg = prepare.default_config()

    # Benchmark 30d return for relative momentum
    bench_ret30 = 0.0
    try:
        hist = prepare.load_history(cfg)
        bench = prepare.benchmark_close(hist, cfg)
        if len(bench) > 31:
            bench_ret30 = float(bench.iloc[-1] / bench.iloc[-31] - 1)
    except Exception:
        pass

    tickers: list[dict[str, Any]] = []
    hist = prepare.load_history(cfg)
    for row in signal.get("scores", []):
        ticker = row["ticker"]
        news = news_ctx.get(ticker) or {}
        eligible = row.get("conviction", 0) >= strategy.SCORE_THRESHOLD

        ret10, ret30, vol20 = 0.0, 0.0, 0.0
        df = hist.get(ticker)
        if df is not None and not df.empty:
            close = _close_series(df)
            if len(close) > 11:
                ret10 = float(close.iloc[-1] / close.iloc[-11] - 1)
            if len(close) > 31:
                ret30 = float(close.iloc[-1] / close.iloc[-31] - 1)
            rets = close.pct_change().dropna()
            if not rets.empty:
                vol20 = float(rets.tail(20).std() * (252**0.5))

        rel_mom = ret30 - bench_ret30

        tickers.append(
            {
                "ticker": ticker,
                "conviction": row.get("conviction"),
                "rank": row.get("rank"),
                "eligible": eligible,
                "selected": row.get("selected", False),
                "technical": row.get("technical"),
                "momentum": row.get("momentum"),
                "risk": row.get("risk"),
                "ret10": _round(ret10),
                "ret30": _round(ret30),
                "rel_mom30": _round(rel_mom),
                "vol20": _round(vol20),
                "theme": news.get("theme"),
                "headline_count": news.get("headline_count"),
                "sentiment_score": news.get("sentiment_score"),
            }
        )

    tickers.sort(key=lambda x: x.get("ret30", 0), reverse=True)

    # Theme universe from news scan
    scan = scan_theme_news()
    themes: list[dict[str, Any]] = []
    for theme_id, block in (scan.get("theme_summaries") or {}).items():
        top = block.get("top") or []
        themes.append(
            {
                "id": theme_id,
                "label": block.get("label", theme_id),
                "total_headlines": block.get("total_headlines", 0),
                "top_tickers": [r.get("ticker") for r in top[:3]],
                "top_scores": [r.get("composite_score", 0) for r in top[:3]],
                "headline_count": sum(r.get("headline_count", 0) for r in top[:3]),
                "avg_sentiment": (
                    sum(r.get("sentiment_score", 0) for r in top[:3]) / max(len(top[:3]), 1)
                ),
            }
        )

    eligible_count = sum(1 for t in tickers if t.get("eligible"))
    avg_vol = sum(t.get("vol20", 0) for t in tickers) / max(len(tickers), 1)
    avg_ret30 = sum(t.get("ret30", 0) for t in tickers) / max(len(tickers), 1)

    # Load backtest sharpe/alpha if available
    bt_metrics: dict[str, Any] = {}
    champ_path = ar / "experiments" / "champion.json"
    if champ_path.is_file():
        champ = json.loads(champ_path.read_text(encoding="utf-8"))
        m = champ.get("metrics") or {}
        bt_metrics = {
            "alpha_annualized": m.get("alpha_annualized"),
            "sharpe": m.get("sharpe"),
            "max_drawdown": m.get("max_drawdown"),
            "hit_rate": m.get("hit_rate"),
            "mom_weight": champ.get("strategy_snapshot", {}).get("MOM_WEIGHT", strategy.MOM_WEIGHT),
        }

    return {
        "generated_on": str(date.today()),
        "benchmark": cfg.benchmark,
        "benchmark_ret30": _round(bench_ret30),
        "watchlist": list(cfg.watchlist),
        "agent_weights": {
            "technical": strategy.TECH_WEIGHT,
            "momentum": strategy.MOM_WEIGHT,
            "risk": strategy.RISK_WEIGHT,
        },
        "rules": {
            "score_threshold": strategy.SCORE_THRESHOLD,
            "max_positions": strategy.MAX_POSITIONS,
            "hold_days": cfg.hold_days,
            "rebalance_days": cfg.rebalance_days,
        },
        "universe_health": {
            "ticker_count": len(tickers),
            "eligible_count": eligible_count,
            "avg_vol20": _round(avg_vol),
            "avg_ret30": _round(avg_ret30),
            "bench_ret30": _round(bench_ret30),
        },
        "tickers": tickers,
        "themes": themes,
        "backtest": bt_metrics,
        "improvement_tips": _improvement_tips(
            tickers,
            themes,
            {
                "eligible_count": eligible_count,
                "score_threshold": strategy.SCORE_THRESHOLD,
            },
        ),
        "momentum_explainer": {
            "what": (
                "Momentum scores how much the stock has risen recently (10-day and 30-day returns). "
                "Strong recent gains add points; sharp declines subtract. It is 35% of conviction."
            ),
            "sharpe": (
                "Sharpe ratio measures return per unit of volatility. Higher Sharpe means smoother "
                "gains. Raw alpha can look huge on volatile watchlists while Sharpe and drawdown "
                "tell you if the ride is survivable."
            ),
            "universe": (
                "The universe is your candidate pool from config/news_themes.json — not the whole market. "
                "Better seeds and keywords → better headlines → better tickers to score."
            ),
        },
    }


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args(argv)

    payload = build_payload()
    out = args.out or _out_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(out), "tickers": len(payload["tickers"])}, indent=2))


if __name__ == "__main__":
    main()
