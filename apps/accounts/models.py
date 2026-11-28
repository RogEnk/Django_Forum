from django.contrib.auth.models import AbstractUser
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class MemberGroup(models.Model):
    """A forum member group, such as Members, Moderators or Administrators.

    Forum access is granted per group (see ``forums.ForumPermission``). Every
    member has one primary group and any number of secondary groups, as in IPB.
    """

    name = models.CharField(max_length=100, unique=True)
    # Optional HTML around the member's name, e.g. a colour for staff groups.
    name_prefix = models.CharField(max_length=255, blank=True)
    name_suffix = models.CharField(max_length=255, blank=True)
    is_guest_group = models.BooleanField(
        default=False, help_text="Permissions used for visitors who are not logged in."
    )
    is_default = models.BooleanField(
        default=False, help_text="New members who register join this group."
    )
    is_moderator = models.BooleanField(default=False)
    is_admin = models.BooleanField(default=False)
    can_use_messages = models.BooleanField(default=True)
    can_use_chat = models.BooleanField(default=True)
    can_post_events = models.BooleanField(
        default=False, help_text="May add events to the calendar. Moderators and admins always can."
    )
    can_refresh_motd = models.BooleanField(
        "can refresh MOTD", default=False,
        help_text="Sees a button on the message of the day to show another quote. Admins always can.",
    )
    sort_order = models.PositiveIntegerField(default=0)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name

    @classmethod
    def guest_group(cls):
        return cls.objects.filter(is_guest_group=True).first()

    @classmethod
    def default_group(cls):
        return cls.objects.filter(is_default=True).first()


class User(AbstractUser):
    """A forum member. ``username`` is the display name shown on posts."""

    email = models.EmailField(blank=True)
    primary_group = models.ForeignKey(
        MemberGroup,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="primary_members",
    )
    secondary_groups = models.ManyToManyField(
        MemberGroup, blank=True, related_name="secondary_members"
    )
    title = models.CharField(max_length=255, blank=True)
    signature = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, max_length=500)
    post_count = models.PositiveIntegerField(default=0)
    last_activity = models.DateTimeField(null=True, blank=True)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)
    # Birthday parts, as in IPB: the year is optional and only used for the age.
    birthday_day = models.PositiveSmallIntegerField(null=True, blank=True)
    birthday_month = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    birthday_year = models.PositiveSmallIntegerField(null=True, blank=True)
    theme = models.CharField(max_length=20, blank=True, default="", help_text="The site's look for this member.")
    reactions_seen_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="Reactions to their posts after this still pop up on their next visit.",
    )
    # Private messages ---------------------------------------------------
    MESSAGE_EMAILS = [
        ("immediate", "Immediately"),
        ("daily", "Daily digest"),
        ("weekly", "Weekly digest"),
        ("off", "Never"),
    ]
    message_emails = models.CharField(
        max_length=10, choices=MESSAGE_EMAILS, default="immediate",
        help_text="How new private messages are emailed to this member.",
    )
    message_digest_sent_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="Messages up to this time have been in a digest.",
    )
    messages_seen_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="New messages after this still pop up on their next visit.",
    )
    page_in_view_at = models.DateTimeField(
        null=True, blank=True, editable=False,
        help_text="Last time one of their open pages was in view, so a live pop-up reaches them.",
    )

    def __str__(self):
        return self.username

    def age_on(self, day):
        """Age reached on ``day``, or None when the birth year isn't known."""
        if not self.birthday_year:
            return None
        before = (day.month, day.day) < (self.birthday_month or 0, self.birthday_day or 0)
        return day.year - self.birthday_year - before

    def member_groups(self):
        """All groups this member belongs to, primary first."""
        groups = list(self.secondary_groups.all())
        if self.primary_group_id:
            groups = [self.primary_group] + [g for g in groups if g.pk != self.primary_group_id]
        return groups

    def in_any_group(self, **flags):
        return any(all(getattr(g, k) == v for k, v in flags.items()) for g in self.member_groups())

    @property
    def is_forum_moderator(self):
        return self.is_superuser or self.in_any_group(is_moderator=True) or self.in_any_group(
            is_admin=True
        )

    @property
    def slug(self):
        return slugify(self.username) or "member"

    def get_absolute_url(self):
        return reverse("accounts:profile", args=[self.pk, self.slug])

    @property
    def can_use_messages(self):
        return self.is_superuser or self.in_any_group(can_use_messages=True)

    def touch(self):
        self.last_activity = timezone.now()
        self.save(update_fields=["last_activity"])
