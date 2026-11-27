import datetime

from django import forms
from django.utils import timezone

from apps.forums.templatetags.forum_tags import sanitize

from .models import Event


class EventForm(forms.ModelForm):
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    start_time = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}),
                                 help_text="Leave empty for an all-day event.")
    end_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}),
                               help_text="Optional, for events over several days.")
    end_time = forms.TimeField(required=False, widget=forms.TimeInput(attrs={"type": "time"}))

    class Meta:
        model = Event
        fields = ("title", "description", "repeats_yearly")
        widgets = {"description": forms.Textarea(attrs={"rows": 6, "class": "rich-text"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(["title", "start_date", "start_time", "end_date", "end_time", "description", "repeats_yearly"])
        event = self.instance
        if event.pk:
            start, end = event.local_start(), event.local_end()
            self.initial.update(start_date=start.date(), start_time=None if event.all_day else start.time())
            if end:
                self.initial.update(end_date=end.date(), end_time=None if event.all_day else end.time())

    def clean_description(self):
        return sanitize(self.cleaned_data["description"])

    def clean(self):
        data = super().clean()
        start_date, start_time = data.get("start_date"), data.get("start_time")
        end_date, end_time = data.get("end_date"), data.get("end_time")
        if not start_date:
            return data
        all_day = start_time is None
        make = lambda d, t: timezone.make_aware(datetime.datetime.combine(d, t or datetime.time.min))  # noqa: E731
        self.instance.all_day = all_day
        self.instance.start = make(start_date, start_time)
        if end_date or end_time:
            end = make(end_date or start_date, end_time if not all_day else None)
            if end < self.instance.start:
                self.add_error("end_date", "The end can't be before the start.")
            self.instance.end = end
        else:
            self.instance.end = None
        return data
