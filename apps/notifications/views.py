from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from . import services
from .models import Notification

PER_PAGE = 30


@login_required
def notification_list(request):
    rows = Notification.objects.filter(user=request.user).select_related("actor")
    page = Paginator(rows, PER_PAGE).get_page(request.GET.get("page"))
    return render(request, "notifications/list.html", {
        "page": page, "unread": services.unread_count(request.user),
    })


@login_required
def menu(request):
    """The bell's drop-down, fetched when it is opened."""
    return render(request, "notifications/_menu.html", {
        "notifications": services.recent(request.user), "unread": services.unread_count(request.user),
    })


@login_required
def go(request, pk):
    """Follow a notification's link, marking it read."""
    note = get_object_or_404(Notification, pk=pk, user=request.user)
    services.mark_read(request.user, ids=[note.pk])
    if not url_has_allowed_host_and_scheme(note.url, allowed_hosts={request.get_host()}):
        return redirect("notifications:list")
    return redirect(note.url)


@login_required
def mark_read(request):
    """Mark all (or the ticked ``ids``) read."""
    if request.method != "POST":
        raise PermissionDenied
    ids = [int(i) for i in request.POST.getlist("ids") if i.isdigit()] or None
    services.mark_read(request.user, ids=ids)
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse({"unread": services.unread_count(request.user)})
    target = request.POST.get("next") or ""
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = ""
    return redirect(target or "notifications:list")
