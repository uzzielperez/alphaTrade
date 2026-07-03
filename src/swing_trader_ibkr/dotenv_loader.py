"""Load .env from the repo root regardless of current working directory."""

from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[2]


def load_project_env() -> Path:
    env_path = _REPO_ROOT / ".env"
    load_dotenv(env_path)
    return env_path
