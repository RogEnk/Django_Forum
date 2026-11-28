from django.http import Http404

from .models import Addon

SECTIONS = {"gallery": Addon.GALLERY, "downloads": Addon.DOWNLOADS}


class AddonMiddleware:
    """Pages of an optional section that isn't installed are "not found"."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        key = SECTIONS.get(match.app_name) if match else None
        if key and not Addon.enabled(key):
            raise Http404("This section isn't installed.")
        return None
