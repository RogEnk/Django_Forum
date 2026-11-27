import calendar
import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from . import calendar_data
from .forms import EventForm
from .models import Event, can_edit_event, can_post_events


def month(request, year=None, month=None):
    today = calendar_data.today()
    year, month = year or today.year, month or today.month
    if not (1 <= month <= 12 and 1900 <= year <= 2200):
        raise Http404
    weeks = calendar.Calendar(firstweekday=6).monthdatescalendar(year, month)  # weeks start on Sunday
    first, last = weeks[0][0], weeks[-1][-1]
    by_day = {}
    for start, end, event in calendar_data.events_between(first, last):
        day = max(start, first)
        while day <= min(end, last):
            by_day.setdefault(day, []).append(event)
            day += datetime.timedelta(days=1)
    birthdays = calendar_data.birthdays_in_month(year, month)
    grid = [
        [
            {
                "date": day,
                "in_month": day.month == month,
                "is_today": day == today,
                "events": by_day.get(day, []),
                "birthdays": birthdays.get(day.day, []) if day.month == month else [],
            }
            for day in week
        ]
        for week in weeks
    ]
    previous = datetime.date(year, month, 1) - datetime.timedelta(days=1)
    following = datetime.date(year, month, 28) + datetime.timedelta(days=7)
    return render(request, "events/month.html", {
        "grid": grid,
        "month_start": datetime.date(year, month, 1),
        "previous": previous,
        "following": following,
        "weekdays": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        "can_post": can_post_events(request.user),
    })


def event_detail(request, pk, slug=None):
    event = get_object_or_404(Event.objects.select_related("author"), pk=pk)
    if slug != event.slug:
        return redirect(event, permanent=True)
    return render(request, "events/event.html", {
        "event": event,
        "can_edit": can_edit_event(request.user, event),
    })


@login_required
def new_event(request):
    if not can_post_events(request.user):
        raise PermissionDenied
    initial = {}
    if request.GET.get("date"):
        try:
            initial["start_date"] = datetime.date.fromisoformat(request.GET["date"])
        except ValueError:
            pass
    form = EventForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.author = request.user
        event.save()
        return redirect(event)
    return render(request, "events/form.html", {"form": form, "title": "New event"})


@login_required
def edit_event(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if not can_edit_event(request.user, event):
        raise PermissionDenied
    form = EventForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect(event)
    return render(request, "events/form.html", {"form": form, "title": "Edit event", "event": event})


@login_required
def delete_event(request, pk):
    event = get_object_or_404(Event, pk=pk)
    if request.method != "POST" or not can_edit_event(request.user, event):
        raise PermissionDenied
    when = event.local_start().date()
    event.delete()
    messages.success(request, "Event deleted.")
    return redirect("events:month", when.year, when.month)
