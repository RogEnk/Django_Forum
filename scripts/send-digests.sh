#!/bin/sh
# Email the daily and weekly digests (followed topics and private messages) that are due,
# and tidy away read markers older than the unread window and old notifications.
# Run it every hour from cron; it only sends what is due (at DIGEST_HOUR, and
# on DIGEST_WEEKDAY for weekly ones), so an extra or missed run is harmless:
#   7 * * * * cd /home/forum/forums && ./scripts/send-digests.sh >> data/digests.log 2>&1
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

echo "$(date) sending digests"
$COMPOSE exec -T web python manage.py send_topic_digests
$COMPOSE exec -T web python manage.py send_message_digests
$COMPOSE exec -T web python manage.py prune_read_markers
$COMPOSE exec -T web python manage.py prune_notifications
