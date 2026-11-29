"""Start an IPB import of the optional sections from the admin.

The import runs as a separate `manage.py import_ipb` process so a long file
copy doesn't hold up the web server. It writes its output to a log file the
admin shows while it runs, and saves the whole log to the ImportRun at the end.
"""

import os
import subprocess
import sys

from django.conf import settings
from django.utils import timezone

from apps.pages import site_settings

from .models import Addon, ImportRun

# Started processes, kept so they can be reaped once they finish.
_children = []

START_DB_HINT = (
    "Start the import database first (on the server, in the forum folder: "
    "podman compose -f compose.prod.yaml --profile import up -d ipb-db), wait a minute, and try again."
)


class CannotStart(Exception):
    pass


def plan(addons):
    """The import steps for these add-ons, and whether the files step is needed."""
    keys = [a.key for a in addons if a.migrate]
    # Pages' images are forum files, so the files step covers them too.
    copy = [a.key for a in addons if a.migrate and not a.in_place]
    steps = list(keys) + (["files"] if copy else [])
    return keys, steps


def running():
    """The import that is still running, if any. Marks ones whose process has gone as failed."""
    _reap()
    for run in ImportRun.objects.filter(status=ImportRun.RUNNING):
        if run.pid and _alive(run.pid):
            return run
        run.status = ImportRun.FAILED
        run.finished_at = timezone.now()
        run.log = run.current_log() + "\nThe import stopped unexpectedly (was the forum restarted?).\n"
        run.save(update_fields=["status", "finished_at", "log"])
    return None


def check_ipb_database():
    from apps.importer.source import Source, connect_mysql

    if not settings.IPB_DATABASE_URL:
        raise CannotStart("IPB_DATABASE_URL isn't set in .env, so there's no IPB database to import from.")
    try:
        connection = connect_mysql(settings.IPB_DATABASE_URL, connect_timeout=5)
    except Exception as exc:  # noqa: BLE001
        raise CannotStart(f"Couldn't reach the IPB database ({exc}). {START_DB_HINT}") from exc
    try:
        prefix = site_settings.get().IPB_PREFIX
        if not Source(connection, prefix=prefix).has_table("core_members"):
            raise CannotStart(
                f"The IPB database has no {prefix}core_members table. "
                "Is the IPB table prefix right (Site settings, or IPB_PREFIX in .env)?"
            )
    finally:
        connection.close()


def start(addons, user=None):
    keys, steps = plan(addons)
    if not keys:
        raise CannotStart("None of the chosen sections has \"Import from IPB\" ticked.")
    current = running()
    if current:
        raise CannotStart(f"An import is already running (started {current.started_at:%H:%M}). Wait for it to finish.")
    check_ipb_database()

    run = ImportRun.objects.create(steps=" ".join(steps), started_by=user if user and user.pk else None)
    os.makedirs(settings.IMPORT_LOG_DIR, exist_ok=True)
    command = [
        sys.executable, str(settings.BASE_DIR / "manage.py"), "import_ipb",
        "--only", *steps, "--addons", *keys, "--run-id", str(run.pk),
    ]
    if "files" in steps:
        if Addon.PAGES not in keys:
            # Only the sections' files; the forum's own files were copied already.
            command += ["--skip-forum-files"]
        if settings.IPB_UPLOADS_DIR:
            command += ["--uploads", settings.IPB_UPLOADS_DIR]
        if settings.IPB_DOWNLOADS_DIR:
            command += ["--downloads", settings.IPB_DOWNLOADS_DIR]
    site = site_settings.get()
    if site.IPB_PREFIX:
        command += ["--prefix", site.IPB_PREFIX]
    for url in site.OLD_URLS:
        command += ["--old-url", url]

    with open(run.log_path, "w", encoding="utf-8") as log:
        log.write(f"Started by {user or 'the admin'}: {' '.join(steps)}\n")
        log.flush()
        child = subprocess.Popen(
            command, cwd=settings.BASE_DIR, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    _children.append(child)
    run.pid = child.pid
    run.save(update_fields=["pid"])
    return run


def _reap():
    for child in list(_children):
        if child.poll() is not None:
            _children.remove(child)


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


__all__ = ["Addon", "CannotStart", "check_ipb_database", "plan", "running", "start"]
