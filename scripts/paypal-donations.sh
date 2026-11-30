#!/bin/sh
# Import donations from the PayPal account's transaction history: payments of
# subscriptions set up outside this forum (for example through the old forum),
# plus refunds and reversals of imported payments. Payments the donations page
# recorded itself are left alone, and re-runs never count anything twice.
#
#   ./scripts/paypal-donations.sh                  # show what's in the last 7 days
#   ./scripts/paypal-donations.sh --apply          # ...and save it
#   ./scripts/paypal-donations.sh --since 2026-01-01 --list   # from a date, listing each payment
#
# Daily from cron (PayPal shows new transactions up to three hours late):
#   15 4 * * * cd /home/forum/forums && ./scripts/paypal-donations.sh --apply >> data/donations-import.log 2>&1
#
# Needs live PayPal credentials in Donation settings, and "Transaction search"
# ticked on the PayPal app. See "Importing earlier donations" in docs/admin-guide.md.
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

case " $* " in
  *" --since "*|*" --days "*) ;;
  *) set -- --days 7 "$@" ;;
esac
echo "$(date) importing PayPal donations"
$COMPOSE exec -T web python manage.py donation_import_paypal "$@"
