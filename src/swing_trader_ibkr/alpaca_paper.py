"""Minimal Alpaca paper trading client for the opportunistic sleeve."""

from __future__ import annotations

import json
import os
import re
from typing import Any
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from swing_trader_ibkr.dotenv_loader import load_project_env

load_project_env()

_PAPER_BASE = "https://paper-api.alpaca.markets"


def _credentials() -> tuple[str, str, str]:
    kid = os.getenv("APCA_API_KEY_ID", "").strip()
    secret = os.getenv("APCA_API_SECRET_KEY", "").strip()
    base = os.getenv("APCA_API_BASE_URL", _PAPER_BASE).rstrip("/")
    if not kid or not secret:
        raise ValueError(
            "Missing Alpaca keys. Set APCA_API_KEY_ID and APCA_API_SECRET_KEY in .env "
            "(paper keys from https://app.alpaca.markets → Paper → API)."
        )
    return kid, secret, base


def _request(method: str, path: str, body: dict | None = None) -> Any:
    kid, secret, base = _credentials()
    url = urljoin(base + "/", path.lstrip("/"))
    data = json.dumps(body).encode() if body is not None else None
    req = Request(
        url,
        data=data,
        method=method,
        headers={
            "APCA-API-KEY-ID": kid,
            "APCA-API-SECRET-KEY": secret,
            "Content-Type": "application/json",
        },
    )
    with urlopen(req, timeout=30) as resp:
        raw = resp.read().decode()
        return json.loads(raw) if raw else {}


def account_snapshot() -> dict[str, Any]:
    acct = _request("GET", "/v2/account")
    positions = _request("GET", "/v2/positions")
    return {
        "ok": True,
        "account": {
            "status": acct.get("status"),
            "equity": acct.get("equity"),
            "cash": acct.get("cash"),
            "buying_power": acct.get("buying_power"),
            "paper": acct.get("account_number", "").startswith("PA") or "paper" in os.getenv("APCA_API_BASE_URL", ""),
        },
        "positions": positions if isinstance(positions, list) else [],
    }


def submit_notional_orders(
    orders: list[dict[str, str]],
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Each order: {symbol, side, notional} — US symbols only."""
    results: list[dict[str, Any]] = []
    for o in orders:
        sym = o["symbol"].upper()
        if not re.fullmatch(r"[A-Z]{1,5}", sym):
            results.append({"symbol": sym, "ok": False, "error": "invalid US symbol"})
            continue
        body = {
            "symbol": sym,
            "side": o.get("side", "buy"),
            "type": "market",
            "time_in_force": "day",
            "notional": str(o["notional"]),
        }
        if dry_run:
            results.append({"symbol": sym, "ok": True, "dry_run": True, "body": body})
            continue
        try:
            resp = _request("POST", "/v2/orders", body)
            results.append({"symbol": sym, "ok": True, "order": resp})
        except Exception as exc:
            results.append({"symbol": sym, "ok": False, "error": str(exc)})
    return {"ok": all(r.get("ok") for r in results), "dry_run": dry_run, "results": results}


def execute_paper_trial_picks(
    picks: list[str],
    budget_usd: float,
    *,
    dry_run: bool = True,
) -> dict[str, Any]:
    from swing_trader_ibkr.news_watchlist import _alpaca_symbol

    symbols = []
    for t in picks:
        s = _alpaca_symbol(t)
        if s:
            symbols.append(s)
    if not symbols:
        return {"ok": False, "error": "No Alpaca-eligible US symbols in picks", "picks": picks}

    per = round(budget_usd / len(symbols), 2)
    orders = [{"symbol": s, "side": "buy", "notional": str(per)} for s in symbols]
    out = submit_notional_orders(orders, dry_run=dry_run)
    out["picks"] = picks
    out["alpaca_symbols"] = symbols
    out["notional_each"] = per
    return out
