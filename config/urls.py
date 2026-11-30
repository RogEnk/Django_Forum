from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.db import connection
from django.http import HttpResponse
from django.urls import include, path

from apps.pages.views import favicon

admin.site.site_header = "Djangora administration"
admin.site.site_title = "Djangora site admin"
admin.site.index_title = "Site administration"


def healthz(request):
    """Used by the container health check: is Django up and the database reachable?"""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return HttpResponse("ok", content_type="text/plain")


def build_urlpatterns(prefix):
    site_urls = [
        path("admin/", admin.site.urls),
        path("messages/", include("apps.messaging.urls")),
        path("notifications/", include("apps.notifications.urls")),
        path("gallery/", include("apps.gallery.urls")),
        path("files/", include("apps.downloads.urls")),
        path("calendar/", include("apps.events.urls")),
        path("donations/", include("apps.donations.urls")),
        path("reports/", include("apps.reports.urls")),
        path("daily/", include("apps.daily.urls")),
        path("", include("apps.accounts.urls")),
        path("", include("apps.polls.urls")),
        path("", include("apps.forums.urls")),
    ]
    if settings.SETUP_STAGE == "admin":
        site_urls.insert(0, path("setup/", include("apps.setup.urls")))
    if prefix:
        # Production layout: welcome page at the site root, forum under /forums/.
        return [
            path("healthz", healthz),
            path("favicon.ico", favicon),
            path(prefix, include(site_urls)),
            path("", include("apps.pages.urls")),
        ]
    # Forum at the root (local development and tests); pages under /pages/.
    return [
        path("healthz", healthz),
        path("favicon.ico", favicon),
        path("pages/", include("apps.pages.urls")),
        *site_urls,
    ]


urlpatterns = build_urlpatterns(settings.URL_PREFIX)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
