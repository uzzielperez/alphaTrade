"""Fixed evaluation harness — do not let the AI agent edit this file.

Runs a walk-forward backtest using ``strategy.py`` and reports comparable metrics.
Inspired by karpathy/autoresearch fixed time budget + single primary metric.
"""

from __future__ import annotations

import importlib
import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
import pandas as pd

from swing_trader_ibkr.research import _close_series

import prepare
import strategy


@dataclass(frozen=True)
class PeriodResult:
    start: str
    end: str
    tickers: tuple[str, ...]
    strategy_return: float
    benchmark_return: float


@dataclass(frozen=True)
class EquityPoint:
    date: str
    strategy: float
    benchmark: float
    drawdown: float


@dataclass(frozen=True)
class EvaluationResult:
    primary_metric: float
    primary_metric_name: str
    annualized_return: float
    benchmark_annualized_return: float
    alpha_annualized: float
    sharpe: float
    max_drawdown: float
    hit_rate: float
    n_periods: int
    periods: list[PeriodResult]
    equity_curve: list[EquityPoint]
    config: dict[str, Any]
    strategy_snapshot: dict[str, Any]


def _reload_strategy() -> Any:
    return importlib.reload(strategy)


def _period_return_with_stop(
    close: pd.Series,
    entry_idx: int,
    hold_days: int,
    stop_pct: float,
) -> float:
    entry = float(close.iloc[entry_idx])
    stop_level = entry * (1.0 - stop_pct)
    end_idx = min(entry_idx + hold_days, len(close) - 1)
    window = close.iloc[entry_idx + 1 : end_idx + 1]
    for px in window:
        if float(px) <= stop_level:
            return (stop_level / entry) - 1.0
    return (float(close.iloc[end_idx]) / entry) - 1.0


def _max_drawdown(equity: np.ndarray) -> float:
    if len(equity) < 2:
        return 0.0
    peak = np.maximum.accumulate(equity)
    dd = equity / peak - 1.0
    return float(dd.min())


def _annualize(total_return: float, n_days: int) -> float:
    if n_days <= 0:
        return 0.0
    years = n_days / 252.0
    if years <= 0:
        return 0.0
    return (1.0 + total_return) ** (1.0 / years) - 1.0


def run_evaluation(
    cfg: prepare.RunConfig | None = None,
    *,
    refresh_data: bool = False,
) -> EvaluationResult:
    strat = _reload_strategy()
    cfg = cfg or prepare.default_config()
    history = prepare.load_history(cfg, refresh=refresh_data)
    bench = prepare.benchmark_close(history, cfg)

    dates = bench.index
    if len(dates) < prepare.MIN_HISTORY_BARS + cfg.hold_days + 5:
        raise ValueError("Not enough benchmark history for walk-forward evaluation")

    cost = cfg.transaction_cost_bps / 10_000.0
    period_rows: list[PeriodResult] = []
    equity = 1.0
    equity_curve = [equity]

    start_i = prepare.MIN_HISTORY_BARS
    for i in range(start_i, len(dates) - cfg.hold_days, cfg.rebalance_days):
        as_of = dates[i]
        scores: list[tuple[str, int]] = []
        for ticker in cfg.watchlist:
            df = history.get(ticker)
            if df is None or df.empty:
                continue
            close = _close_series(df).sort_index()
            slice_df = df.loc[close.index <= as_of]
            if len(slice_df) < prepare.MIN_HISTORY_BARS:
                continue
            conv, _ = strat.conviction(slice_df)
            scores.append((ticker, conv))

        picks = strat.select_positions(scores)
        bench_ret = float(bench.iloc[i + cfg.hold_days] / bench.iloc[i] - 1.0)

        if not picks:
            period_rows.append(
                PeriodResult(
                    start=str(as_of.date()),
                    end=str(dates[i + cfg.hold_days].date()),
                    tickers=(),
                    strategy_return=0.0,
                    benchmark_return=bench_ret,
                )
            )
            equity_curve.append(equity)
            continue

        ticker_rets: list[float] = []
        for ticker in picks:
            df = history.get(ticker)
            if df is None:
                continue
            close = _close_series(df).sort_index()
            idx = close.index.get_indexer([as_of], method="pad")[0]
            if idx < 0 or idx + cfg.hold_days >= len(close):
                continue
            ticker_rets.append(_period_return_with_stop(close, idx, cfg.hold_days, strat.STOP_PCT))

        if not ticker_rets:
            continue

        strat_ret = float(np.mean(ticker_rets)) - cost
        bench_ret = bench_ret - cost
        period_rows.append(
            PeriodResult(
                start=str(as_of.date()),
                end=str(dates[i + cfg.hold_days].date()),
                tickers=tuple(picks),
                strategy_return=strat_ret,
                benchmark_return=bench_ret,
            )
        )
        equity *= 1.0 + strat_ret
        equity_curve.append(equity)

    if not period_rows:
        raise ValueError("Backtest produced zero periods — check watchlist and data cache")

    strat_total = equity - 1.0
    bench_equity = 1.0
    bench_curve = [bench_equity]
    for p in period_rows:
        bench_equity *= 1.0 + p.benchmark_return
        bench_curve.append(bench_equity)
    bench_total = bench_equity - 1.0

    n_days = len(period_rows) * cfg.hold_days
    ann = _annualize(strat_total, n_days)
    bench_ann = _annualize(bench_total, n_days)
    alpha = ann - bench_ann

    rets = np.array([p.strategy_return for p in period_rows], dtype=float)
    sharpe = 0.0
    if rets.std() > 1e-12:
        sharpe = float((rets.mean() / rets.std()) * math.sqrt(252.0 / cfg.hold_days))

    mdd = _max_drawdown(np.array(equity_curve, dtype=float))
    hits = sum(1 for p in period_rows if p.strategy_return > p.benchmark_return)
    hit_rate = hits / len(period_rows)

    primary = alpha - 0.35 * abs(mdd)

    strategy_snapshot = {
        "TECH_WEIGHT": strat.TECH_WEIGHT,
        "MOM_WEIGHT": strat.MOM_WEIGHT,
        "RISK_WEIGHT": strat.RISK_WEIGHT,
        "SCORE_THRESHOLD": strat.SCORE_THRESHOLD,
        "MAX_POSITIONS": strat.MAX_POSITIONS,
        "STOP_PCT": strat.STOP_PCT,
    }

    eq_arr = np.array(equity_curve, dtype=float)
    peak = np.maximum.accumulate(eq_arr)
    dd_series = eq_arr / peak - 1.0
    equity_points: list[EquityPoint] = []
    for j, p in enumerate(period_rows):
        equity_points.append(
            EquityPoint(
                date=p.end,
                strategy=round(float(equity_curve[j + 1]), 6),
                benchmark=round(float(bench_curve[j + 1]), 6),
                drawdown=round(float(dd_series[j + 1]), 6),
            )
        )

    return EvaluationResult(
        primary_metric=primary,
        primary_metric_name=prepare.PRIMARY_METRIC_NAME,
        annualized_return=ann,
        benchmark_annualized_return=bench_ann,
        alpha_annualized=alpha,
        sharpe=sharpe,
        max_drawdown=mdd,
        hit_rate=hit_rate,
        n_periods=len(period_rows),
        periods=period_rows,
        equity_curve=equity_points,
        config=prepare.config_dict(cfg),
        strategy_snapshot=strategy_snapshot,
    )


def result_to_dict(result: EvaluationResult, *, tail_periods: int | None = 12) -> dict[str, Any]:
    periods = result.periods
    if tail_periods is not None:
        periods = periods[-tail_periods:]
    d = asdict(result)
    d["periods"] = [asdict(p) for p in periods]
    d["equity_curve"] = [asdict(p) for p in result.equity_curve]
    return d


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    ar = Path(__file__).resolve().parent
    root = ar.parent
    sys.path.insert(0, str(ar))
    sys.path.insert(0, str(root / "src"))

    out = run_evaluation()
    print(json.dumps(result_to_dict(out), indent=2, default=str))
