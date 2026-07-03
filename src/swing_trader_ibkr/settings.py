"""Load connection settings from environment (see .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass

from swing_trader_ibkr.dotenv_loader import load_project_env

load_project_env()


@dataclass(frozen=True)
class IBKRSettings:
    host: str
    port: int
    client_id: int
    readonly: bool


def get_ibkr_settings() -> IBKRSettings:
    """Paper TWS default: port 7497. Paper Gateway: 4002."""
    host = os.getenv("IBKR_HOST", "127.0.0.1")
    port = int(os.getenv("IBKR_PORT", "7497"))
    client_id = int(os.getenv("IBKR_CLIENT_ID", "1"))
    readonly = os.getenv("IBKR_READONLY", "1").lower() in ("1", "true", "yes")
    return IBKRSettings(host=host, port=port, client_id=client_id, readonly=readonly)
