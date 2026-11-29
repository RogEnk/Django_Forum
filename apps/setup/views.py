"""The first-run setup wizard.

Step 1 runs in setup mode (no SECRET_KEY yet): check the code from setup.key,
ask for the site address, database, Redis and mail, test them, write the
settings file with a new SECRET_KEY, and restart.

Step 2 runs on the restarted forum (SETUP_STAGE=admin): name the forum,
create the first admin, then switch the wizard off for good (SETUP_COMPLETE)
and delete setup.key. The admin can add a passkey straight away.
"""

import logging
import os
import secrets
import threading

from django.conf import settings
from django.contrib.auth import login
from django.core import signing
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache

from . import checks, envfile, keyfile, state
from .forms import AdminForm, CodeForm, SettingsForm, time_zone_choices

logger = logging.getLogger("djangora.setup")

SESSION_KEY = "setup_ok"
HANDOFF_COOKIE = "setup_handoff"
HANDOFF_SALT = "djangora.setup.handoff"
HANDOFF_MAX_AGE = 2 * 3600


def _open_or_404():
    if not state.wizard_open():
        raise Http404


def _stage():
    return "settings" if settings.SETUP_MODE else "admin"


def _verified(request):
    if request.session.get(SESSION_KEY):
        return True
    # Coming back from step 1: a cookie signed with the SECRET_KEY step 1 wrote.
    token = request.COOKIES.get(HANDOFF_COOKIE)
    if token and not settings.SETUP_MODE:
        try:
            signing.loads(token, salt=HANDOFF_SALT, max_age=HANDOFF_MAX_AGE)
        except signing.BadSignature:
            return False
        request.session[SESSION_KEY] = True
        return True
    return False


def _page(request, template, context=None, status=200):
    context = {"stage": _stage(), "step": 1 if settings.SETUP_MODE else 2, **(context or {})}
    response = render(request, template, context, status=status)
    response["X-Robots-Tag"] = "noindex"
    return response


@never_cache
def start(request):
    """Ask for the code from setup.key."""
    _open_or_404()
    if _verified(request):
        return redirect("setup:settings" if settings.SETUP_MODE else "setup:admin")
    code = keyfile.ensure_key()
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if keyfile.check(form.cleaned_data["code"]):
            request.session.cycle_key()
            request.session[SESSION_KEY] = True
            return redirect("setup:settings" if settings.SETUP_MODE else "setup:admin")
        if keyfile.locked_out():
            form.add_error(None, "Too many wrong codes. Try again in 15 minutes.")
        else:
            form.add_error("code", "That isn't the code in setup.key.")
    return _page(request, "setup/code.html", {
        "form": form, "key_file": settings.SETUP_KEY_FILE.name, "key_dir": settings.SETUP_FILES_SHOWN, "key_ready": bool(code),
        "min_length": keyfile.MIN_LENGTH, "secure": request.is_secure(),
    })


def restart_soon(delay=1.5):
    """Exit once the response is on its way; the container (or service manager) starts us again.

    Exit code 3 also makes Django's runserver reload itself.
    """
    threading.Timer(delay, os._exit, args=(3,)).start()


@never_cache
def settings_step(request):
    _open_or_404()
    if not settings.SETUP_MODE:
        return redirect("setup:start")
    if not _verified(request):
        return redirect("setup:start")
    form = SettingsForm(request.POST or None, request=request)
    results = []
    if request.method == "POST" and form.is_valid():
        values = form.values()
        database_url = values.get("DATABASE_URL") or os.environ.get("DATABASE_URL", "")
        if database_url:
            results.append(("Database", *checks.database(database_url)))
        else:
            results.append(("Database", False, "No database is set."))
        redis_url = values.get("REDIS_URL") or (os.environ.get("REDIS_URL", "") if "REDIS_URL" in form.locked else "")
        if redis_url:
            results.append(("Redis", *checks.redis(redis_url)))
        email_url = values.get("EMAIL_URL") or (os.environ.get("EMAIL_URL", "") if "EMAIL_URL" in form.locked else "")
        if email_url:
            results.append(("Mail", *checks.email(email_url)))
        if all(ok for _, ok, _ in results):
            secret_key = secrets.token_urlsafe(50)
            values["SECRET_KEY"] = secret_key
            values["SETUP_STAGE"] = "admin"
            try:
                envfile.write(settings.ENV_FILE, values, remove={"SETUP_COMPLETE"})
            except (OSError, ValueError) as exc:
                logger.error("Setup couldn't write %s: %s", settings.ENV_FILE, exc)
                return _page(request, "setup/write_failed.html", {
                    "path": f"{settings.ENV_FILE.name} in {settings.SETUP_FILES_SHOWN}", "error": exc,
                    "text": envfile.render(settings.ENV_FILE, values, remove={"SETUP_COMPLETE"}),
                })
            logger.warning("Setup wrote %s; restarting.", settings.ENV_FILE)
            prefix = form.new_prefix()
            response = _page(request, "setup/restarting.html", {
                "status_url": f"{prefix}setup/status/", "next_url": f"{prefix}setup/",
            })
            response.set_cookie(
                HANDOFF_COOKIE, signing.dumps(True, key=secret_key, salt=HANDOFF_SALT),
                max_age=HANDOFF_MAX_AGE, httponly=True, samesite="Lax", secure=request.is_secure(),
            )
            request.session.flush()
            restart_soon()
            return response
    return _page(request, "setup/settings.html", {"form": form, "results": results,
                                                   "in_container": checks.in_container()})


def status(request):
    """Polled by the "restarting" page until step 2 answers."""
    return JsonResponse({"stage": _stage() if state.wizard_open() else "done"},
                        headers={"Cache-Control": "no-store"})


_migrate_lock = threading.Lock()


def migrate_if_needed():
    """Create the forum's tables if nothing did yet (the container's start script normally does)."""
    from django.core.management import call_command

    with _migrate_lock:
        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            call_command("migrate", interactive=False, verbosity=0)


@never_cache
def admin_step(request):
    _open_or_404()
    if settings.SETUP_MODE:
        return redirect("setup:start")
    if not _verified(request):
        return redirect("setup:start")
    from apps.pages import site_settings
    from apps.pages.models import SiteSettings

    initial = {"time_zone": settings.TIME_ZONE}
    if "@" in (getattr(settings, "EMAIL_HOST_USER", "") or ""):
        initial["from_email"] = settings.EMAIL_HOST_USER
    form = AdminForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            form_user = _create_admin(d)
            row, _ = SiteSettings.objects.get_or_create(pk=1)
            for field, key in (("site_name", "site_name"), ("time_zone", "time_zone"),
                               ("default_from_email", "from_email")):
                name = site_settings.FIELDS[field][0]
                if d.get(key) and not site_settings.in_env(name):
                    setattr(row, field, d[key])
            row.save()
        try:
            finish()
        except (OSError, ValueError) as exc:
            logger.error("Setup couldn't switch itself off: %s", exc)
            return _page(request, "setup/write_failed.html", {
                "path": f"{settings.ENV_FILE.name} in {settings.SETUP_FILES_SHOWN}", "error": exc, "finishing": True,
                "text": envfile.render(settings.ENV_FILE, {"SETUP_COMPLETE": "True"}, remove={"SETUP_STAGE"}),
            })
        login(request, form_user, backend=settings.AUTHENTICATION_BACKENDS[0])
        response = redirect("setup:done")
        response.delete_cookie(HANDOFF_COOKIE)
        return response
    return _page(request, "setup/admin.html", {"form": form, "time_zones": time_zone_choices()})


def _create_admin(d):
    from apps.accounts.models import User

    return User.objects.create_superuser(username=d["username"], email=d["email"], password=d["password1"])


def finish():
    """Switch the wizard off for good: mark the settings file and delete setup.key."""
    envfile.write(settings.ENV_FILE, {"SETUP_COMPLETE": "True"}, remove={"SETUP_STAGE"})
    state.finished = True
    keyfile.delete_key()
    logger.warning("Setup finished; the wizard is now off and setup.key is deleted.")


@never_cache
def done(request):
    if not (state.finished and request.user.is_authenticated and request.user.is_superuser):
        raise Http404
    return render(request, "setup/done.html", {"step": 3})

