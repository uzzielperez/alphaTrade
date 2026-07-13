#!/usr/bin/env bash
# Regenerate autoresearch JSON and deploy Surge — run from anywhere in the repo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOMAIN="${1:-portfolio-growth-lab.surge.sh}"

cd "${ROOT}"
source .venv/bin/activate 2>/dev/null || true
swing-ibkr-gen-autoresearch
swing-ibkr-gen-paper-trial
swing-ibkr-gen-momentum-universe
"${ROOT}/portfolio-reveal-site/deploy.sh" "${DOMAIN}"
