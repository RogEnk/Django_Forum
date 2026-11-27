from django.conf import settings

from .models import Banner, Page


def nav_pages(request):
    from apps.accounts.themes import CHOICES, THEMES, current_theme

    theme = current_theme(request)
    return {
        "THEME": theme,
        "THEME_FONTS": THEMES[theme]["fonts"],
        "THEME_CHOICES": CHOICES,
        "nav_pages": lambda: list(Page.objects.filter(show_in_nav=True)),
        "SITE_NAME": settings.SITE_NAME,
        "SITE_LOGO": _logo_url(settings.SITE_LOGO),
        "site_banner": lambda: Banner.objects.filter(is_active=True).first(),
    }


def _logo_url(value):
    if not value or value.startswith(("http://", "https://", "/")):
        return value
    return settings.MEDIA_URL + value
