from django.core.validators import FileExtensionValidator
from django.db import models
from django.urls import reverse


class Page(models.Model):
    """A page of the website outside the forum, such as the welcome page."""

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=100, unique=True)
    content = models.TextField(blank=True, help_text="Shown below the title.")
    is_home = models.BooleanField(
        default=False, help_text="Show this page at the site root. Only one page can be home."
    )
    show_in_nav = models.BooleanField(default=False, help_text="Link to it in the site header.")
    sort_order = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["sort_order", "title"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_home:
            Page.objects.exclude(pk=self.pk).filter(is_home=True).update(is_home=False)

    def get_absolute_url(self):
        return reverse("pages:home") if self.is_home else reverse("pages:page", args=[self.slug])


class Banner(models.Model):
    """A picture across the top of every page, in place of the site name or logo."""

    image = models.ImageField(upload_to="banners/", max_length=500)
    alt_text = models.CharField(
        max_length=255, blank=True, help_text="Describes the picture for screen readers."
    )
    link = models.CharField(
        max_length=500, blank=True, help_text="Where a click goes. Leave empty for the home page."
    )
    is_active = models.BooleanField(
        default=True, help_text="Show this banner. Only one banner is shown at a time."
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_active", "-updated_at"]

    def __str__(self):
        return self.alt_text or self.image.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            Banner.objects.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)


class SidebarBlock(models.Model):
    """A box in the front page's right-hand column, such as a voice-server viewer or a Discord widget."""

    HTML = "html"
    BIRTHDAYS_TODAY = "birthdays_today"
    BIRTHDAYS_MONTH = "birthdays_month"
    UPCOMING_EVENTS = "upcoming_events"
    MOTD = "motd"
    KINDS = [
        (HTML, "Your own HTML"),
        (BIRTHDAYS_TODAY, "Birthdays today"),
        (BIRTHDAYS_MONTH, "Birthdays this month"),
        (UPCOMING_EVENTS, "Upcoming events"),
        (MOTD, "Message of the day"),
    ]

    title = models.CharField(max_length=100)
    kind = models.CharField(
        max_length=30, choices=KINDS, default=HTML,
        help_text="What the block shows. Only \"Your own HTML\" uses the HTML box.",
    )
    html = models.TextField(
        "HTML", blank=True,
        help_text="Shown as written, so it can hold iframes and scripts. Only paste code you trust.",
    )
    height = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Height in pixels for the content. Needed for iframes sized at 100%. Empty: fit the content.",
    )
    position = models.PositiveIntegerField(default=0, help_text="Lower numbers show first.")
    is_active = models.BooleanField(default=True, help_text="Show this block.")
    groups = models.ManyToManyField(
        "accounts.MemberGroup", blank=True, related_name="sidebar_blocks",
        help_text="Only members of these groups see the block. None selected: everyone, guests included. "
                  "Pick the Guests group to show it to visitors who aren't signed in.",
    )

    class Meta:
        ordering = ["position", "title"]

    @classmethod
    def visible_to(cls, user):
        """Active blocks this visitor may see. Admins see them all."""
        from apps.forums.permissions import groups_for, is_unrestricted

        blocks = cls.objects.filter(is_active=True)
        if is_unrestricted(user):
            return blocks
        groups = [g.pk for g in groups_for(user)]
        return blocks.filter(models.Q(groups__isnull=True) | models.Q(groups__in=groups)).distinct()

    def __str__(self):
        return self.title

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.kind == self.HTML and not self.html.strip():
            raise ValidationError({"html": "Paste the HTML to show, or pick another kind of block."})


class MotdQuote(models.Model):
    """A funny line from the forum, shown as the message of the day."""

    text = models.TextField(help_text="What's shown. Keep it short: a line or two reads best.")
    author_name = models.CharField(max_length=255, blank=True, help_text="Shown under the quote.")
    post = models.OneToOneField(
        "forums.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="motd_quote",
        help_text="The post it came from. The quote links to it, and only shows to people who can read it.",
    )
    laughs = models.PositiveIntegerField(default=0, help_text="Laugh reactions on the post in IPB.")
    is_active = models.BooleanField(default=True, help_text="Include it in the daily rotation.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-laughs", "-created_at"]
        verbose_name = "message of the day"
        verbose_name_plural = "messages of the day"

    def __str__(self):
        return self.text[:60]


class Favicon(models.Model):
    """The small icon browsers show in the tab and bookmarks."""

    icon = models.FileField(
        upload_to="favicons/", max_length=500,
        validators=[FileExtensionValidator(["ico", "png", "svg", "gif", "jpg", "jpeg", "webp"])],
        help_text="A .ico, .png or .svg file. Square images of 32x32 pixels or more work best.",
    )
    is_active = models.BooleanField(
        default=True, help_text="Use this icon. Only one icon is used at a time."
    )
    updated_at = models.DateTimeField(auto_now=True)

    TYPES = {
        "ico": "image/x-icon", "png": "image/png", "svg": "image/svg+xml", "gif": "image/gif",
        "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
    }

    class Meta:
        ordering = ["-is_active", "-updated_at"]

    def __str__(self):
        return self.icon.name.rsplit("/", 1)[-1]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            Favicon.objects.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)

    @property
    def content_type(self):
        return self.TYPES.get(self.icon.name.rsplit(".", 1)[-1].lower(), "image/x-icon")

    @property
    def url(self):
        """The file's address, changed on each save so browsers drop a cached old icon."""
        return f"{self.icon.url}?v={int(self.updated_at.timestamp())}"
