"""Generate portfolio-reveal-site/data/paper-trial.json for the Paper Trial slide."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _state_path() -> Path:
    return _repo_root() / "reports" / "paper-trial-state.json"


def _out_path() -> Path:
    return _repo_root() / "portfolio-reveal-site" / "data" / "paper-trial.json"


def _demo_payload() -> dict:
    return {
        "generated_on": str(date.today()),
        "demo": True,
        "demo_note": "No active trial — run: swing-ibkr paper-trial init --days 20 --budget 20",
        "trial": None,
        "performance": None,
        "open_positions": [],
        "closed_trades": [],
        "journal": [],
        "cycles": [],
        "executions": [],
    }


def _round_floats(obj: object) -> object:
    if isinstance(obj, float):
        return round(obj, 4)
    if isinstance(obj, dict):
        return {k: _round_floats(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_round_floats(v) for v in obj]
    return obj


def _build_executions(state_dict: dict) -> list[dict]:
    """Chronological execution feed for the site (journal first, else synthesize)."""
    journal = state_dict.get("journal") or []
    if journal:
        out: list[dict] = []
        for entry in journal:
            event = entry.get("event", "")
            action = {
                "open": "BUY",
                "close": entry.get("reason", "EXIT").upper(),
                "rebalance": "REBALANCE",
                "pick_note": "NOTE",
            }.get(event, event.upper())
            row: dict = {
                "date": entry.get("date"),
                "action": action,
                "ticker": entry.get("ticker"),
                "summary": entry.get("summary", ""),
            }
            note = entry.get("pick_note") or {}
            if note:
                row["conviction"] = note.get("conviction")
                row["rank"] = note.get("rank")
                row["agents"] = note.get("agents")
                row["news"] = note.get("news")
                row["why"] = note.get("why")
                row["plain_language"] = note.get("plain_language")
                row["company_context"] = note.get("company_context")
            for k in ("notional_eur", "entry_price", "stop_price", "hold_until", "reason"):
                if entry.get(k) is not None:
                    row[k] = entry[k]
            out.append(row)
        return out

    executions: list[dict] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(row: dict) -> None:
        key = (row.get("date") or "", row.get("ticker") or "", row.get("action") or "")
        if key in seen:
            return
        seen.add(key)
        executions.append(row)

    for pos in state_dict.get("positions") or []:
        note = pos.get("pick_note") or {}
        _add(
            {
                "date": pos.get("entry_date"),
                "action": "BUY",
                "ticker": pos.get("ticker"),
                "summary": pos.get("rationale") or note.get("summary", f"Opened {pos.get('ticker')}"),
                "conviction": note.get("conviction"),
                "rank": note.get("rank"),
                "agents": note.get("agents"),
                "news": note.get("news"),
                "why": note.get("why"),
                "plain_language": note.get("plain_language"),
                "company_context": note.get("company_context"),
                "notional_eur": pos.get("notional_eur"),
                "entry_price": pos.get("entry_price"),
                "stop_price": pos.get("stop_price"),
                "hold_until": pos.get("hold_until"),
            }
        )

    for cycle in state_dict.get("cycles") or []:
        scores_by = {s["ticker"]: s for s in cycle.get("scores") or []}
        notes_by = {n["ticker"]: n for n in cycle.get("pick_notes") or []}
        for ticker in cycle.get("opened") or []:
            note = notes_by.get(ticker) or {}
            score = scores_by.get(ticker) or {}
            _add(
                {
                    "date": cycle.get("date"),
                    "action": "BUY",
                    "ticker": ticker,
                    "summary": note.get("summary")
                    or score.get("rationale")
                    or f"{ticker}: conviction {score.get('conviction', '—')}",
                    "conviction": note.get("conviction") or score.get("conviction"),
                    "rank": note.get("rank") or score.get("rank"),
                    "agents": note.get("agents") or score.get("agents"),
                    "news": note.get("news") or score.get("news"),
                    "why": note.get("why") or score.get("why"),
                    "plain_language": note.get("plain_language") or score.get("plain_language"),
                    "company_context": note.get("company_context") or score.get("company_context"),
                }
            )

    for trade in state_dict.get("closed_trades") or []:
        _add(
            {
                "date": trade.get("exit_date"),
                "action": str(trade.get("reason", "exit")).upper(),
                "ticker": trade.get("ticker"),
                "summary": (
                    f"Closed {trade.get('ticker')}: {trade.get('return_pct', 0):+.2f}% "
                    f"({trade.get('pnl_eur', 0):+.2f} EUR)"
                ),
                "rationale": trade.get("rationale"),
                "pick_note": trade.get("pick_note"),
                "return_pct": trade.get("return_pct"),
                "pnl_eur": trade.get("pnl_eur"),
            }
        )

    executions.sort(key=lambda x: x.get("date") or "")
    return executions


def _enrich_open_positions(state_dict: dict) -> list[dict]:
    from swing_trader_ibkr.paper_trial import _latest_close

    rows: list[dict] = []
    for pos in state_dict.get("positions") or []:
        row = dict(pos)
        px = _latest_close(pos["ticker"])
        if px and pos.get("entry_price"):
            ret = px / pos["entry_price"] - 1.0
            row["last_price"] = round(px, 4)
            row["return_pct"] = round(ret * 100, 2)
            row["mtm_eur"] = round(pos.get("notional_eur", 0) * ret, 2)
        rows.append(_round_floats(row))
    return rows


def _overlay_plain_from_signal(payload: dict[str, Any], signal: dict[str, Any]) -> None:
    """Use latest scores so Surge always shows fresh plain-language copy."""
    by_ticker: dict[str, dict[str, Any]] = {}
    for n in signal.get("pick_notes") or []:
        by_ticker[n["ticker"]] = n
    for s in signal.get("scores") or []:
        by_ticker.setdefault(s["ticker"], s)

    for pos in payload.get("open_positions") or []:
        src = by_ticker.get(pos.get("ticker", ""))
        if not src:
            continue
        pos["plain_language"] = src.get("plain_language")
        pos["company_context"] = src.get("company_context")
        if isinstance(pos.get("pick_note"), dict):
            pos["pick_note"]["plain_language"] = src.get("plain_language")
            pos["pick_note"]["company_context"] = src.get("company_context")

    for ex in payload.get("executions") or []:
        src = by_ticker.get(ex.get("ticker") or "")
        if not src:
            continue
        if not ex.get("plain_language"):
            ex["plain_language"] = src.get("plain_language")
        if not ex.get("company_context"):
            ex["company_context"] = src.get("company_context")


def build_payload(state_path: Path | None = None) -> dict:
    path = state_path or _state_path()
    if not path.is_file():
        return _demo_payload()

    from swing_trader_ibkr.paper_trial import load_state, score_current_picks, trial_report

    state = load_state(path)
    if state is None:
        return _demo_payload()

    state_dict = state.to_dict()
    try:
        report = trial_report(state, path)
    except Exception:
        report = {}

    signal = score_current_picks()

    payload = _round_floats(
        {
            "generated_on": str(date.today()),
            "demo": False,
            "trial": {
                "trial_id": state.trial_id,
                "started_on": state.started_on,
                "ends_on": state.ends_on,
                "budget_eur": state.budget_eur,
                "benchmark": state.benchmark,
                "hold_days": state.hold_days,
                "rebalance_days": state.rebalance_days,
                "last_rebalance_on": state.last_rebalance_on,
                "cash_eur": round(state.cash_eur, 2),
            },
            "performance": {
                "sleeve_value_eur": report.get("sleeve_value_eur"),
                "sleeve_return_pct": report.get("sleeve_return_pct"),
                "benchmark_return_pct": report.get("benchmark_return_pct"),
                "alpha_pct": report.get("alpha_pct"),
                "alpha_target_pct": report.get("alpha_target_pct"),
                "meets_alpha_target": report.get("meets_alpha_target"),
            },
            "latest_signal": {
                "as_of": signal.get("as_of"),
                "picks": signal.get("picks"),
                "pick_notes": signal.get("pick_notes"),
            },
            "open_positions": _enrich_open_positions(state_dict),
            "closed_trades": state_dict.get("closed_trades") or [],
            "journal": state_dict.get("journal") or [],
            "cycles": state_dict.get("cycles") or [],
            "executions": _build_executions(state_dict),
        }
    )
    _overlay_plain_from_signal(payload, signal)
    return payload


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Write portfolio-reveal-site/data/paper-trial.json")
    p.add_argument("--state", type=Path, default=None, help="Path to paper-trial-state.json")
    p.add_argument("--out", type=Path, default=None, help="Output JSON path")
    args = p.parse_args(argv)

    payload = build_payload(args.state)
    out = args.out or _out_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "path": str(out), "demo": payload.get("demo")}, indent=2))


if __name__ == "__main__":
    main()
