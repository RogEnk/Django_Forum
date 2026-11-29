#!/bin/sh
# Update the forum to the latest code and restart it.
#
# Run it on the server as the user that runs the forum (not root):
#   cd ~/forums && ./scripts/update.sh
#
# What it does:
#   1. Downloads the latest code from GitHub (git pull).
#   2. Builds the new version while the old one keeps running.
#   3. Restarts the forum. Database changes (migrations) and static files are
#      applied automatically when it starts. The forum is down for about a minute.
#   4. Checks that the forum answers again.
# If anything goes wrong it stops and says so. Nothing is deleted.
set -eu

cd "$(dirname "$0")/.."
COMPOSE="${COMPOSE:-podman compose -f compose.prod.yaml}"

say() { printf '\n==> %s\n' "$*"; }
fail() { printf '\nUPDATE STOPPED: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "run this as the user that runs the forum, not root."
[ -f .env ] || fail "no .env file here. Run this from the forums folder (cd ~/forums)."

say "Getting the latest code"
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  git status --short --untracked-files=no
  fail "the files above were edited on the server. Ask for help before updating, so the edits aren't lost."
fi
before="$(git rev-parse --short HEAD)"
git pull --ff-only || fail "git pull failed (see the message above)."
after="$(git rev-parse --short HEAD)"
# If this script itself just changed, run the new copy so its new steps apply
# on this update rather than the next one.
if [ "$before" != "$after" ] && [ -z "${UPDATE_RESTARTED:-}" ] \
   && ! git diff --quiet "$before" "$after" -- scripts/update.sh; then
  echo "This update script changed; running the new version."
  UPDATE_RESTARTED=1 exec ./scripts/update.sh "$@"
fi
if [ "$before" = "$after" ]; then
  echo "Already up to date ($after). Rebuilding anyway."
else
  echo "Updated $before -> $after:"
  git log --oneline "$before..$after"
fi
port="$(python3 scripts/web_port.py show)" || fail "the configured web port could not be read."

say "Building the new version (the forum stays up meanwhile)"
# The version shown in the footer credit, e.g. v1.5 (or v1.5-3-gabc1234 a few
# commits after that tag). Not tracked by git.
git describe --tags --always > .version 2>/dev/null || rm -f .version
$COMPOSE build web || fail "the build failed (see the messages above). The old version is still running."

say "Restarting the forum"
# --profile import also stops the IPB import database if it was left running;
# otherwise podman can't remove the pod.
$COMPOSE --profile import down
# podman needs the mounted folders to exist (any may be a link).
for d in ipb-uploads ipb-downloads data/config data/secrets; do [ -e "$d" ] || [ -L "$d" ] || mkdir -p "$d"; done
$COMPOSE up -d || fail "the forum didn't start. Show the output of: $COMPOSE logs --tail 50 web"

say "Waiting for the forum to answer"
i=0
until curl -fsS -o /dev/null "http://127.0.0.1:$port/healthz" 2>/dev/null; do
  i=$((i + 1))
  if [ "$i" -ge 60 ]; then
    $COMPOSE logs --tail 40 web
    fail "the forum hasn't answered after 3 minutes. The last log lines are above."
  fi
  sleep 3
done

say "Done. The forum is running version $after."
