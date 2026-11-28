"""Sending Downloads files to members who may download them.

The download view checks permissions, then hands the file over in the way
chosen in the admin (Optional sections > Downloads > Download delivery):

- The forum reads the file and streams it (the default). Works everywhere
  with no web server changes, but each download keeps a little of the forum
  busy while it runs, and a broken download can't resume.
- Apache sends it: the forum answers with an X-Sendfile header and Apache's
  mod_xsendfile sends the file. Fast and resumable; needs the module.
- nginx sends it: the forum answers with X-Accel-Redirect to an internal
  location. Fast and resumable; built into nginx.
- Redirect: the old way, to the file's public address. Anyone with that
  address can download it, so the permission only hides the button.

Except for the redirect, the web server must not serve the files directly,
or the permission can be skipped by anyone who knows a file's address. The
admin page shows the web server lines and can check that they work.
"""

import logging
import mimetypes
import posixpath
from pathlib import Path
from urllib.parse import quote

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect
from django.utils.http import content_disposition_header

from apps.addons.models import Addon

from .models import FILES_FOLDER

log = logging.getLogger(__name__)

DJANGO, X_SENDFILE, X_ACCEL, REDIRECT = (Addon.SEND_DJANGO, Addon.SEND_X_SENDFILE, Addon.SEND_X_ACCEL,
                                         Addon.SEND_REDIRECT)
# nginx internal locations the X-Accel-Redirect header points into.
X_ACCEL_PREFIX = "protected-files"

# A small file the admin's delivery check asks the web server to send.
CHECK_FILE = f"{FILES_FOLDER}/delivery-check.txt"


def mode():
    return Addon.get(Addon.DOWNLOADS).send_mode or DJANGO


def _split(name):
    """(where, relative path) for a stored file name: where is "ipb" for files
    left in IPB's folder, else "media". None for unsafe names."""
    name = (name or "").lstrip("/")
    rel = posixpath.normpath(name)
    if not name or rel.startswith("../") or rel in (".", ".."):
        return None
    addon = Addon.get(Addon.DOWNLOADS)
    folder = addon.effective_folder
    if addon.in_place and rel.startswith(folder + "/"):
        return "ipb", rel[len(folder) + 1:]
    return "media", rel


def _inside(root, rel):
    root = Path(root).resolve()
    path = (root / rel).resolve()
    return path if path.is_relative_to(root) else None


def local_path(name):
    """Where the forum itself can read a stored file, or None."""
    split = _split(name)
    if not split:
        return None
    where, rel = split
    root = settings.IPB_DOWNLOADS_DIR if where == "ipb" else settings.MEDIA_ROOT
    return _inside(root, rel) if root else None


def server_media_root(addon=None):
    addon = addon or Addon.get(Addon.DOWNLOADS)
    return (addon.server_media_root.strip() or str(settings.MEDIA_ROOT)).rstrip("/")


def server_path(name):
    """The file's path as the web server sees it, for X-Sendfile, or None."""
    split = _split(name)
    if not split:
        return None
    where, rel = split
    addon = Addon.get(Addon.DOWNLOADS)
    root = addon.ipb_folder.strip().rstrip("/") if where == "ipb" else server_media_root(addon)
    # Paths are joined, not resolved: they're on the web server, not here.
    return posixpath.join(root, rel) if root else None


def accel_uri(name):
    """The internal nginx address for a stored file, for X-Accel-Redirect, or None."""
    split = _split(name)
    if not split:
        return None
    where, rel = split
    return f"/{settings.URL_PREFIX}{X_ACCEL_PREFIX}/{where}/{quote(rel)}"


def _content_type(filename):
    kind, encoding = mimetypes.guess_type(filename)
    return "application/octet-stream" if encoding or not kind else kind


def send_name(name, filename, how=None):
    """The response that hands the stored file `name` to the browser as `filename`."""
    how = how or mode()
    if how == REDIRECT:
        return redirect(default_storage.url(name))
    if how in (X_SENDFILE, X_ACCEL):
        target = server_path(name) if how == X_SENDFILE else accel_uri(name)
        if not target:
            raise Http404
        response = HttpResponse(content_type=_content_type(filename))
        response["X-Sendfile" if how == X_SENDFILE else "X-Accel-Redirect"] = target
    else:
        path = local_path(name)
        if not path or not path.is_file():
            log.warning("Downloads file missing: %s (looked for %s)", name, path)
            raise Http404("File not found.")
        response = FileResponse(path.open("rb"), content_type=_content_type(filename))
    response["Content-Disposition"] = content_disposition_header(True, filename)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response


def send(item):
    """The response that hands an Item's uploaded file to the browser."""
    return send_name(item.upload.name, item.display_name)
