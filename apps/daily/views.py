from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import render

from apps.pages import motd

from . import services
from .models import KINDS


def another(request, kind):
    """Another quote or joke, for the sidebar block's ↻ button (same groups as the MOTD's)."""
    if kind not in dict(KINDS):
        raise Http404
    if not motd.can_refresh(request.user):
        raise PermissionDenied
    current = request.GET.get("not")
    item = services.another(kind, int(current) if current and current.isdigit() else None)
    if item is None:
        return HttpResponse(status=204)
    return render(request, "daily/_item.html", {"item": item, "can_refresh": True})
