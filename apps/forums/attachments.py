"""Images and files members attach to posts.

The editor uploads each file as soon as it is dropped, pasted or picked
(``upload`` view), before the post is saved. The upload is kept with no post
until the post that shows it is saved (``link_to_post``); uploads never used
in a post are removed after a day.

Pictures go in the post as an ``<img>`` that the web server serves straight
from the media folder, like imported IPB images. Other files go in as a link
to the ``attachment`` view, which checks the forum's download permission and
sends the file as a download. They are stored under random names, so an upload
can never be run as a script or opened as a web page on the site.
"""

import io
import posixpath
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from PIL import Image as PILImage, ImageOps, UnidentifiedImageError

from apps.pages import site_settings

from .models import Attachment

IMAGE_FORMATS = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "gif": "GIF", "webp": "WEBP"}
# Never accepted, whatever the Site settings say: browsers or the web server
# could run them as part of the site.
BLOCKED_TYPES = {
    "htm", "html", "shtml", "xhtml", "xht", "mht", "mhtml", "svg", "svgz", "xml", "xsl", "xslt",
    "js", "mjs", "css", "php", "php3", "php4", "php5", "php7", "phtml", "phar", "pl", "py", "cgi",
    "asp", "aspx", "jsp", "sh", "htaccess", "swf",
}
# How long an upload may wait for its post before it's cleaned up.
UNUSED_FOR = timedelta(days=1)
# Most uploads one member may have waiting for a post at once.
MAX_WAITING = 50


class UploadError(ValueError):
    pass


def waiting(user):
    """The member's new uploads not in a post yet. Imported IPB attachments that
    belonged to messages or other places also have no post, so they don't count."""
    return Attachment.objects.filter(uploader=user, post__isnull=True, ipb_id__isnull=True)


def limits():
    values = site_settings.get()
    types = sorted({t.lower().lstrip(".") for t in values.ATTACHMENT_FILE_TYPES} - BLOCKED_TYPES - {""})
    return {
        "max_bytes": max(int(values.ATTACHMENT_MAX_MB), 0) * 1024 * 1024,
        "types": types,
        "image_max_px": max(int(values.ATTACHMENT_IMAGE_MAX_PX), 0),
    }


def extension(name):
    ext = posixpath.splitext((name or "").lower())[1].lstrip(".")
    return ext


def _shrink(uploaded, fmt, max_px):
    """The picture re-saved without its hidden details (and smaller if it's big),
    or None to keep the file as uploaded (animations)."""
    uploaded.seek(0)
    with PILImage.open(uploaded) as img:
        if getattr(img, "is_animated", False):
            return None
        img = ImageOps.exif_transpose(img)
        if max_px and max(img.size) > max_px:
            img.thumbnail((max_px, max_px))
        if fmt == "JPEG" and img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        buffer = io.BytesIO()
        options = {"quality": 85, "optimize": True} if fmt in ("JPEG", "WEBP") else {}
        img.save(buffer, fmt, **options)
    return buffer.getvalue()


def _check_image(uploaded, ext):
    """Raise UploadError unless the file really is the picture its name says."""
    try:
        uploaded.seek(0)
        with PILImage.open(uploaded) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, PILImage.DecompressionBombError):
        raise UploadError("That picture couldn't be read. It may be damaged or not really a picture.")
    if fmt != IMAGE_FORMATS[ext]:
        raise UploadError(f"That file isn't really a .{ext} picture.")
    return fmt


def save_upload(uploaded, user):
    """Check an uploaded file against the limits and store it. Returns the Attachment."""
    rules = limits()
    name = (uploaded.name or "file").replace("\\", "/").split("/")[-1][:255] or "file"
    ext = extension(name)
    if not ext or ext not in rules["types"]:
        allowed = ", ".join(rules["types"]) or "none"
        raise UploadError(f"Files of that type can't be attached. Allowed: {allowed}.")
    if uploaded.size > rules["max_bytes"]:
        raise UploadError(f"That file is too big. The largest allowed is {rules['max_bytes'] // (1024 * 1024)} MB.")
    if uploaded.size == 0:
        raise UploadError("That file is empty.")
    remove_unused(user)
    if waiting(user).count() >= MAX_WAITING:
        raise UploadError("You have a lot of uploads waiting. Post them first, then attach more.")

    is_image = ext in IMAGE_FORMATS
    content = None
    if is_image:
        fmt = _check_image(uploaded, ext)
        try:
            data = _shrink(uploaded, fmt, rules["image_max_px"])
        except (OSError, ValueError, PILImage.DecompressionBombError):
            raise UploadError("That picture couldn't be read. It may be damaged or not really a picture.")
        if data is not None:
            content = ContentFile(data)
    uploaded.seek(0)
    # Pictures and downloads in separate folders, so the web server can refuse
    # to hand out downloads directly (the forum checks permission first).
    folder = "images" if is_image else "files"
    storage = Attachment._meta.get_field("file").storage
    stored = storage.save(f"attachments/{folder}/{timezone.now():%Y/%m}/{uuid.uuid4().hex}.{ext}",
                          content or uploaded)
    attachment = Attachment(uploader=user, original_name=name, is_image=is_image)
    attachment.file.name = stored
    attachment.size = storage.size(stored)
    attachment.save()
    return attachment


def url_for(attachment):
    """Where a post links to the attachment: the picture itself, or the download view."""
    if attachment.is_image:
        return attachment.file.url
    return reverse("forums:attachment", args=[attachment.pk])


def as_json(attachment):
    return {
        "id": attachment.pk,
        "url": url_for(attachment),
        "name": attachment.original_name,
        "size": attachment.size,
        "is_image": attachment.is_image,
    }


def link_to_post(post, user):
    """Give the post the user's waiting uploads that its content shows or links to."""
    if user is None or not user.is_authenticated:
        return 0
    content = post.content or ""
    used = [a.pk for a in waiting(user) if url_for(a) in content]
    if used:
        Attachment.objects.filter(pk__in=used).update(post=post)
    return len(used)


def remove_unused(user=None):
    """Delete uploads that never made it into a post."""
    old = Attachment.objects.filter(post__isnull=True, ipb_id__isnull=True,
                                    uploaded_at__lt=timezone.now() - UNUSED_FOR)
    if user is not None:
        old = old.filter(uploader=user)
    count = 0
    for attachment in old:
        attachment.delete()  # the post_delete signal removes the file
        count += 1
    return count


@receiver(post_delete, sender=Attachment)
def delete_file(sender, instance, **kwargs):
    """Remove an uploaded file with its attachment. Imported IPB files are left alone."""
    if instance.ipb_id is None and instance.file:
        instance.file.storage.delete(instance.file.name)
