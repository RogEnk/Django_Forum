from django.conf import settings
from django.shortcuts import redirect

from . import state


class SetupPendingMiddleware:
    """During the wizard's second step, every page leads to it until the first admin exists.

    It also creates the forum's tables first when nothing else did, so it
    sits at the top of the middleware list.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.migrated = False
        prefix = f"/{settings.URL_PREFIX}"
        self.allowed = (f"{prefix}setup/", settings.STATIC_URL, settings.MEDIA_URL, "/healthz", "/favicon.ico")

    def __call__(self, request):
        if not state.finished:
            if not self.migrated:
                from .views import migrate_if_needed

                migrate_if_needed()
                self.migrated = True
            if not request.path.startswith(self.allowed):
                return redirect("setup:start")
        return self.get_response(request)
