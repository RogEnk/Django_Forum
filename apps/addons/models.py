"""Optional sections (Gallery and Downloads): installed or not, imported from IPB
or not, and where their imported files live."""

import os
import re

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import CharField, Value
from django.db.models.functions import Concat, Substr

FOLDER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class Addon(models.Model):
    GALLERY = "gallery"
    DOWNLOADS = "downloads"
    PAGES = "pages"
    KEYS = [(GALLERY, "Gallery"), (DOWNLOADS, "Downloads"), (PAGES, "Pages")]
    # Sections that can be turned off and whose files can live elsewhere. Pages
    # (the welcome page) is always installed and its images are forum files,
    # so only its import can be switched off.
    SECTIONS = (GALLERY, DOWNLOADS)

    COPY = "copy"
    IN_PLACE = "in_place"
    FILE_MODES = [
        (COPY, "Copy them to a new folder in the forum's media folder"),
        (IN_PLACE, "Leave them in IPB's existing folder and serve them from there"),
    ]

    # Folder under MEDIA_ROOT (and MEDIA_URL) the imported files' paths start with.
    DEFAULT_FOLDERS = {
        (GALLERY, COPY): "ipb",  # shared with the forum's own IPB files
        (GALLERY, IN_PLACE): "ipb-gallery",
        (DOWNLOADS, COPY): "ipb-downloads",
        (DOWNLOADS, IN_PLACE): "ipb-downloads",
    }
    # The forum's own IPB files (attachments, avatars, emoticons) live here.
    FORUM_FOLDER = "ipb"

    # Where IPB keeps each add-on's files, relative to the IPB forum folder.
    IPB_SUBFOLDERS = {GALLERY: "uploads", DOWNLOADS: "downloads"}

    key = models.CharField(max_length=20, choices=KEYS, unique=True, editable=False)
    is_enabled = models.BooleanField(
        "installed", default=True,
        help_text="Show this section on the site. When off, its pages return \"not found\", it leaves "
                  "the menus, and its admin pages are hidden. Nothing is deleted, so you can turn it "
                  "back on at any time.",
    )
    migrate = models.BooleanField(
        "import from IPB", default=True,
        help_text="Include it when importing from IPB (categories, permissions, items and comments).",
    )
    file_mode = models.CharField(
        "IPB files", max_length=20, choices=FILE_MODES, default=COPY,
        help_text="Copying takes time and disk space but lets you delete the IPB folder afterwards. "
                  "Leaving them in place needs no copy, but IPB's folder must stay where it is and "
                  "the web server must be told about it (see \"Next steps\" below).",
    )
    folder = models.CharField(
        "folder name", max_length=100, blank=True,
        help_text="Name of the folder the files are served from, under the forum's media address. "
                  "Leave empty for the default (Gallery: ipb when copying, ipb-gallery in place; "
                  "Downloads: ipb-downloads).",
    )
    ipb_folder = models.CharField(
        "IPB folder on the server", max_length=500, blank=True,
        help_text="Only for leaving files in place: the full path of IPB's folder on the server, e.g. "
                  "/home/USER/public_html/forums/uploads for the Gallery or "
                  "/home/USER/public_html/forums/downloads for Downloads. Used to write the web "
                  "server lines below.",
    )
    # Downloads only: how files reach members who may download them (see
    # apps.downloads.sending).
    SEND_DJANGO = "django"
    SEND_X_SENDFILE = "x-sendfile"
    SEND_X_ACCEL = "x-accel"
    SEND_REDIRECT = "redirect"
    SEND_MODES = [
        (SEND_DJANGO, "The forum sends them (works everywhere; slower for large files)"),
        (SEND_X_SENDFILE, "Apache sends them with mod_xsendfile (fast and resumable; needs the module)"),
        (SEND_X_ACCEL, "nginx sends them with X-Accel-Redirect (fast and resumable)"),
        (SEND_REDIRECT, "Link straight to the file (no permission check: anyone with the link can download)"),
    ]
    send_mode = models.CharField(
        "download delivery", max_length=20, choices=SEND_MODES, default=SEND_DJANGO,
        help_text="The forum always checks the group's download permission first. Then either it sends "
                  "the file itself, which needs no setup but keeps the forum busy for the whole download "
                  "(and a resumed download makes it read the file again from the start), or it hands the "
                  "file to the web server, which is faster and resumes properly but needs the web server "
                  "set up. Use \"Check now\" below before switching.",
    )
    server_media_root = models.CharField(
        "forum media folder on the server", max_length=500, blank=True,
        help_text="Only for Apache or nginx delivery: the real path of the forum's media folder on the "
                  "server (not a symlink), e.g. /home/USER/forums/data/media. Leave empty if the forum "
                  "doesn't run in a container.",
    )
    # The folder imported rows point at right now, so a change can repoint them.
    applied_folder = models.CharField(max_length=100, blank=True, editable=False)

    class Meta:
        ordering = ["key"]
        verbose_name = "optional section"
        verbose_name_plural = "optional sections"

    def __str__(self):
        return self.get_key_display()

    # Lookups ----------------------------------------------------------------

    @classmethod
    def get(cls, key):
        """The settings for an add-on; an unsaved default row if there is none yet."""
        return cls.objects.filter(key=key).first() or cls(key=key)

    @classmethod
    def enabled(cls, key):
        return key not in cls.SECTIONS or cls.get(key).is_enabled

    @classmethod
    def folder_for(cls, key):
        return cls.get(key).effective_folder

    @property
    def is_section(self):
        return self.key in self.SECTIONS

    @property
    def effective_folder(self):
        if not self.is_section:
            return self.FORUM_FOLDER
        return self.folder.strip().strip("/") or self.DEFAULT_FOLDERS[(self.key, self.file_mode)]

    @property
    def in_place(self):
        return self.is_section and self.file_mode == self.IN_PLACE

    # Validation and saving ----------------------------------------------------

    def clean(self):
        if not self.is_section:
            return
        folder = self.effective_folder
        if not FOLDER_RE.match(folder):
            raise ValidationError({"folder": "Use one folder name: letters, numbers, dots, dashes and underscores."})
        if folder in _upload_folders():
            raise ValidationError({"folder": f"The forum already keeps its own uploads in \"{folder}\". Pick another name."})
        if folder == self.FORUM_FOLDER and (self.key != self.GALLERY or self.in_place):
            raise ValidationError({"folder": f"\"{folder}\" holds the forum's own IPB files. Pick another name."})
        for other in Addon.objects.filter(key__in=self.SECTIONS).exclude(key=self.key):
            if other.effective_folder == folder:
                raise ValidationError({"folder": f"The {other} already uses \"{folder}\". Pick another name."})
        if self.in_place and not self.ipb_folder.strip():
            raise ValidationError({"ipb_folder": "Give the path of IPB's folder, so the web server can serve it."})
        if self.ipb_folder.strip() and not self.ipb_folder.strip().startswith("/"):
            raise ValidationError({"ipb_folder": "Give the full path, starting with /."})
        if self.server_media_root.strip() and not self.server_media_root.strip().startswith("/"):
            raise ValidationError({"server_media_root": "Give the full path, starting with /."})

    def save(self, *args, **kwargs):
        if not self.is_section:
            return super().save(*args, **kwargs)
        new = self.effective_folder
        old = self.applied_folder or self.DEFAULT_FOLDERS[(self.key, self.COPY)]
        if self.pk and old != new:
            self.repoint(old, new)
        self.applied_folder = new
        super().save(*args, **kwargs)

    def file_fields(self):
        if self.key == self.PAGES:
            return apps.get_model("pages", "Page"), ()
        if self.key == self.GALLERY:
            return apps.get_model("gallery", "Image"), ("file", "thumbnail")
        return apps.get_model("downloads", "Item"), ("upload", "thumbnail")

    def repoint(self, old, new):
        """Point imported files at another folder. Files themselves aren't moved."""
        model, fields = self.file_fields()
        for field in fields:
            model.objects.filter(ipb_id__isnull=False, **{f"{field}__startswith": f"{old}/"}).update(**{
                field: Concat(Value(f"{new}/"), Substr(field, len(old) + 2), output_field=CharField())
            })

    def imported_count(self):
        model, _ = self.file_fields()
        return model.objects.filter(ipb_id__isnull=False).count()


def _upload_folders():
    """Top-level media folders that models upload new files into (e.g. "gallery")."""
    folders = set()
    for model in apps.get_models():
        for field in model._meta.get_fields():
            upload_to = getattr(field, "upload_to", None)
            if isinstance(upload_to, str) and upload_to:
                folders.add(upload_to.split("/", 1)[0])
    return folders


class ImportRun(models.Model):
    """An IPB import started from the admin, with its output."""

    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    STATUSES = [(RUNNING, "Running"), (DONE, "Finished"), (FAILED, "Failed")]

    steps = models.CharField(max_length=255)
    status = models.CharField(max_length=10, choices=STATUSES, default=RUNNING)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    pid = models.PositiveIntegerField(null=True, blank=True)
    log = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "IPB import"
        verbose_name_plural = "IPB imports"

    def __str__(self):
        return f"Import of {self.steps} ({self.started_at:%Y-%m-%d %H:%M})"

    @property
    def log_path(self):
        return os.path.join(settings.IMPORT_LOG_DIR, f"import-{self.pk}.log")

    def current_log(self):
        """The saved log, or while running, what the import has written so far."""
        if self.status != self.RUNNING:
            return self.log
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return self.log
