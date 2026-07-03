"""Generate portfolio-reveal-site/data/quick-wins.json for the static Quick Wins slide."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from swing_trader_ibkr.memo import MemoConfig, _parse_watchlist
from swing_trader_ibkr.research import run_research_agents


def _repo_root() -> Path:
    # .../src/swing_trader_ibkr/gen_quick_wins_site.py -> repo root is parent.parent.parent
    return Path(__file__).resolve().parent.parent.parent


DEMO_ROWS = [
    {
        "ticker": "NVDA",
        "last_close": 209.25,
        "technical_score": 90,
        "momentum_score": 90,
        "risk_score": 70,
        "conviction": 85,
        "action": "Buy",
        "entry_zone": "193.03 - 196.93",
        "invalidation": "< 194.6",
        "size_pct": 21,
        "notes": "Demo row — run generator with Yahoo Finance access for live scores.",
    },
    {
        "ticker": "MSFT",
        "last_close": 424.46,
        "technical_score": 90,
        "momentum_score": 90,
        "risk_score": 45,
        "conviction": 79,
        "action": "Hold",
        "entry_zone": "397.59 - 405.62",
        "invalidation": "< 394.75",
        "size_pct": 10,
        "notes": "Demo row — replace via swing-ibkr-gen-quick-wins.",
    },
]


def build_payload(watchlist_csv: str, cfg: MemoConfig) -> dict:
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
    demo_mode = len(score_rows) == 0
    if demo_mode:
        score_rows = DEMO_ROWS

    out: dict = {
        "strategy": "quick_wins",
        "generated_on": str(date.today()),
        "settings": {
            "cadence_days": cfg.cadence_days,
            "monthly_budget": cfg.monthly_budget_usd,
            "max_new_positions": cfg.max_new_positions_per_cycle,
            "min_hold_days": cfg.min_hold_days,
            "score_threshold": cfg.score_threshold,
        },
        "watchlist": watchlist,
        "score_rows": score_rows,
    }
    if demo_mode:
        out["demo"] = True
        out["demo_note"] = (
            "Live Yahoo Finance fetch returned no rows (offline or rate-limited). "
            "Re-run on a connected machine: swing-ibkr-gen-quick-wins"
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--watchlist",
        default="NVDA,MSFT,EQQQ.L,XDWT.L,IONQ",
        help="Comma-separated tickers (same as build_quick_wins_context)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output JSON path (default: portfolio-reveal-site/data/quick-wins.json)",
    )
    args = parser.parse_args()

    cfg = MemoConfig(
        cadence_days=2,
        monthly_budget_usd=200.0,
        max_new_positions_per_cycle=3,
        min_hold_days=5,
        score_threshold=72,
    )
    payload = build_payload(args.watchlist, cfg)

    root = _repo_root()
    out_path = Path(args.out) if args.out else root / "portfolio-reveal-site" / "data" / "quick-wins.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {out_path} ({len(payload['score_rows'])} rows)")


if __name__ == "__main__":
    main()
