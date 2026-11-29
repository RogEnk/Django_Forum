from django import forms

from .models import ReportEntry


class ReportForm(forms.Form):
    reason = forms.ChoiceField(choices=ReportEntry.REASONS, widget=forms.RadioSelect, initial=ReportEntry.ABUSE)
    text = forms.CharField(
        label="Anything moderators should know?", required=False, max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
