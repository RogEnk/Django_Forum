#!/bin/sh
# Email the daily and weekly digests (followed topics and private messages) that are due,
# post the quote and joke of the day where the admin set that up,
# and tidy away read markers older than the unread window, old notifications
# and IP addresses older than 90 days.
# Run it every hour from cron; it only sends what is due (at DIGEST_HOUR, and
# on DIGEST_WEEKDAY for weekly ones), so an extra or missed run is harmless:
#   7 * * * * cd /home/forum/forums && ./scripts/send-digests.sh >> data/digests.log 2>&1
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

echo "$(date) sending digests"
$COMPOSE exec -T web python manage.py send_topic_digests
$COMPOSE exec -T web python manage.py send_message_digests
$COMPOSE exec -T web python manage.py post_daily
$COMPOSE exec -T web python manage.py prune_read_markers
$COMPOSE exec -T web python manage.py prune_notifications
$COMPOSE exec -T web python manage.py prune_ip_addresses
