"""Birthdays and events for a range of days, shared by the calendar and the sidebar."""

import datetime

from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Event


def today():
    return timezone.localdate()


def birthdays_on(day):
    User = get_user_model()
    members = User.objects.filter(is_active=True, birthday_month=day.month, birthday_day=day.day)
    if day.month == 2 and day.day == 28 and not _is_leap(day.year):
        # Members born on 29 February celebrate on the 28th in other years.
        members = User.objects.filter(is_active=True, birthday_month=2, birthday_day__in=[28, 29])
    return list(members.order_by("username"))


def birthdays_in_month(year, month):
    """{day: [members]} for the month."""
    User = get_user_model()
    result = {}
    for member in User.objects.filter(is_active=True, birthday_month=month).order_by("birthday_day", "username"):
        day = member.birthday_day
        if month == 2 and day == 29 and not _is_leap(year):
            day = 28
        result.setdefault(day, []).append(member)
    return result


def events_between(first_day, last_day):
    """[(start date, end date, event)] for every event touching the range, in date order."""
    start = timezone.make_aware(datetime.datetime.combine(first_day, datetime.time.min))
    end = timezone.make_aware(datetime.datetime.combine(last_day, datetime.time.max))
    candidates = Event.objects.filter(start__lte=end).filter(
        repeats_yearly=True
    ) | Event.objects.filter(start__lte=end, end__gte=start) | Event.objects.filter(
        start__gte=start, start__lte=end
    )
    found = []
    for event in candidates.distinct().select_related("author"):
        for day_start, day_end in event.occurrences(first_day, last_day):
            found.append((day_start, day_end, event))
    found.sort(key=lambda item: (item[0], item[2].local_start().time(), item[2].title))
    return found


def upcoming_events(days=60, limit=5):
    first = today()
    return events_between(first, first + datetime.timedelta(days=days))[:limit]


def _is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
