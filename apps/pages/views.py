from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static

from . import motd
from .models import Favicon, Page


def home(request):
    page = Page.objects.filter(is_home=True).first()
    if page is None:
        # No welcome page yet: go straight to the forum.
        return redirect("forums:index")
    return render(request, "pages/page.html", {"page": page})


def page(request, slug):
    page = get_object_or_404(Page, slug=slug)
    if page.is_home:
        return redirect("pages:home")
    return render(request, "pages/page.html", {"page": page})


def motd_another(request):
    """Another message-of-the-day quote, for the block's refresh button."""
    if not motd.can_refresh(request.user):
        raise PermissionDenied
    current = request.GET.get("not")
    quote = motd.another_quote(request.user, int(current) if current and current.isdigit() else None)
    if quote is None:
        return HttpResponse(status=204)
    return render(request, "pages/_motd.html", {"quote": quote, "can_refresh": True})


def favicon(request):
    """/favicon.ico, which browsers ask for on their own: send them to the chosen icon."""
    icon = Favicon.objects.filter(is_active=True).first()
    return redirect(icon.url if icon else static("img/favicon.svg"))
