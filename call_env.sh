#!/usr/bin/env bash
set -euo pipefail

# Activate this project's virtual environment from any location.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PATH="$SCRIPT_DIR/.venv/bin/activate"

if [[ ! -f "$VENV_PATH" ]]; then
  echo "Virtual environment not found at: $VENV_PATH"
  echo "Create it first with:"
  echo "  cd \"$SCRIPT_DIR\" && python3 -m venv .venv && source .venv/bin/activate && pip install -e ."
  exit 1
fi

# shellcheck disable=SC1091
source "$VENV_PATH"
echo "Activated venv: $VIRTUAL_ENV"
