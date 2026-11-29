import re
import zoneinfo
from urllib.parse import quote, urlsplit

from django import forms
from django.conf import settings
from django.contrib.auth import password_validation

from apps.accounts.models import User


class CodeForm(forms.Form):
    code = forms.CharField(label="Setup code", strip=True,
                           widget=forms.TextInput(attrs={"autocomplete": "off", "autofocus": True,
                                                         "spellcheck": "false"}))


def locked(name):
    """True when the server itself sets ``name``, so the wizard leaves it alone."""
    return name in settings.SERVER_ENV


class SettingsForm(forms.Form):
    """The settings that have to be in place before the forum can start."""

    site_addresses = forms.CharField(
        label="Site address", widget=forms.Textarea(attrs={"rows": 2}),
        help_text="The address people use, such as https://example.com. Put each extra name "
                  "(such as https://www.example.com) on its own line.",
    )
    url_prefix = forms.CharField(
        label="Forum path", required=False, max_length=100,
        help_text="Where the forum lives on the site: forums for https://example.com/forums/, "
                  "or empty for the site root.",
    )
    db_host = forms.CharField(label="Host", initial="localhost", required=False)
    db_port = forms.IntegerField(label="Port", initial=5432, required=False, min_value=1, max_value=65535)
    db_name = forms.CharField(label="Database name", required=False)
    db_user = forms.CharField(label="User", required=False)
    db_password = forms.CharField(label="Password", required=False, strip=False,
                                  widget=forms.PasswordInput(render_value=True))
    redis_url = forms.CharField(
        label="Redis address", required=False,
        help_text="Optional, such as redis://localhost:6379/0. Without it the chatbox and pop-ups "
                  "only work while the forum runs as a single process.",
    )
    mail_host = forms.CharField(label="Mail server", required=False,
                                help_text="Optional for now, but members can't sign up or reset "
                                          "passwords until mail works.")
    mail_port = forms.IntegerField(label="Port", initial=587, required=False, min_value=1, max_value=65535)
    mail_security = forms.ChoiceField(
        label="Security", initial="starttls",
        choices=[("starttls", "STARTTLS (usually port 587)"), ("ssl", "SSL/TLS (usually port 465)"),
                 ("none", "None (only for a server on this machine)")],
    )
    mail_user = forms.CharField(label="Username", required=False)
    mail_password = forms.CharField(label="Password", required=False, strip=False,
                                    widget=forms.PasswordInput(render_value=True))

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.locked = {name for name in ("ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS", "URL_PREFIX",
                                         "DATABASE_URL", "REDIS_URL", "EMAIL_URL") if locked(name)}
        if request is not None and not self.is_bound:
            self.initial["site_addresses"] = f"{request.scheme}://{request.get_host()}"
        self.initial.setdefault("url_prefix", settings.URL_PREFIX.strip("/"))
        if {"ALLOWED_HOSTS", "CSRF_TRUSTED_ORIGINS"} <= self.locked:
            self.fields["site_addresses"].required = False

    def section_locked(self, name):
        return name in self.locked

    # -- cleaning ---------------------------------------------------------

    def clean_site_addresses(self):
        origins = []
        for line in re.split(r"[\s,]+", self.cleaned_data.get("site_addresses") or ""):
            if not line:
                continue
            parts = urlsplit(line if "://" in line else f"https://{line}")
            if parts.scheme not in ("http", "https") or not parts.hostname:
                raise forms.ValidationError(f"{line} isn't a web address.")
            if parts.path not in ("", "/") or parts.query:
                raise forms.ValidationError(f"Just the address, without a path: {parts.scheme}://{parts.netloc}")
            origins.append(f"{parts.scheme}://{parts.netloc.lower()}")
        if not origins and self.fields["site_addresses"].required:
            raise forms.ValidationError("Enter the site's address.")
        return list(dict.fromkeys(origins))

    def clean_url_prefix(self):
        prefix = (self.cleaned_data.get("url_prefix") or "").strip().strip("/")
        if prefix and not re.fullmatch(r"[A-Za-z0-9_.~-]+(/[A-Za-z0-9_.~-]+)*", prefix):
            raise forms.ValidationError("Use letters, numbers, - and _ only, such as forums.")
        return prefix

    def clean(self):
        data = super().clean()
        if "DATABASE_URL" not in self.locked:
            for name in ("db_host", "db_name", "db_user"):
                if not data.get(name):
                    self.add_error(name, "Needed for the database.")
        if "EMAIL_URL" not in self.locked and data.get("mail_host") and not data.get("mail_port"):
            self.add_error("mail_port", "Needed for the mail server.")
        return data

    # -- what gets written -------------------------------------------------

    def database_url(self):
        d = self.cleaned_data
        return (f"postgres://{quote(d['db_user'], safe='')}:{quote(d['db_password'] or '', safe='')}"
                f"@{d['db_host']}:{d['db_port'] or 5432}/{quote(d['db_name'], safe='')}")

    def email_url(self):
        d = self.cleaned_data
        if not d.get("mail_host"):
            return ""
        scheme = {"starttls": "smtp+tls", "ssl": "smtp+ssl"}.get(d["mail_security"], "smtp")
        login = ""
        if d.get("mail_user"):
            login = f"{quote(d['mail_user'], safe='')}:{quote(d.get('mail_password') or '', safe='')}@"
        return f"{scheme}://{login}{d['mail_host']}:{d['mail_port']}"

    def values(self):
        """Settings to write, as .env names and values (only the ones the server doesn't set)."""
        d = self.cleaned_data
        out = {}
        if d.get("site_addresses"):
            if "ALLOWED_HOSTS" not in self.locked:
                out["ALLOWED_HOSTS"] = ",".join(dict.fromkeys(urlsplit(o).hostname for o in d["site_addresses"]))
            if "CSRF_TRUSTED_ORIGINS" not in self.locked:
                out["CSRF_TRUSTED_ORIGINS"] = ",".join(d["site_addresses"])
        if "URL_PREFIX" not in self.locked:
            out["URL_PREFIX"] = d.get("url_prefix", "")
        if "DATABASE_URL" not in self.locked:
            out["DATABASE_URL"] = self.database_url()
        if "REDIS_URL" not in self.locked and d.get("redis_url"):
            out["REDIS_URL"] = d["redis_url"].strip()
        if "EMAIL_URL" not in self.locked and self.email_url():
            out["EMAIL_URL"] = self.email_url()
        return out

    def new_prefix(self):
        prefix = settings.URL_PREFIX.strip("/") if "URL_PREFIX" in self.locked else self.cleaned_data.get("url_prefix", "")
        return f"/{prefix}/" if prefix else "/"


def time_zone_choices():
    return sorted(zoneinfo.available_timezones() - {"localtime", "Factory"})


class AdminForm(forms.Form):
    """The forum's name and its first admin account."""

    site_name = forms.CharField(label="Forum name", max_length=100,
                                help_text="Shown in the header, page titles and emails. You can change it later.")
    time_zone = forms.CharField(label="Time zone", max_length=64, initial="UTC",
                                widget=forms.TextInput(attrs={"list": "time-zones", "autocomplete": "off"}))
    from_email = forms.CharField(
        label="Emails come from", max_length=254, required=False,
        help_text="Such as My Forum <noreply@example.com>. Most mail servers only accept their own mailbox here.",
    )
    username = forms.CharField(label="Your name on the forum", max_length=150)
    email = forms.EmailField(label="Your email")
    password1 = forms.CharField(label="Password", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Password again", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_time_zone(self):
        value = self.cleaned_data["time_zone"].strip()
        if value not in zoneinfo.available_timezones():
            raise forms.ValidationError("Pick a time zone from the list, such as Europe/London.")
        return value

    def clean_username(self):
        name = self.cleaned_data["username"].strip()
        User.username_validator(name)
        if User.objects.filter(username__iexact=name).exists():
            raise forms.ValidationError("That name is already taken.")
        return name

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        elif p1:
            try:
                password_validation.validate_password(p1, User(username=data.get("username", ""), email=data.get("email", "")))
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return data
