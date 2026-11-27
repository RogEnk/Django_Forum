from django import forms
from django.contrib.auth.forms import UserCreationForm

from apps.forums.templatetags.forum_tags import sanitize

from .models import User


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("username", "email")

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That name is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"]
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with that email already exists.")
        return email


from .themes import CHOICES as THEME_CHOICES  # noqa: E402

MONTH_CHOICES = [("", "Month")] + [
    (n, name) for n, name in enumerate(
        ["January", "February", "March", "April", "May", "June", "July", "August",
         "September", "October", "November", "December"], 1)
]


class ProfileForm(forms.ModelForm):
    birthday_day = forms.TypedChoiceField(
        label="Birthday", required=False, coerce=int, empty_value=None,
        choices=[("", "Day")] + [(d, d) for d in range(1, 32)],
    )
    birthday_month = forms.TypedChoiceField(
        label="Birthday month", required=False, coerce=int, empty_value=None, choices=MONTH_CHOICES,
    )
    birthday_year = forms.IntegerField(
        label="Birth year", required=False, min_value=1900, max_value=2100,
        help_text="Optional. Only used to show your age on your birthday.",
    )

    theme = forms.ChoiceField(label="Site theme", required=False, choices=THEME_CHOICES)

    class Meta:
        model = User
        fields = ("email", "title", "avatar", "signature", "birthday_day", "birthday_month", "birthday_year",
                  "theme")
        widgets = {"signature": forms.Textarea(attrs={"rows": 4, "class": "rich-text"})}
        help_texts = {"title": "Shown under your name on your posts."}

    def clean(self):
        data = super().clean()
        day, month = data.get("birthday_day"), data.get("birthday_month")
        if bool(day) != bool(month):
            raise forms.ValidationError("Choose both the day and the month of your birthday, or neither.")
        if day and month:
            import calendar

            if day > calendar.monthrange(2000, month)[1]:  # 2000 is a leap year, so 29 Feb is allowed
                self.add_error("birthday_day", "That month doesn't have that many days.")
        elif data.get("birthday_year"):
            data["birthday_year"] = None
        return data

    def clean_signature(self):
        return sanitize(self.cleaned_data["signature"])
