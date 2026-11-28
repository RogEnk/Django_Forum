from pathlib import PurePosixPath

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Category(models.Model):
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="children")
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    approve_submissions = models.BooleanField(
        "new files need approval", default=True,
        help_text="Files added by members wait in the approval queue until a moderator approves them. "
                  "Files added by moderators and admins are shown straight away.",
    )
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["sort_order", "name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:255] or "category"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("downloads:category", args=[self.pk, self.slug])


class CategoryPermission(models.Model):
    """What one member group may do in one downloads category. No row means no access."""

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="permissions")
    group = models.ForeignKey("accounts.MemberGroup", on_delete=models.CASCADE,
                              related_name="download_permissions")
    can_view = models.BooleanField(default=True, help_text="See the category and its files.")
    can_download = models.BooleanField(default=True)
    can_submit = models.BooleanField(
        "can upload", default=False,
        help_text="Add new files. They wait for a moderator's approval if the category says so.",
    )
    can_comment = models.BooleanField(default=False)

    class Meta:
        verbose_name = "group permission"
        constraints = [models.UniqueConstraint(fields=["category", "group"], name="unique_downloads_category_group")]


class File(models.Model):
    """One entry in Downloads: a description plus one or more files, screenshots and links."""

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="files")
    submitter = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="download_files")
    submitter_name = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    version = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)
    download_count = models.PositiveIntegerField(default=0)
    view_count = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    is_approved = models.BooleanField(
        "approved", default=True, db_index=True,
        help_text="Off while the file waits in the approval queue. Only moderators and the member "
                  "who added it can see it until then.",
    )
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:255] or "file"
        if self.submitter and not self.submitter_name:
            self.submitter_name = self.submitter.username
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("downloads:file", args=[self.pk, self.slug])

    @property
    def screenshot(self):
        return next((i for i in self.items.all() if i.kind == Item.SCREENSHOT), None)


# New uploads go in their own folder, which the web server must not serve
# directly: the forum checks download permissions and sends them itself (see
# apps.downloads.sending). Screenshots stay where the web server serves them.
FILES_FOLDER = "downloads/files"


def item_upload_to(item, filename):
    folder = FILES_FOLDER if item.kind != Item.SCREENSHOT else "downloads"
    return timezone.now().strftime(f"{folder}/%Y/%m/") + filename


class Item(models.Model):
    """A downloadable file, a screenshot, or a link belonging to a File."""

    UPLOAD, SCREENSHOT, LINK = "upload", "screenshot", "link"
    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="items")
    kind = models.CharField(max_length=12, choices=[(UPLOAD, "File"), (SCREENSHOT, "Screenshot"), (LINK, "Link")],
                            default=UPLOAD)
    upload = models.FileField(upload_to=item_upload_to, blank=True, max_length=500)
    thumbnail = models.FileField(upload_to="downloads/thumbs/%Y/%m/", blank=True, max_length=500)
    url = models.URLField(max_length=1000, blank=True)
    name = models.CharField(max_length=255, blank=True)
    size = models.PositiveBigIntegerField(default=0)
    sort_order = models.PositiveIntegerField(default=0)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["sort_order", "pk"]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        if self.name:
            return self.name
        if self.upload:
            return PurePosixPath(self.upload.name).name
        return self.url

    @property
    def href(self):
        return self.upload.url if self.upload else self.url

    @property
    def thumb_url(self):
        f = self.thumbnail or self.upload
        return f.url if f else ""


class Comment(models.Model):
    file = models.ForeignKey(File, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="download_comments")
    author_name = models.CharField(max_length=255, blank=True)
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    is_hidden = models.BooleanField(default=False)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def save(self, *args, **kwargs):
        if self.author and not self.author_name:
            self.author_name = self.author.username
        super().save(*args, **kwargs)
