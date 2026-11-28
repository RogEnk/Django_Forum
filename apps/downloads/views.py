from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Prefetch, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.forums.services import client_ip
from apps.gallery.services import make_thumbnail

from . import permissions
from .forms import CommentForm, SubmitForm
from .models import Category, Comment, File, Item

FILES_PER_PAGE = 25


def _with_screenshots(files):
    return files.prefetch_related(Prefetch("items", queryset=Item.objects.filter(kind=Item.SCREENSHOT)))


def index(request):
    files = permissions.visible_files(request.user)
    stats = {row["category"]: row for row in files.values("category").annotate(
        n=Count("pk"), downloads=Sum("download_count"))}
    categories = list(permissions.categories_where(request.user, "view").filter(parent__isnull=True))
    for category in categories:
        row = stats.get(category.pk, {})
        category.file_count = row.get("n", 0)
        category.downloads = row.get("downloads") or 0
    return render(request, "downloads/index.html", {
        "categories": categories,
        "recent": _with_screenshots(files.select_related("category"))[:10],
    })


def category_detail(request, pk, slug=None):
    category = get_object_or_404(Category, pk=pk)
    if not permissions.can(request.user, "view", category):
        raise Http404
    files = _with_screenshots(permissions.visible_files(request.user).filter(category=category))
    return render(request, "downloads/category.html", {
        "category": category,
        "page": Paginator(files, FILES_PER_PAGE).get_page(request.GET.get("page")),
        "subcategories": permissions.categories_where(request.user, "view").filter(parent=category),
        "can_submit": request.user.is_authenticated and permissions.can(request.user, "submit", category),
    })


def file_detail(request, pk, slug=None):
    entry = get_object_or_404(
        permissions.visible_files(request.user).select_related("category", "submitter"), pk=pk
    )
    if request.GET.get("do") == "download":  # IPB's download links
        item = entry.items.exclude(kind=Item.SCREENSHOT)
        item = item.filter(ipb_id=request.GET["r"]).first() if request.GET.get("r", "").isdigit() else item.first()
        if item:
            return redirect("downloads:download", entry.pk, item.pk)
    can_comment = request.user.is_authenticated and permissions.can(request.user, "comment", entry.category)
    form = CommentForm(request.POST or None)
    if request.method == "POST":
        if not can_comment:
            raise PermissionDenied
        if form.is_valid():
            comment = form.save(commit=False)
            comment.file, comment.author, comment.ip_address = entry, request.user, client_ip(request)
            comment.save()
            return redirect(f"{entry.get_absolute_url()}#comment-{comment.pk}")
    else:
        File.objects.filter(pk=entry.pk).update(view_count=F("view_count") + 1)
    is_mod = request.user.is_authenticated and request.user.is_forum_moderator
    comments = entry.comments.select_related("author")
    if not is_mod:
        comments = comments.filter(is_hidden=False)
    items = list(entry.items.all())
    return render(request, "downloads/file.html", {
        "entry": entry, "comments": comments, "form": form, "can_comment": can_comment, "is_mod": is_mod,
        "screenshots": [i for i in items if i.kind == Item.SCREENSHOT],
        "downloads": [i for i in items if i.kind != Item.SCREENSHOT],
        "can_download": permissions.can(request.user, "download", entry.category),
        "can_delete": request.user.is_authenticated and (is_mod or entry.submitter_id == request.user.pk),
    })


def download(request, pk, item):
    entry = get_object_or_404(permissions.visible_files(request.user), pk=pk)
    item = get_object_or_404(entry.items.exclude(kind=Item.SCREENSHOT), pk=item)
    if not permissions.can(request.user, "download", entry.category):
        if not request.user.is_authenticated:
            return redirect(f"{_login_url()}?next={entry.get_absolute_url()}")
        raise PermissionDenied
    if not item.href:
        raise Http404
    File.objects.filter(pk=entry.pk).update(download_count=F("download_count") + 1)
    return redirect(item.href)


def _login_url():
    from django.urls import reverse

    return reverse("accounts:login")


@login_required
def submit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if not permissions.can(request.user, "submit", category):
        raise PermissionDenied
    form = SubmitForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        now = timezone.now()
        entry = File.objects.create(
            category=category, submitter=request.user, title=data["title"], version=data["version"],
            description=data["description"], created_at=now, updated_at=now,
        )
        item = Item(file=entry, kind=Item.UPLOAD, name=data["upload"].name[:255], size=data["upload"].size)
        item.upload.save(data["upload"].name, data["upload"], save=False)
        item.save()
        if data["screenshot"]:
            shot = Item(file=entry, kind=Item.SCREENSHOT, name=data["screenshot"].name[:255],
                        size=data["screenshot"].size)
            shot.upload.save(data["screenshot"].name, data["screenshot"], save=False)
            shot.thumbnail.save("thumb.jpg", make_thumbnail(data["screenshot"]), save=False)
            shot.save()
        messages.success(request, "File added.")
        return redirect(entry)
    return render(request, "downloads/submit.html", {"form": form, "category": category})


@login_required
def delete_file(request, pk):
    entry = get_object_or_404(File, pk=pk)
    if request.method != "POST" or not (request.user.is_forum_moderator or entry.submitter_id == request.user.pk):
        raise PermissionDenied
    category = entry.category
    entry.delete()
    messages.success(request, "File deleted.")
    return redirect(category)


@login_required
def moderate_comment(request, pk):
    comment = get_object_or_404(Comment.objects.select_related("file"), pk=pk)
    if request.method != "POST" or not request.user.is_forum_moderator:
        raise PermissionDenied
    action = request.POST.get("action")
    if action == "delete":
        comment.delete()
    elif action in ("hide", "unhide"):
        comment.is_hidden = action == "hide"
        comment.save(update_fields=["is_hidden"])
    else:
        raise PermissionDenied
    return redirect(comment.file)
