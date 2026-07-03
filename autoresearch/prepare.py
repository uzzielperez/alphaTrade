"""Fixed infrastructure for autoresearch — do not let the AI agent edit this file.

Downloads price history, defines the benchmark, and exposes shared constants.
Inspired by karpathy/autoresearch ``prepare.py`` (fixed runtime + data prep).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from swing_trader_ibkr.research import _close_series, fetch_price_history

ROOT = Path(__file__).resolve().parent
CACHE_DIR = ROOT / "cache"
EXPERIMENTS_DIR = ROOT / "experiments"

# --- fixed experiment contract (human adjusts in prepare.py, not the agent) ---

BENCHMARK_TICKER = "CSPX.L"

# Tactical names only — core ETFs (VWCE/VUAA/CSPX) are the 70% sleeve, not scored here.
OPPORTUNISTIC_WATCHLIST = [
    "NVDA",
    "MSFT",
    "IONQ",
    "EQQQ.L",
    "XDWT.L",
]
DEFAULT_WATCHLIST = OPPORTUNISTIC_WATCHLIST

LOOKBACK_DAYS = 504  # ~2y daily bars
REBALANCE_DAYS = 5  # rescore ~weekly (aligns with quick-wins cadence)
MIN_HISTORY_BARS = 60
HOLD_DAYS = 20  # ~4 weeks per pick; opportunistic sleeve horizon (not the 70% core)
TRANSACTION_COST_BPS = 10  # round-trip friction per position change

# Stated goal for the 10% sleeve (shown on site; autoresearch tries to beat this in backtest)
ALPHA_TARGET_ANNUAL = 0.03  # +3%/yr vs CSPX.L

# Primary leaderboard metric (higher is better). evaluate.py implements this.
PRIMARY_METRIC_NAME = "risk_adjusted_alpha"


@dataclass(frozen=True)
class RunConfig:
    watchlist: tuple[str, ...]
    benchmark: str
    lookback_days: int
    rebalance_days: int
    hold_days: int
    transaction_cost_bps: float
    as_of: str


def load_watchlist() -> list[str]:
    """Prefer news-scanned watchlist.json when present."""
    try:
        import sys
        root = Path(__file__).resolve().parent.parent
        if str(root / "src") not in sys.path:
            sys.path.insert(0, str(root / "src"))
        from swing_trader_ibkr.news_watchlist import load_generated_watchlist

        generated = load_generated_watchlist()
        if generated:
            return generated
    except Exception:
        pass
    return list(DEFAULT_WATCHLIST)


def default_config(watchlist: list[str] | None = None) -> RunConfig:
    wl = tuple(watchlist or load_watchlist())
    return RunConfig(
        watchlist=wl,
        benchmark=BENCHMARK_TICKER,
        lookback_days=LOOKBACK_DAYS,
        rebalance_days=REBALANCE_DAYS,
        hold_days=HOLD_DAYS,
        transaction_cost_bps=TRANSACTION_COST_BPS,
        as_of=date.today().isoformat(),
    )


def _cache_path(cfg: RunConfig) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    key = "_".join([cfg.benchmark, *cfg.watchlist, str(cfg.lookback_days)])
    safe = "".join(c if c.isalnum() or c in "._-" else "-" for c in key)
    return CACHE_DIR / f"history_{safe}.json"


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    frame = df.copy()
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = [str(col[0]) for col in frame.columns]
    else:
        renamed: dict[str, str] = {}
        for col in frame.columns:
            name = str(col)
            for base in ("Close", "High", "Low", "Open", "Volume"):
                if name == base or name.startswith(f"{base}_"):
                    renamed[name] = base
                    break
        if renamed:
            frame = frame.rename(columns=renamed)
    return frame


def _frame_to_records(df: pd.DataFrame) -> dict:
    frame = _normalize_columns(df)
    out = frame.reset_index()
    date_col = out.columns[0]
    out[date_col] = out[date_col].astype(str)
    payload = out.to_dict(orient="list")
    return {str(k): v for k, v in payload.items()}


def _records_to_frame(payload: dict) -> pd.DataFrame:
    df = pd.DataFrame(payload)
    if df.empty:
        return df
    date_col = df.columns[0]
    df[date_col] = pd.to_datetime(df[date_col])
    df = df.set_index(date_col)
    return df


def load_history(cfg: RunConfig, *, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """Load OHLCV history for benchmark + watchlist (cached on disk)."""
    path = _cache_path(cfg)
    tickers = list(dict.fromkeys([cfg.benchmark, *cfg.watchlist]))

    if path.is_file() and not refresh:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {t: _records_to_frame(raw[t]) for t in tickers if t in raw}

    fetched = fetch_price_history(tickers, lookback_days=cfg.lookback_days)
    fetched = {t: _normalize_columns(df) for t, df in fetched.items()}
    payload = {t: _frame_to_records(df) for t, df in fetched.items()}
    path.write_text(json.dumps(payload), encoding="utf-8")
    return fetched


def benchmark_close(history: dict[str, pd.DataFrame], cfg: RunConfig) -> pd.Series:
    df = history.get(cfg.benchmark)
    if df is None or df.empty:
        raise ValueError(f"No benchmark data for {cfg.benchmark}")
    return _close_series(df).sort_index()


def config_dict(cfg: RunConfig) -> dict:
    return asdict(cfg)


if __name__ == "__main__":
    cfg = default_config()
    hist = load_history(cfg, refresh=True)
    bars = {t: len(hist[t]) for t in hist}
    print(json.dumps({"config": config_dict(cfg), "bars": bars}, indent=2))
