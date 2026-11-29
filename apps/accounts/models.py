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
    can_view_members = models.BooleanField(
        "can see the member list", default=True,
        help_text="May open the Members page to browse and search members. Admins always can.",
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


class RankSet(models.Model):
    """A theme of ranks, such as Military or Peasant to Monarch. The site uses one at a time."""

    name = models.CharField(max_length=100, unique=True)
    is_active = models.BooleanField(
        "in use", default=False, help_text="The ranks members see. Choosing one stops using the others.",
    )
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "name"]
        verbose_name = "rank theme"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            RankSet.objects.exclude(pk=self.pk).filter(is_active=True).update(is_active=False)


class Rank(models.Model):
    """A member rank earned by post count, such as Sergeant or Captain.

    Members get the highest rank of the theme in use that their post count
    reaches, unless an admin picks one for them (``User.rank_override``).
    """

    INSIGNIA = [
        ("", "None"),
        ("wings", "Pilot wings"),
        ("chevron-1", "One chevron"),
        ("chevron-2", "Two chevrons"),
        ("chevron-3", "Three chevrons"),
        ("chevron-3-rocker", "Three chevrons and a rocker"),
        ("bar-gold", "Gold bar"),
        ("bar-silver", "Silver bar"),
        ("bars-2", "Two silver bars"),
        ("oak-gold", "Gold oak leaf"),
        ("oak-silver", "Silver oak leaf"),
        ("eagle", "Eagle"),
        ("star-1", "One star"),
        ("star-2", "Two stars"),
        ("star-3", "Three stars"),
        ("star-4", "Four stars"),
    ]

    rank_set = models.ForeignKey(
        RankSet, on_delete=models.CASCADE, related_name="ranks", null=True, verbose_name="theme",
    )
    title = models.CharField(max_length=100)
    posts = models.PositiveIntegerField(help_text="Posts a member needs to reach this rank.")
    insignia = models.CharField(max_length=30, choices=INSIGNIA, blank=True)
    emoji = models.CharField(
        max_length=40, blank=True,
        help_text="Or a Noto Emoji picture by code point, e.g. 1f451 for a crown "
                  "(the files are in apps/chat/emoticons/noto/).",
    )
    title_female = models.CharField(
        max_length=100, blank=True, help_text="Shown instead to members who say they're female, e.g. Queen.",
    )
    title_male = models.CharField(
        max_length=100, blank=True, help_text="Shown instead to members who say they're male, e.g. King.",
    )
    image = models.ImageField(
        upload_to="ranks/", blank=True, max_length=500,
        help_text="Your own icon instead of the insignia. About 32 by 24 pixels looks best.",
    )

    class Meta:
        ordering = ["rank_set", "posts"]
        constraints = [models.UniqueConstraint(fields=["rank_set", "posts"], name="one_rank_per_post_count")]

    def __str__(self):
        return f"{self.title} ({self.rank_set})" if self.rank_set_id else self.title

    def title_for(self, gender):
        """The title for a member of ``gender`` ("female", "male" or ""): ``title`` is gender neutral."""
        return {"female": self.title_female, "male": self.title_male}.get(gender) or self.title

    @property
    def icon_url(self):
        if self.image:
            return self.image.url
        from django.templatetags.static import static

        if self.insignia:
            return static(f"img/ranks/{self.insignia}.svg")
        if self.emoji:
            return static(f"noto/{self.emoji}.png")
        return ""


class ReputationLevel(models.Model):
    """A step on the reputation bar under members' pictures.

    Reputation is the sum of the values of reactions to a member's posts
    (see ``forums.Reaction.value``). Levels above zero fill the bar green and
    the highest one turns it into a gold crown; levels below zero fill it red
    and the lowest one turns it blood red.
    """

    name = models.CharField(max_length=50)
    points = models.IntegerField(
        unique=True,
        help_text="Reputation needed: positive for good levels, negative (e.g. -15) for bad ones.",
    )

    class Meta:
        ordering = ["points"]

    def __str__(self):
        return f"{self.name} ({self.points:+d})"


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
    show_supporter_badge = models.BooleanField(
        default=False, help_text="Show your supporter badge on your profile and posts when eligible.",
    )
    about_me = models.TextField("About me", blank=True)
    avatar = models.ImageField(upload_to="avatars/", blank=True, max_length=500)
    post_count = models.PositiveIntegerField(default=0)
    GENDERS = [("", "Prefer not to say"), ("female", "Female"), ("male", "Male")]
    gender = models.CharField(
        max_length=10, choices=GENDERS, blank=True, default="",
        help_text="Only used to pick your rank's title, such as Queen or King. Not shown otherwise.",
    )
    rank_override = models.ForeignKey(
        Rank, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="rank", help_text="Leave empty to rank by post count.",
    )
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


class Passkey(models.Model):
    """A WebAuthn credential that signs its owner in without a password (see passkeys.py)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="passkeys")
    name = models.CharField(max_length=100, blank=True)
    # base64url, as browsers send it
    credential_id = models.CharField(max_length=1400, unique=True)
    public_key = models.BinaryField()
    sign_count = models.PositiveBigIntegerField(default=0)
    transports = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return self.name or f"Passkey {self.pk}"
