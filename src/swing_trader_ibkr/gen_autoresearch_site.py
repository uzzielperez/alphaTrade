"""Generate portfolio-reveal-site/data/autoresearch.json for the Autoresearch Lab slide."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _ar_dir() -> Path:
    return _repo_root() / "autoresearch"


def _load_experiment_log(ar_dir: Path, limit: int = 20) -> list[dict]:
    log_path = ar_dir / "experiments" / "log.jsonl"
    if not log_path.is_file():
        return []
    rows: list[dict] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-limit:]


def _load_champion(ar_dir: Path) -> dict | None:
    path = ar_dir / "experiments" / "champion.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _build_strategy_definition(cfg: dict, snap: dict) -> dict:
    import prepare  # noqa: WPS433
    import strategy  # noqa: WPS433

    watchlist = list(cfg.get("watchlist") or [])
    rebalance = cfg.get("rebalance_days", 5)
    hold = cfg.get("hold_days", 10)
    threshold = snap.get("SCORE_THRESHOLD", strategy.SCORE_THRESHOLD)
    max_pos = snap.get("MAX_POSITIONS", strategy.MAX_POSITIONS)
    stop = snap.get("STOP_PCT", strategy.STOP_PCT)
    tw = snap.get("TECH_WEIGHT", strategy.TECH_WEIGHT)
    mw = snap.get("MOM_WEIGHT", strategy.MOM_WEIGHT)
    rw = snap.get("RISK_WEIGHT", strategy.RISK_WEIGHT)

    return {
        "name": "Opportunistic tactical sleeve",
        "portfolio_role": (
            "The 10% opportunistic slice of your DCA 70/20/10 plan. "
            "Core (70%) and quantum satellites (20%) are separate; this ruleset only governs "
            "when to deploy the tactical tranche."
        ),
        "hypothesis": (
            "Names with strong trend + momentum and acceptable volatility/drawdown "
            "outperform the S&P 500 benchmark over short hold windows, net of a fixed stop."
        ),
        "universe": watchlist,
        "benchmark": cfg.get("benchmark", "CSPX.L"),
        "goal": f"Beat {cfg.get('benchmark', 'CSPX.L')} by at least {prepare.ALPHA_TARGET_ANNUAL:.0%}/yr (your alpha target).",
        "alpha_target_annual": prepare.ALPHA_TARGET_ANNUAL,
        "primary_metric_explain": (
            "risk_adjusted_alpha = annualized alpha vs benchmark − 0.35 × |max drawdown|. Higher is better."
        ),
        "how_one_cycle_works": [
            f"Every {rebalance} trading days (~1 week), score every ticker in the opportunistic watchlist using only past prices.",
            f"Rank by conviction (0–100). Take up to {max_pos} names with conviction ≥ {threshold} — these are the stocks for this cycle.",
            f"Hold those picks for {hold} trading days (~{hold // 5} weeks). Equal weight in the backtest.",
            f"Exit early if any pick falls {stop:.0%} below its entry (stop loss).",
            "If no name clears the threshold → stay in cash for that cycle (0% return; benchmark still runs).",
            f"Compare total sleeve return vs {cfg.get('benchmark', 'CSPX.L')} to measure alpha.",
        ],
        "cadence": {
            "rebalance_every_days": rebalance,
            "hold_days": hold,
            "hold_weeks_approx": round(hold / 5),
            "transaction_cost_bps": cfg.get("transaction_cost_bps", 10),
            "summary": (
                f"Every {rebalance} trading days (~1 week), rescore; hold each pick {hold} days (~{hold // 5} weeks)."
            ),
        },
        "conviction": {
            "formula": f"round({tw:.0%}×technical + {mw:.0%}×momentum + {rw:.0%}×risk)",
            "weights": {"technical": tw, "momentum": mw, "risk": rw},
        },
        "agents": [
            {
                "name": "Technical",
                "weight_pct": int(round(tw * 100)),
                "rules": [
                    f"Base score {strategy.TECH_BASE}",
                    f"Price vs 20-day MA: {strategy.TECH_ABOVE_MA20:+d} if above, {strategy.TECH_BELOW_MA20:+d} if below",
                    f"20-day vs 50-day MA: {strategy.TECH_MA20_ABOVE_MA50:+d} if bullish stack, {strategy.TECH_MA20_BELOW_MA50:+d} if not",
                    f"RSI(14): {strategy.TECH_RSI_OVERSOLD:+d} if < {strategy.RSI_OVERSOLD_LEVEL}, {strategy.TECH_RSI_OVERBOUGHT:+d} if > {strategy.RSI_OVERBOUGHT_LEVEL}",
                ],
            },
            {
                "name": "Momentum",
                "weight_pct": int(round(mw * 100)),
                "rules": [
                    f"Base score {strategy.MOM_BASE}",
                    f"30-day return > {strategy.MOM_RET30_STRONG:.0%}: {strategy.MOM_RET30_STRONG_SCORE:+d}; < {strategy.MOM_RET30_WEAK:.0%}: {strategy.MOM_RET30_WEAK_SCORE:+d}",
                    f"10-day return > {strategy.MOM_RET10_STRONG:.0%}: {strategy.MOM_RET10_STRONG_SCORE:+d}; < {strategy.MOM_RET10_WEAK:.0%}: {strategy.MOM_RET10_WEAK_SCORE:+d}",
                ],
            },
            {
                "name": "Risk",
                "weight_pct": int(round(rw * 100)),
                "rules": [
                    f"Base score {strategy.RISK_BASE}",
                    f"Penalize high vol (20d annualized): > {strategy.RISK_VOL_HIGH:.0%} ({strategy.RISK_VOL_HIGH_PENALTY:+d}), > {strategy.RISK_VOL_MED:.0%} ({strategy.RISK_VOL_MED_PENALTY:+d})",
                    f"Penalize drawdown from peak: < {strategy.RISK_DD_DEEP:.0%} ({strategy.RISK_DD_DEEP_PENALTY:+d}), < {strategy.RISK_DD_MED:.0%} ({strategy.RISK_DD_MED_PENALTY:+d})",
                ],
            },
        ],
        "portfolio_rules": {
            "entry": f"Conviction ≥ {threshold} (0–100 scale)",
            "selection": f"Take up to {max_pos} highest-conviction names per rebalance",
            "sizing": "Equal weight across selected names in the backtest",
            "stop": f"Exit if price falls {stop:.0%} below entry during the hold window",
            "no_signal": "If nothing clears the threshold → stay in cash for that window (0% strategy return)",
            "lookahead": "Each score uses only prices on or before the rebalance date",
        },
        "source_file": "autoresearch/strategy.py",
    }


def build_payload(*, refresh_data: bool = False) -> dict:
    ar = _ar_dir()
    sys.path.insert(0, str(ar))
    sys.path.insert(0, str(_repo_root() / "src"))

    import evaluate  # noqa: WPS433
    import prepare  # noqa: WPS433

    cfg = prepare.default_config()
    try:
        result = evaluate.run_evaluation(cfg, refresh_data=refresh_data)
        metrics = evaluate.result_to_dict(result, tail_periods=None)
        demo = False
        demo_note = ""
    except Exception as exc:
        metrics = {
            "primary_metric": 0.0,
            "primary_metric_name": prepare.PRIMARY_METRIC_NAME,
            "annualized_return": 0.0,
            "benchmark_annualized_return": 0.0,
            "alpha_annualized": 0.0,
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "hit_rate": 0.0,
            "n_periods": 0,
            "periods": [],
            "equity_curve": [],
            "config": prepare.config_dict(cfg),
            "strategy_snapshot": {},
        }
        demo = True
        demo_note = f"Backtest failed: {exc}. Run swing-ibkr-gen-autoresearch on a connected machine."

    champion = _load_champion(ar)
    experiments = _load_experiment_log(ar)

    period_bars = [
        {
            "date": p["end"],
            "excess": round(p["strategy_return"] - p["benchmark_return"], 6),
            "strategy_return": p["strategy_return"],
            "benchmark_return": p["benchmark_return"],
            "tickers": list(p.get("tickers") or []),
        }
        for p in metrics.get("periods", [])
    ]

    periods = metrics.get("periods", [])
    latest_with_picks = next((p for p in reversed(periods) if p.get("tickers")), None)
    alpha = metrics.get("alpha_annualized", 0.0)
    alpha_target = prepare.ALPHA_TARGET_ANNUAL

    return {
        "strategy": "autoresearch",
        "generated_on": str(date.today()),
        "demo": demo,
        "demo_note": demo_note,
        "benchmark_label": metrics.get("config", {}).get("benchmark", "CSPX.L"),
        "strategy_definition": _build_strategy_definition(
            metrics.get("config", {}),
            metrics.get("strategy_snapshot", {}),
        ),
        "metrics": {
            "primary_metric": metrics["primary_metric"],
            "primary_metric_name": metrics["primary_metric_name"],
            "annualized_return": metrics["annualized_return"],
            "benchmark_annualized_return": metrics["benchmark_annualized_return"],
            "alpha_annualized": alpha,
            "alpha_target_annual": alpha_target,
            "meets_alpha_target": alpha >= alpha_target,
            "sharpe": metrics["sharpe"],
            "max_drawdown": metrics["max_drawdown"],
            "hit_rate": metrics["hit_rate"],
            "n_periods": metrics["n_periods"],
        },
        "strategy_snapshot": metrics.get("strategy_snapshot", {}),
        "config": metrics.get("config", {}),
        "equity_curve": metrics.get("equity_curve", []),
        "period_bars": period_bars,
        "recent_periods": periods[-12:],
        "latest_example": latest_with_picks,
        "champion": champion,
        "experiments": experiments,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default=None,
        help="Output JSON path (default: portfolio-reveal-site/data/autoresearch.json)",
    )
    parser.add_argument("--refresh-data", action="store_true", help="Re-download Yahoo cache")
    args = parser.parse_args()

    payload = build_payload(refresh_data=args.refresh_data)
    out_path = (
        Path(args.out)
        if args.out
        else _repo_root() / "portfolio-reveal-site" / "data" / "autoresearch.json"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(
        f"Wrote {out_path} "
        f"(alpha={payload['metrics']['alpha_annualized']:.2%}, "
        f"primary={payload['metrics']['primary_metric']:.4f}, "
        f"periods={payload['metrics']['n_periods']})"
    )


if __name__ == "__main__":
    main()
