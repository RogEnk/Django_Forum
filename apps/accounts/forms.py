from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db.models import Q

from apps.forums.templatetags.forum_tags import sanitize

from . import spam
from .models import User

SPAM_MESSAGE = "Sorry, this sign-up looks like spam. If that's wrong, please contact the forum staff."


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    # Bot traps: a field people never see (bots fill it in), and when the form was shown.
    website = forms.CharField(required=False, label="Leave this empty",
                              widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}))
    started = forms.CharField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = User
        fields = ("username", "email")

    def __init__(self, *args, ip=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.ip = ip
        if not self.is_bound:
            self.initial["started"] = spam.form_token()

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("website") or spam.filled_too_fast(cleaned.get("started")):
            raise forms.ValidationError(SPAM_MESSAGE, code="bot")
        email = cleaned.get("email")
        if email and not self.errors:
            hit = spam.stopforumspam_hit(email, self.ip)
            if hit:
                raise forms.ValidationError(SPAM_MESSAGE, code=f"stopforumspam_{hit}")
        return cleaned

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("That name is already taken.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"]
        if spam.is_blocked_domain(email):
            raise forms.ValidationError("Please use a permanent email address, not a throwaway one.")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with that email already exists.")
        return email


class LoginForm(AuthenticationForm):
    """Says so when the account is waiting for its email to be confirmed."""

    def clean(self):
        try:
            return super().clean()
        except forms.ValidationError:
            name, password = self.cleaned_data.get("username"), self.cleaned_data.get("password")
            if name and password:
                waiting = User.objects.filter(
                    Q(username__iexact=name) | Q(email__iexact=name), is_active=False, last_login__isnull=True
                ).first()
                if waiting is not None and waiting.check_password(password):
                    raise forms.ValidationError(
                        "Please confirm your email address first: click the link we emailed you. "
                        "Need a new one? Use \"Resend confirmation email\" below.",
                        code="unconfirmed",
                    ) from None
            raise


class ResendConfirmationForm(forms.Form):
    email = forms.EmailField()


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
        fields = ("email", "title", "avatar", "about_me", "signature", "birthday_day", "birthday_month", "birthday_year",
                  "gender", "theme", "show_supporter_badge")
        widgets = {
            "about_me": forms.Textarea(attrs={"rows": 6, "class": "rich-text"}),
            "signature": forms.Textarea(attrs={"rows": 4, "class": "rich-text"}),
        }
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

    def clean_about_me(self):
        return sanitize(self.cleaned_data["about_me"])


class DeleteAccountForm(forms.Form):
    """Confirms a member really means to delete their account: their password, or their name if they have none."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user.has_usable_password():
            self.fields["password"] = forms.CharField(
                label="Your password", strip=False,
                widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
            )
        else:
            self.fields["confirm_name"] = forms.CharField(
                label=f'Type your member name, "{user.username}", to confirm',
            )

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("That isn't your password.")
        return password

    def clean_confirm_name(self):
        name = self.cleaned_data["confirm_name"].strip()
        if name.casefold() != self.user.username.casefold():
            raise forms.ValidationError("That isn't your member name.")
        return name
