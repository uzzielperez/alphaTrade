"""One autoresearch cycle: evaluate strategy.py, log result, keep or discard vs champion."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

AR_DIR = Path(__file__).resolve().parent
REPO_ROOT = AR_DIR.parent
if str(AR_DIR) not in sys.path:
    sys.path.insert(0, str(AR_DIR))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

import evaluate  # noqa: E402
import prepare  # noqa: E402
import strategy  # noqa: E402


CHAMPION_PATH = prepare.EXPERIMENTS_DIR / "champion.json"
LOG_PATH = prepare.EXPERIMENTS_DIR / "log.jsonl"


def _strategy_fingerprint() -> str:
    raw = Path(strategy.__file__).read_bytes()
    return hashlib.sha256(raw).hexdigest()[:16]


def _load_champion() -> dict | None:
    if not CHAMPION_PATH.is_file():
        return None
    return json.loads(CHAMPION_PATH.read_text(encoding="utf-8"))


def _save_champion(payload: dict) -> None:
    prepare.EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    CHAMPION_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _append_log(row: dict) -> None:
    prepare.EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def _champion_primary_metric(champion: dict | None) -> float | None:
    if champion is None:
        return None
    if "primary_metric" in champion:
        return float(champion["primary_metric"])
    metrics = champion.get("metrics")
    if isinstance(metrics, dict) and "primary_metric" in metrics:
        return float(metrics["primary_metric"])
    return None


def run_cycle(*, refresh_data: bool = False, watchlist: list[str] | None = None) -> dict:
    cfg = prepare.default_config(watchlist)
    result = evaluate.run_evaluation(cfg, refresh_data=refresh_data)
    payload = evaluate.result_to_dict(result, tail_periods=12)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    fingerprint = _strategy_fingerprint()

    champion = _load_champion()
    champion_metric = _champion_primary_metric(champion)
    improved = champion_metric is None or payload["primary_metric"] > champion_metric
    verdict = "KEEP" if improved else "DISCARD"

    row = {
        "timestamp_utc": ts,
        "verdict": verdict,
        "strategy_fingerprint": fingerprint,
        "metrics": {
            "primary_metric": payload["primary_metric"],
            "primary_metric_name": payload["primary_metric_name"],
            "annualized_return": payload["annualized_return"],
            "benchmark_annualized_return": payload["benchmark_annualized_return"],
            "alpha_annualized": payload["alpha_annualized"],
            "sharpe": payload["sharpe"],
            "max_drawdown": payload["max_drawdown"],
            "hit_rate": payload["hit_rate"],
            "n_periods": payload["n_periods"],
        },
        "strategy_snapshot": payload["strategy_snapshot"],
        "config": payload["config"],
    }

    exp_path = prepare.EXPERIMENTS_DIR / f"experiment_{ts.replace(':', '').replace('-', '')}.json"
    exp_path.write_text(json.dumps({**row, "periods_tail": payload["periods"]}, indent=2), encoding="utf-8")
    _append_log(row)

    if improved:
        _save_champion({**row, "experiment_file": str(exp_path.name)})

    row["experiment_file"] = str(exp_path.name)
    row["previous_champion_metric"] = champion_metric

    try:
        from swing_trader_ibkr.gen_autoresearch_site import build_payload as build_site_payload

        site_path = REPO_ROOT / "portfolio-reveal-site" / "data" / "autoresearch.json"
        site_path.parent.mkdir(parents=True, exist_ok=True)
        site_path.write_text(json.dumps(build_site_payload(refresh_data=refresh_data), indent=2), encoding="utf-8")
        row["site_data"] = str(site_path)
    except Exception:
        pass

    return row


def main(argv: list[str] | None = None) -> int:
    import argparse

    p = argparse.ArgumentParser(description="Run one autoresearch experiment cycle")
    p.add_argument("--refresh-data", action="store_true", help="Re-download Yahoo history cache")
    p.add_argument(
        "--watchlist",
        default="",
        help="Comma-separated tickers (default: prepare.DEFAULT_WATCHLIST)",
    )
    args = p.parse_args(argv)
    wl = [t.strip().upper() for t in args.watchlist.split(",") if t.strip()] or None

    try:
        row = run_cycle(refresh_data=args.refresh_data, watchlist=wl)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    print(json.dumps({"ok": True, **row}, indent=2, default=str))
    print(f"\n{row['verdict']}: primary_metric={row['metrics']['primary_metric']:.4f} "
          f"({row['metrics']['primary_metric_name']})")
    if row.get("previous_champion_metric") is not None:
        print(f"Previous champion: {row['previous_champion_metric']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
