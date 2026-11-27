import datetime

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


class Event(models.Model):
    """A date on the community calendar, such as a game night or a meet-up."""

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    start = models.DateTimeField(db_index=True)
    end = models.DateTimeField(null=True, blank=True, help_text="Optional.")
    all_day = models.BooleanField(default=False)
    repeats_yearly = models.BooleanField(default=False, help_text="Show it on the same date every year.")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="events"
    )
    created_at = models.DateTimeField(default=timezone.now)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["start"]

    def __str__(self):
        return self.title

    @property
    def slug(self):
        return slugify(self.title) or "event"

    def get_absolute_url(self):
        return reverse("events:event", args=[self.pk, self.slug])

    def local_start(self):
        return timezone.localtime(self.start)

    def local_end(self):
        return timezone.localtime(self.end) if self.end else None

    def days(self):
        """Local dates the event covers (its first occurrence)."""
        first = self.local_start().date()
        last = self.local_end().date() if self.end else first
        if last < first:
            last = first
        return first, last

    def occurrences(self, first_day, last_day):
        """(start date, end date) of each time the event falls between the two dates."""
        start, end = self.days()
        if not self.repeats_yearly:
            if start <= last_day and end >= first_day:
                yield start, end
            return
        length = end - start
        for year in range(max(first_day.year - 1, start.year), last_day.year + 1):
            try:
                day = start.replace(year=year)
            except ValueError:  # 29 February in a non-leap year
                day = datetime.date(year, 3, 1)
            if day <= last_day and day + length >= first_day:
                yield day, day + length


def can_post_events(user):
    if not user.is_authenticated:
        return False
    return (
        user.is_superuser
        or user.in_any_group(is_admin=True)
        or user.in_any_group(is_moderator=True)
        or user.in_any_group(can_post_events=True)
    )


def can_edit_event(user, event):
    return user.is_authenticated and (user.is_forum_moderator or event.author_id == user.pk)
