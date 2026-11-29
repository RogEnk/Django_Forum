#!/bin/sh
# Report donation webhook reviews and recent forum-side failures.
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

echo "==> Forum financial review"
$COMPOSE exec -T web python manage.py donation_webhook_status

echo
echo "==> Forum webhook failures in the last 24 hours (current container only)"
if ! logs="$($COMPOSE logs --timestamps --since 24h web 2>&1)"; then
  echo "Could not read the web container logs." >&2
  exit 1
fi
if ! printf '%s\n' "$logs" | grep 'Sandbox PayPal webhook failed: phase='; then
  echo "No matching failure logs."
fi

echo
echo "PayPal delivery status is not included in this report."
echo "Check https://developer.paypal.com/dashboard/webhooks/sandbox"
