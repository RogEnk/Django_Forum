#!/bin/sh
# Restore a backup made by backup.sh. This REPLACES the current forum data.
#   ./scripts/restore.sh backups/db_2026-12-30_0330.dump [backups/media_2026-12-30_0330.tar.gz]
set -eu

DB_FILE="${1:?Usage: restore.sh DB_DUMP [MEDIA_TAR]}"
MEDIA_FILE="${2:-}"
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

printf "This replaces the live forum data with %s. Type yes to continue: " "$DB_FILE"
read -r answer
[ "$answer" = "yes" ] || { echo "Cancelled."; exit 1; }

$COMPOSE stop web
$COMPOSE exec -T db pg_restore -U forums -d forums --clean --if-exists --no-owner "/backups/$(basename "$DB_FILE")"
if [ -n "$MEDIA_FILE" ]; then
  rm -rf data/media
  mkdir -p data
  tar -xzf "$MEDIA_FILE" -C data
fi
$COMPOSE start web
echo "Restored."
