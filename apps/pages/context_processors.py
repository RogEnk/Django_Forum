from django.conf import settings
from django.utils.functional import cached_property

from . import site_settings

from .models import Banner, Favicon, Page


def nav_pages(request):
    from apps.accounts.themes import CHOICES, THEMES, current_theme

    theme = current_theme(request)
    site = site_settings.get()
    return {
        "THEME": theme,
        "THEME_FONTS": THEMES[theme]["fonts"],
        "THEME_CHOICES": CHOICES,
        "nav_pages": lambda: list(Page.objects.filter(show_in_nav=True)),
        "SITE_NAME": site.SITE_NAME,
        "SITE_LOGO": _logo_url(site.SITE_LOGO),
        "site_banner": lambda: Banner.objects.filter(is_active=True).first(),
        "site_favicon": lambda: Favicon.objects.filter(is_active=True).first(),
        "addons": Addons(),
        "SHOW_POWERED_BY": site.SHOW_POWERED_BY,
        "APP_VERSION": settings.APP_VERSION,
    }


class Addons:
    """Which optional sections are installed and have anything in them, for the menus.

    Checked on first use.
    """

    @cached_property
    def gallery(self):
        from apps.addons.models import Addon
        from apps.gallery.models import Category

        return Addon.enabled(Addon.GALLERY) and Category.objects.exists()

    @cached_property
    def downloads(self):
        from apps.addons.models import Addon
        from apps.downloads.models import Category

        return Addon.enabled(Addon.DOWNLOADS) and Category.objects.exists()


def _logo_url(value):
    if not value or value.startswith(("http://", "https://", "/")):
        return value
    return settings.MEDIA_URL + value
