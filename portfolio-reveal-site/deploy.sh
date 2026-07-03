#!/usr/bin/env bash
set -euo pipefail

SITE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOMAIN="${1:-portfolio-growth-lab-$(date +%Y%m%d-%H%M%S).surge.sh}"

echo "Deploying ${SITE_DIR} to https://${DOMAIN}"
cd "${SITE_DIR}"

if ! npx surge whoami >/dev/null 2>&1; then
  echo "Surge login is missing/expired. Run: npx surge login"
  exit 1
fi

set +e
npx surge . "${DOMAIN}" --debug
STATUS=$?
set -e

if [ "${STATUS}" -ne 0 ]; then
  echo
  echo "Deployment failed for ${DOMAIN}."
  echo "Try one of these:"
  echo "  1) Use a different domain: ./deploy.sh my-alt-domain.surge.sh"
  echo "  2) Re-authenticate: npx surge logout && npx surge login"
  echo "  3) Verify account/domain limits with: npx surge whoami"
  exit "${STATUS}"
fi
