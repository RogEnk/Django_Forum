"""Checks that keep spam bots from signing up. Each can be turned off in settings."""

import hashlib
import json
import logging
import time
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path

from django.core import signing

from apps.pages import site_settings

log = logging.getLogger(__name__)

DISPOSABLE_FILE = Path(__file__).parent / "data" / "disposable_domains.txt"
STOPFORUMSPAM_URL = "https://api.stopforumspam.org/api"
FORM_SALT = "accounts.register.started"


@lru_cache(maxsize=1)
def disposable_domains():
    try:
        lines = DISPOSABLE_FILE.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        # Never let a missing list stop people signing up.
        log.error("Disposable email list not loaded: %s", exc)
        return frozenset()
    return frozenset(line.strip().lower() for line in lines if line.strip() and not line.startswith("#"))


def email_domain(email):
    return email.rsplit("@", 1)[-1].strip().lower().rstrip(".")


def is_blocked_domain(email):
    """True for throwaway mail services and for domains listed in BLOCKED_EMAIL_DOMAINS.

    Subdomains count too, so x.mailinator.com is caught by mailinator.com.
    """
    domain = email_domain(email)
    blocked = {d.lower() for d in site_settings.get().BLOCKED_EMAIL_DOMAINS}
    if site_settings.get().BLOCK_DISPOSABLE_EMAIL:
        blocked = blocked | disposable_domains()
    parts = domain.split(".")
    return any(".".join(parts[i:]) in blocked for i in range(len(parts) - 1))


def stopforumspam_hit(email, ip):
    """Ask StopForumSpam whether this IP or email is a known spammer.

    Only an MD5 hash of the email is sent. If the service can't be reached,
    the sign-up is allowed (and logged), so an outage never locks people out.
    Returns a short reason when listed, otherwise None.
    """
    site = site_settings.get()
    if not site.STOPFORUMSPAM:
        return None
    params = {"json": "", "emailhash": hashlib.md5(email.strip().lower().encode()).hexdigest()}
    if ip:
        params["ip"] = ip
    url = f"{STOPFORUMSPAM_URL}?{urllib.parse.urlencode(params)}"
    try:
        with urllib.request.urlopen(url, timeout=site.STOPFORUMSPAM_TIMEOUT) as response:
            data = json.load(response)
    except Exception as exc:  # noqa: BLE001
        log.warning("StopForumSpam check skipped: %s", exc)
        return None
    if not data.get("success"):
        log.warning("StopForumSpam check skipped: %s", data.get("error", "no success flag"))
        return None
    # One entry per thing looked up, e.g. {"ip": {...}, "emailhash": {...}}.
    for field, entry in data.items():
        if not isinstance(entry, dict):
            continue
        confidence = float(entry.get("confidence") or 0)
        if entry.get("appears") and confidence >= site.STOPFORUMSPAM_MIN_CONFIDENCE:
            return field
    return None


def form_token():
    """A signed timestamp put in the sign-up form, to spot forms filled in too fast."""
    return signing.dumps(time.time(), salt=FORM_SALT)


def filled_too_fast(token):
    """True when the form came back sooner than REGISTRATION_MIN_SECONDS, or the token is missing or forged."""
    try:
        started = signing.loads(token or "", salt=FORM_SALT, max_age=24 * 3600)
    except signing.BadSignature:
        return True
    return time.time() - float(started) < site_settings.get().REGISTRATION_MIN_SECONDS
