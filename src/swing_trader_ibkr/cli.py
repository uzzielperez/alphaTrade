"""CLI: paper connection smoke test and account snapshot."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from swing_trader_ibkr.alpaca_paper import account_snapshot, execute_paper_trial_picks
from swing_trader_ibkr.autoresearch_cli import register_autoresearch_parser
from swing_trader_ibkr.broker import (
    account_summary_rows,
    connect_ib,
    disconnect_safe,
    net_liquidation,
    portfolio_snapshot,
    run_until_idle,
)
from swing_trader_ibkr.memo import MemoConfig, _parse_watchlist, write_memo_file
from swing_trader_ibkr.news_watchlist import apply_watchlist, scan_theme_news
from swing_trader_ibkr.paper_trial import (
    ibkr_position_compare,
    init_trial,
    run_trial_cycle,
    score_current_picks,
    trial_report,
)
from swing_trader_ibkr.research import write_research_memo_file
from swing_trader_ibkr.settings import get_ibkr_settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def cmd_status() -> int:
    settings = get_ibkr_settings()
    logger.info(
        "Using IBKR_HOST=%s IBKR_PORT=%s (paper TWS=7497, paper Gateway=4002)",
        settings.host,
        settings.port,
    )
    try:
        ib = connect_ib(settings)
    except (ConnectionRefusedError, OSError) as e:
        logger.error(
            "Cannot connect to %s:%s — start TWS or IB Gateway, enable API (Paper: TWS 7497, Gateway 4002).",
            settings.host,
            settings.port,
        )
        logger.debug("%s", e)
        return 1

    try:
        run_until_idle(ib)
        accounts = ib.managedAccounts()
        logger.info("Managed accounts: %s", accounts)
        primary = accounts.split(",")[0] if accounts else None
        nlv = net_liquidation(ib, primary)
        if nlv is not None:
            logger.info("NetLiquidation (~USD): %s", nlv)

        summary = account_summary_rows(ib)
        positions = portfolio_snapshot(ib)

        payload = {
            "accounts": accounts,
            "net_liquidation_usd": nlv,
            "account_values_sample": summary[:30],
            "account_values_total": len(summary),
            "positions": positions,
        }
        print(json.dumps(payload, indent=2, default=str))
        return 0
    except Exception as e:
        logger.exception("Request failed: %s", e)
        return 1
    finally:
        disconnect_safe(ib)


def cmd_memo(args: argparse.Namespace) -> int:
    cfg = MemoConfig(
        cadence_days=args.cadence_days,
        monthly_budget_usd=args.monthly_budget,
        max_new_positions_per_cycle=args.max_new_positions,
        min_hold_days=args.min_hold_days,
        score_threshold=args.score_threshold,
    )
    watchlist = _parse_watchlist(args.watchlist)
    path = write_memo_file(Path(args.output_dir), cfg, watchlist)
    logger.info("Wrote decision memo: %s", path)
    return 0


def cmd_research(args: argparse.Namespace) -> int:
    cfg = MemoConfig(
        cadence_days=args.cadence_days,
        monthly_budget_usd=args.monthly_budget,
        max_new_positions_per_cycle=args.max_new_positions,
        min_hold_days=args.min_hold_days,
        score_threshold=args.score_threshold,
    )
    watchlist = _parse_watchlist(args.watchlist)
    path = write_research_memo_file(Path(args.output_dir), cfg, watchlist)
    logger.info("Wrote agentic research memo: %s", path)
    return 0


def cmd_paper_trial_init(args: argparse.Namespace) -> int:
    state = init_trial(days=args.days, budget_eur=args.budget)
    print(json.dumps({"ok": True, **state.to_dict()}, indent=2))
    return 0


def cmd_paper_trial_signal(_args: argparse.Namespace) -> int:
    print(json.dumps(score_current_picks(), indent=2))
    return 0


def cmd_paper_trial_run(_args: argparse.Namespace) -> int:
    try:
        out = run_trial_cycle()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0


def cmd_paper_trial_report(_args: argparse.Namespace) -> int:
    try:
        out = trial_report()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0


def cmd_paper_trial_ibkr(_args: argparse.Namespace) -> int:
    try:
        out = ibkr_position_compare()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2, default=str))
    return 0


def cmd_news_scan(args: argparse.Namespace) -> int:
    out = scan_theme_news(alpaca_only=args.alpaca_only)
    print(json.dumps(out, indent=2))
    return 0


def cmd_news_apply(args: argparse.Namespace) -> int:
    scan = scan_theme_news(alpaca_only=args.alpaca_only)
    path = apply_watchlist(scan, alpaca_only=args.alpaca_only)
    print(json.dumps({"ok": True, "written": str(path), "watchlist": scan["watchlist"]}, indent=2))
    return 0


def cmd_alpaca_status(_args: argparse.Namespace) -> int:
    try:
        out = account_snapshot()
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0


def cmd_alpaca_execute(args: argparse.Namespace) -> int:
    try:
        signal = score_current_picks()
        picks = signal.get("picks") or []
        out = execute_paper_trial_picks(
            picks,
            args.budget,
            dry_run=not args.execute,
        )
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 1


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Swing trading utilities")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Connect and print account summary JSON")
    memo = sub.add_parser("memo", help="Generate dated decision memo template")
    memo.add_argument(
        "--output-dir",
        default="reports",
        help="Directory for generated memo markdown files",
    )
    memo.add_argument(
        "--watchlist",
        default="SPY,QQQ,IWM,AAPL,MSFT",
        help="Comma-separated tickers",
    )
    memo.add_argument(
        "--cadence-days",
        type=int,
        default=3,
        help="Review cadence in days",
    )
    memo.add_argument(
        "--monthly-budget",
        type=float,
        default=200.0,
        help="Monthly contribution budget in USD",
    )
    memo.add_argument(
        "--max-new-positions",
        type=int,
        default=2,
        help="Max new positions per decision cycle",
    )
    memo.add_argument(
        "--min-hold-days",
        type=int,
        default=15,
        help="Minimum hold period preference",
    )
    memo.add_argument(
        "--score-threshold",
        type=int,
        default=80,
        help="Min conviction score for enter/add",
    )
    research = sub.add_parser(
        "research",
        help="Fetch real prices and generate auto-filled agentic memo",
    )
    research.add_argument(
        "--output-dir",
        default="reports",
        help="Directory for generated memo markdown files",
    )
    research.add_argument(
        "--watchlist",
        default="SPY,QQQ,IWM,AAPL,MSFT",
        help="Comma-separated tickers",
    )
    research.add_argument(
        "--cadence-days",
        type=int,
        default=3,
        help="Review cadence in days",
    )
    research.add_argument(
        "--monthly-budget",
        type=float,
        default=200.0,
        help="Monthly contribution budget in USD",
    )
    research.add_argument(
        "--max-new-positions",
        type=int,
        default=2,
        help="Max new positions per decision cycle",
    )
    research.add_argument(
        "--min-hold-days",
        type=int,
        default=15,
        help="Minimum hold period preference",
    )
    research.add_argument(
        "--score-threshold",
        type=int,
        default=80,
        help="Min conviction score for enter/add",
    )
    register_autoresearch_parser(sub)

    pt = sub.add_parser("paper-trial", help="20-day forward paper test of autoresearch sleeve")
    pt_sub = pt.add_subparsers(dest="pt_command", required=True)
    pt_init = pt_sub.add_parser("init", help="Start a new paper trial (default €20 ≈ 10% of €200)")
    pt_init.add_argument("--days", type=int, default=20)
    pt_init.add_argument("--budget", type=float, default=20.0, help="Opportunistic sleeve budget in EUR")
    pt_init.set_defaults(func=cmd_paper_trial_init)
    pt_sub.add_parser("signal", help="Score watchlist today (no state change)").set_defaults(
        func=cmd_paper_trial_signal
    )
    pt_sub.add_parser("run", help="Advance trial: stops, exits, rebalance if due").set_defaults(
        func=cmd_paper_trial_run
    )
    pt_sub.add_parser("report", help="Trial P&L vs benchmark so far").set_defaults(func=cmd_paper_trial_report)
    pt_sub.add_parser(
        "ibkr",
        help="Compare trial positions to IBKR paper account (TWS/Gateway must be running)",
    ).set_defaults(func=cmd_paper_trial_ibkr)

    news = sub.add_parser("news", help="Theme news scanner → opportunistic watchlist")
    news_sub = news.add_subparsers(dest="news_command", required=True)
    ns = news_sub.add_parser("scan", help="Scan Yahoo news on theme seeds (AI, quantum, healthcare, energy)")
    ns.add_argument("--alpaca-only", action="store_true", help="US symbols only (for Alpaca paper)")
    ns.set_defaults(func=cmd_news_scan)
    na = news_sub.add_parser("apply", help="Write autoresearch/watchlist.json from scan")
    na.add_argument("--alpaca-only", action="store_true")
    na.set_defaults(func=cmd_news_apply)

    alpaca = sub.add_parser("alpaca", help="Alpaca paper trading (opportunistic sleeve)")
    alpaca_sub = alpaca.add_subparsers(dest="alpaca_command", required=True)
    alpaca_sub.add_parser("status", help="Paper account + positions").set_defaults(func=cmd_alpaca_status)
    ax = alpaca_sub.add_parser("execute", help="Market-buy autoresearch picks (US symbols)")
    ax.add_argument("--budget", type=float, default=20.0, help="Total USD to deploy across picks")
    ax.add_argument("--execute", action="store_true", help="Submit orders (default: dry-run)")
    ax.set_defaults(func=cmd_alpaca_execute)

    args = p.parse_args(argv)
    if args.command == "status":
        sys.exit(cmd_status())
    if args.command == "memo":
        sys.exit(cmd_memo(args))
    if args.command == "research":
        sys.exit(cmd_research(args))
    if args.command == "autoresearch":
        sys.exit(args.func(args))
    if args.command == "paper-trial":
        sys.exit(args.func(args))
    if args.command == "news":
        sys.exit(args.func(args))
    if args.command == "alpaca":
        sys.exit(args.func(args))
    sys.exit(1)


if __name__ == "__main__":
    main()
