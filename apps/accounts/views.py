from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.forums import permissions

from .forms import ProfileForm, RegistrationForm
from .models import MemberGroup, User
from .themes import COOKIE, THEMES


def register(request):
    if request.user.is_authenticated:
        return redirect("forums:index")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.primary_group = MemberGroup.default_group()
        user.save()
        login(request, user)
        messages.success(request, f"Welcome, {user.username}!")
        return redirect("forums:index")
    return render(request, "accounts/register.html", {"form": form})


def profile(request, pk, slug=None):
    member = get_object_or_404(User.objects.select_related("primary_group"), pk=pk, is_active=True)
    readable = permissions.forums_where(request.user, "read")
    posts = (
        member.posts.filter(is_hidden=False, topic__is_hidden=False, topic__forum__in=readable)
        .select_related("topic")
        .order_by("-created_at")
    )
    page = Paginator(posts, 20).get_page(request.GET.get("page"))
    return render(request, "accounts/profile.html", {"member": member, "page": page})


def ipb_profile(request, ipb_id, slug=None):
    """Old IPB profile links: /profile/12-name/."""
    member = get_object_or_404(User, ipb_id=ipb_id)
    return redirect(member, permanent=True)


@login_required
def edit_profile(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect(request.user)
    return render(request, "accounts/edit_profile.html", {"form": form})


@require_POST
def set_theme(request):
    """Switch the site theme: saved on the member's profile, or in a cookie for guests."""
    key = request.POST.get("theme", "")
    if key not in THEMES:
        key = ""
    target = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        target = "/"
    response = redirect(target)
    if request.user.is_authenticated:
        request.user.theme = key
        request.user.save(update_fields=["theme"])
    response.set_cookie(COOKIE, key, max_age=365 * 24 * 3600, samesite="Lax", secure=request.is_secure())
    return response
