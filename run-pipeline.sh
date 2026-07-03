#!/usr/bin/env bash
# Full research → site pipeline. Safe to run from repo root (any path to this script works).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOMAIN="${DOMAIN:-portfolio-growth-lab.surge.sh}"
REFRESH_DATA="${REFRESH_DATA:-0}"
SKIP_NEWS="${SKIP_NEWS:-0}"
SKIP_DEPLOY="${SKIP_DEPLOY:-0}"
ALPACA_NEWS="${ALPACA_NEWS:-0}"

cd "${ROOT}"
if [[ -f "${ROOT}/.venv/bin/activate" ]]; then
  # shellcheck disable=SC1091
  source "${ROOT}/.venv/bin/activate"
fi

echo "==> [1/6] News watchlist"
if [[ "${SKIP_NEWS}" == "1" ]]; then
  echo "    skipped (SKIP_NEWS=1)"
else
  NEWS_ARGS=()
  if [[ "${ALPACA_NEWS}" == "1" ]]; then
    NEWS_ARGS+=(--alpaca-only)
  fi
  swing-ibkr news apply "${NEWS_ARGS[@]}"
fi

echo "==> [2/6] Autoresearch data cache"
PREP_ARGS=()
if [[ "${REFRESH_DATA}" == "1" ]]; then
  PREP_ARGS+=(--refresh-data)
fi
swing-ibkr autoresearch prepare "${PREP_ARGS[@]}"

echo "==> [3/6] Autoresearch experiment + site JSON"
swing-ibkr autoresearch run

echo "==> [4/6] Quick Wins scorecard JSON"
swing-ibkr-gen-quick-wins

echo "==> [5/6] Paper trial + site JSON"
if [[ -f "${ROOT}/reports/paper-trial-state.json" ]]; then
  swing-ibkr paper-trial run || echo "    paper-trial run skipped (non-fatal)"
fi
swing-ibkr-gen-paper-trial

echo "==> [6/6] Deploy Surge site"
if [[ "${SKIP_DEPLOY}" == "1" ]]; then
  echo "    skipped (SKIP_DEPLOY=1)"
else
  "${ROOT}/portfolio-reveal-site/deploy.sh" "${DOMAIN}"
fi

echo ""
echo "Done. Site: https://${DOMAIN}"
echo "Today's picks: swing-ibkr paper-trial signal"
echo "Alpaca dry-run: swing-ibkr alpaca execute --budget 20"
