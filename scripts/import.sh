#!/bin/sh
# Run the IPB import: starts the import database, waits until it's ready,
# runs the import, then stops the database again.
#
#   cd ~/forums
#   ./scripts/import.sh                    # everything except copying files
#   ./scripts/import.sh members events     # only these steps
#
# Steps: groups members forums topics posts attachments messages pages
#        gallery emoticons events reactions motd files recount
# Checking every upload takes a while, so the "files" step only runs when you
# name it, and then it reads /ipb-uploads.
#
# Settings, read from .env (or the environment):
#   IPB_PREFIX=ipb_      IPB's table prefix (sql_tbl_prefix in conf_global.php)
#   OLD_URLS="https://example.com/forums http://example.com/forums"
#                        the old forum's addresses, so links to it inside posts
#                        point at the new forum
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nIMPORT STOPPED: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "run this as the user that runs the forum, not root."
[ -f .env ] || fail "no .env file here. Run this from the forums folder (cd ~/forums)."

env_value() { sed -n "s/^$1=//p" .env | tail -n 1 | sed 's/^"\(.*\)"$/\1/'; }
OLD_URLS="${OLD_URLS:-$(env_value OLD_URLS)}"
IPB_PREFIX="${IPB_PREFIX:-$(env_value IPB_PREFIX)}"

say "Starting the IPB import database"
$COMPOSE --profile import up -d ipb-db

say "Waiting for it to be ready (loading a new dump can take several minutes)"
i=0
# Over TCP, so it only answers once the dump has loaded and the real server is up.
until $COMPOSE --profile import exec -T ipb-db mariadb-admin ping -h 127.0.0.1 -uipb -pipb --silent >/dev/null 2>&1; do
  i=$((i + 1))
  [ "$i" -lt 240 ] || fail "the import database isn't ready after 20 minutes. Check: $COMPOSE --profile import logs --tail 30 ipb-db"
  sleep 5
done
echo "Ready."

args=""
[ -z "$IPB_PREFIX" ] || args="--prefix $IPB_PREFIX"
for url in $OLD_URLS; do args="$args --old-url $url"; done
if [ "$#" -gt 0 ]; then
  args="$args --only $*"
  case " $* " in *" files "*) args="$args --uploads /ipb-uploads" ;; esac
else
  args="$args --only groups members forums topics posts attachments messages pages gallery emoticons events reactions motd recount"
fi

say "Importing"
status=0
# shellcheck disable=SC2086
$COMPOSE exec -T web python manage.py import_ipb $args || status=$?

# Once IPB's smileys have been swapped for Noto Emoji, re-importing would bring
# the old pictures back, so swap them again.
if [ "$status" -eq 0 ] && [ -d data/media/emoticons-replaced ]; then
  say "Swapping emoticons for Noto Emoji again"
  $COMPOSE exec -T web python manage.py swap_emoticons --apply || status=$?
fi

say "Stopping the IPB import database"
$COMPOSE --profile import stop ipb-db

[ "$status" -eq 0 ] || fail "the import reported an error (see above)."
say "Done."
