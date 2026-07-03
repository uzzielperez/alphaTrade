"""CLI bridge for autoresearch/ scripts."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def _ar_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "autoresearch"


def _run_script(script: str, extra: list[str] | None = None) -> int:
    ar = _ar_dir()
    cmd = [sys.executable, str(ar / script)] + (extra or [])
    return subprocess.call(cmd, cwd=str(ar.parent))


def cmd_prepare(args: argparse.Namespace) -> int:
    extra = ["--refresh"] if args.refresh_data else []
    # prepare.py uses __main__ refresh via env; simpler to call python -c
    ar = _ar_dir()
    sys.path.insert(0, str(ar))
    sys.path.insert(0, str(ar.parent / "src"))
    import prepare  # noqa: WPS433

    cfg = prepare.default_config(
        [t.strip().upper() for t in args.watchlist.split(",") if t.strip()] or None
    )
    hist = prepare.load_history(cfg, refresh=args.refresh_data)
    payload = {
        "ok": True,
        "config": prepare.config_dict(cfg),
        "bars": {t: len(hist[t]) for t in hist},
        "cache": str(prepare._cache_path(cfg)),
    }
    print(json.dumps(payload, indent=2))
    return 0


def cmd_evaluate(args: argparse.Namespace) -> int:
    ar = _ar_dir()
    sys.path.insert(0, str(ar))
    sys.path.insert(0, str(ar.parent / "src"))
    import evaluate  # noqa: WPS433
    import prepare  # noqa: WPS433

    wl = [t.strip().upper() for t in args.watchlist.split(",") if t.strip()] or None
    cfg = prepare.default_config(wl)
    try:
        result = evaluate.run_evaluation(cfg, refresh_data=args.refresh_data)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(evaluate.result_to_dict(result, tail_periods=12), indent=2, default=str))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    extra: list[str] = []
    if args.refresh_data:
        extra.append("--refresh-data")
    if args.watchlist:
        extra.extend(["--watchlist", args.watchlist])
    return _run_script("run_experiment.py", extra)


def register_autoresearch_parser(sub: argparse._SubParsersAction) -> None:
    ar = sub.add_parser("autoresearch", help="Walk-forward strategy autoresearch harness")
    ar_sub = ar.add_subparsers(dest="ar_command", required=True)

    prep = ar_sub.add_parser("prepare", help="Download/cache price history for backtests")
    prep.add_argument("--refresh-data", action="store_true")
    prep.add_argument("--watchlist", default="", help="Comma-separated tickers")
    prep.set_defaults(func=cmd_prepare)

    ev = ar_sub.add_parser("evaluate", help="Run backtest on current strategy.py")
    ev.add_argument("--refresh-data", action="store_true")
    ev.add_argument("--watchlist", default="")
    ev.set_defaults(func=cmd_evaluate)

    run = ar_sub.add_parser("run", help="Evaluate + KEEP/DISCARD vs champion")
    run.add_argument("--refresh-data", action="store_true")
    run.add_argument("--watchlist", default="")
    run.set_defaults(func=cmd_run)
