"""Connect to IBKR TWS / Gateway and fetch account state (paper or live)."""

from __future__ import annotations

import logging
from typing import Any

from ib_insync import IB, PortfolioItem, util

from swing_trader_ibkr.settings import IBKRSettings, get_ibkr_settings

logger = logging.getLogger(__name__)


def connect_ib(settings: IBKRSettings | None = None, timeout: float = 10.0) -> IB:
    """Connect to running TWS or IB Gateway. Caller should ``disconnect()`` when done."""
    s = settings or get_ibkr_settings()
    ib = IB()
    ib.connect(
        s.host,
        s.port,
        clientId=s.client_id,
        timeout=timeout,
        readonly=s.readonly,
    )
    logger.info(
        "Connected to IBKR at %s:%s (clientId=%s)",
        s.host,
        s.port,
        s.client_id,
    )
    return ib


def account_summary_rows(ib: IB) -> list[dict[str, Any]]:
    """Flatten account tags into simple dicts for display or logging."""
    rows: list[dict[str, Any]] = []
    for av in ib.accountValues():
        rows.append(
            {
                "account": av.account,
                "tag": av.tag,
                "value": av.value,
                "currency": av.currency,
                "modelCode": av.modelCode,
            }
        )
    return rows


def portfolio_snapshot(ib: IB) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in ib.portfolio():
        item: PortfolioItem = p
        c = item.contract
        out.append(
            {
                "symbol": getattr(c, "symbol", ""),
                "secType": getattr(c, "secType", ""),
                "currency": getattr(c, "currency", ""),
                "position": item.position,
                "marketPrice": item.marketPrice,
                "marketValue": item.marketValue,
                "avgCost": item.averageCost,
            }
        )
    return out


def net_liquidation(ib: IB, account: str | None = None) -> float | None:
    """Best-effort NetLiquidation from account summary."""
    for av in ib.accountValues(account):
        if av.tag == "NetLiquidation" and av.currency in ("USD", "BASE"):
            try:
                return float(av.value)
            except (TypeError, ValueError):
                continue
    return None


def run_until_idle(ib: IB) -> None:
    """Drain pending messages (useful right after connect)."""
    util.run(ib.sleep(0))


def disconnect_safe(ib: IB) -> None:
    if ib.isConnected():
        ib.disconnect()
