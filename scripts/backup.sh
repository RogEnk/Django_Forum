#!/bin/sh
# Nightly backup of the forum database and uploaded files.
# Run from the repo folder on the server, e.g. from cron at 3:30 AM:
#   30 3 * * * cd /home/forum/forums && ./scripts/backup.sh >> backups/backup.log 2>&1
# Keeps KEEP_DAYS days of backups in ./backups (default 14).
set -eu

KEEP_DAYS="${KEEP_DAYS:-14}"
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"
STAMP="$(date +%Y-%m-%d_%H%M)"
mkdir -p backups

echo "$(date) backing up database"
$COMPOSE exec -T db pg_dump -U forums -d forums --format=custom --file="/backups/db_$STAMP.dump"

echo "$(date) backing up media"
tar -czf "backups/media_$STAMP.tar.gz" -C data media

find backups -name 'db_*.dump' -mtime +"$KEEP_DAYS" -delete
find backups -name 'media_*.tar.gz' -mtime +"$KEEP_DAYS" -delete
echo "$(date) done: backups/db_$STAMP.dump backups/media_$STAMP.tar.gz"
