"""The setup code, kept in a file only someone with access to the server can read or upload.

The wizard asks for this code before it shows anything. If there is no
setup.key yet, the forum makes one with a random code; it is deleted when
setup finishes.
"""

import hmac
import os
import secrets
import threading
import time

from django.conf import settings

MIN_LENGTH = 12
MAX_FAILURES = 10
LOCKOUT_SECONDS = 15 * 60

_lock = threading.Lock()
_failures = {"count": 0, "until": 0.0}


def new_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
    raw = "".join(secrets.choice(alphabet) for _ in range(20))
    return "-".join(raw[i:i + 5] for i in range(0, 20, 5))


def read_key():
    """The code in setup.key, or None when there's no usable file."""
    try:
        code = settings.SETUP_KEY_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    return code if len(code) >= MIN_LENGTH else None


def ensure_key():
    """Return the current code, creating setup.key first if needed (None if that fails)."""
    code = read_key()
    if code:
        return code
    path = settings.SETUP_KEY_FILE
    code = new_code()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():  # too short or unreadable: leave the person's file alone
            return None
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(code + "\n")
    except OSError:
        return read_key()  # another process may have just written it
    return code


def delete_key():
    try:
        settings.SETUP_KEY_FILE.unlink()
    except FileNotFoundError:
        pass


def locked_out():
    return time.monotonic() < _failures["until"]


def check(code):
    """True when ``code`` matches setup.key. Too many wrong codes lock the wizard for a while."""
    with _lock:
        if locked_out():
            return False
        expected = read_key()
        ok = bool(expected) and hmac.compare_digest((code or "").strip().encode(), expected.encode())
        if ok:
            _failures["count"] = 0
        else:
            _failures["count"] += 1
            if _failures["count"] >= MAX_FAILURES:
                _failures["count"] = 0
                _failures["until"] = time.monotonic() + LOCKOUT_SECONDS
        return ok
