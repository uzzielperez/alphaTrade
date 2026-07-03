"""Generate a dated TradingView-first decision memo."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path


DEFAULT_WATCHLIST = ["SPY", "QQQ", "IWM", "AAPL", "MSFT"]


@dataclass(frozen=True)
class MemoConfig:
    cadence_days: int = 3
    monthly_budget_usd: float = 200.0
    max_new_positions_per_cycle: int = 2
    min_hold_days: int = 15
    score_threshold: int = 80


def _parse_watchlist(raw: str | None) -> list[str]:
    if not raw:
        return DEFAULT_WATCHLIST
    parts = [p.strip().upper() for p in raw.split(",")]
    return [p for p in parts if p]


def render_memo(config: MemoConfig, watchlist: list[str], today: date | None = None) -> str:
    d = today or date.today()
    next_review = d + timedelta(days=config.cadence_days)
    watch_items = "\n".join(f"- {t}" for t in watchlist)

    return f"""# Decision Memo ({d.isoformat()})

## Objective
- Cadence: every {config.cadence_days} day(s), manual execution in TradingView.
- Budget policy: add up to ${config.monthly_budget_usd:.0f}/month.
- Turnover guardrails: min hold {config.min_hold_days} days, max {config.max_new_positions_per_cycle} new positions per cycle.

## Universe
{watch_items}

## Signal Rules (Fill-in)
- Enter/add only if conviction score >= {config.score_threshold}/100.
- Skip low-conviction setups even if this is a review day.
- Exit/trim if thesis invalidates or risk level is breached.

## Action Sheet (Fill-in)
| Ticker | Conviction (0-100) | Action (Buy/Add/Hold/Trim/Exit) | Entry Zone | Stop/Invalidation | Size % |
|---|---:|---|---|---|---:|
| | | | | | |
| | | | | | |
| | | | | | |

## Tax-Aware Notes
- Prefer fewer, higher-conviction trades.
- Avoid unnecessary churn if edge is weak.
- Record rationale for each action to review behavior over time.

## Next Review
- {next_review.isoformat()}
"""


def write_memo_file(
    output_dir: Path,
    config: MemoConfig,
    watchlist: list[str],
    today: date | None = None,
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    d = today or date.today()
    path = output_dir / f"decision-memo-{d.isoformat()}.md"
    path.write_text(render_memo(config, watchlist, today=d), encoding="utf-8")
    return path

