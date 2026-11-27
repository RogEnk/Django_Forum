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
        return reverse("gallery:category", args=[self.pk, self.slug])


class CategoryPermission(models.Model):
    """What one member group may do in one gallery category. No row means no access."""

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="permissions")
    group = models.ForeignKey("accounts.MemberGroup", on_delete=models.CASCADE, related_name="gallery_permissions")
    can_view = models.BooleanField(default=True, help_text="See the category and its images.")
    can_upload = models.BooleanField(default=False)
    can_comment = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["category", "group"], name="unique_gallery_category_group")]


class Album(models.Model):
    PUBLIC, PRIVATE = "public", "private"
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="albums")
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="gallery_albums")
    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    visibility = models.CharField(
        max_length=10, choices=[(PUBLIC, "Everyone who can see the category"), (PRIVATE, "Only the owner")],
        default=PUBLIC,
    )
    created_at = models.DateTimeField(default=timezone.now)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:255] or "album"
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("gallery:album", args=[self.pk, self.slug])


class Image(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="images")
    album = models.ForeignKey(Album, null=True, blank=True, on_delete=models.CASCADE, related_name="images")
    uploader = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name="gallery_images")
    uploader_name = models.CharField(max_length=255, blank=True)
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, blank=True, allow_unicode=True)
    description = models.TextField(blank=True)
    file = models.FileField(upload_to="gallery/%Y/%m/", max_length=500)
    thumbnail = models.FileField(upload_to="gallery/thumbs/%Y/%m/", blank=True, max_length=500)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    view_count = models.PositiveIntegerField(default=0)
    is_hidden = models.BooleanField(default=False)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title)[:255] or "image"
        if self.uploader and not self.uploader_name:
            self.uploader_name = self.uploader.username
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("gallery:image", args=[self.pk, self.slug])

    @property
    def thumb_url(self):
        return (self.thumbnail or self.file).url if (self.thumbnail or self.file) else ""


class Comment(models.Model):
    image = models.ForeignKey(Image, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="gallery_comments")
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
