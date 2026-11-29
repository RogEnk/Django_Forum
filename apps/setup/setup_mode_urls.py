"""URLs in setup mode: only the wizard. Every other address leads to it."""

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import include, path, re_path


def healthz(request):
    return HttpResponse("setup", content_type="text/plain")


def to_wizard(request, rest=""):
    return redirect("setup:start")


urlpatterns = [
    path("healthz", healthz),
    path(f"{settings.URL_PREFIX}setup/", include("apps.setup.urls")),
    re_path(r"^(?P<rest>.*)$", to_wizard),
]
