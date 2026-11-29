import os
import stat

from cryptography.fernet import Fernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


def key_path():
    return settings.BASE_DIR / "data" / "secrets" / "donations.key"


def _fernet():
    path = key_path()
    try:
        if path.is_symlink() or not path.is_file():
            raise ImproperlyConfigured("The donations encryption key is missing or is not a regular file.")
        if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ImproperlyConfigured("The donations encryption key must not be accessible to group or other users.")
        return Fernet(path.read_bytes().strip())
    except (OSError, ValueError) as exc:
        raise ImproperlyConfigured("The donations encryption key cannot be read or is invalid.") from exc


def encrypt(value):
    return _fernet().encrypt(value.encode("utf-8"))


def decrypt(value):
    return _fernet().decrypt(bytes(value)).decode("utf-8")
