from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.forums.services import client_ip

from . import permissions
from .forms import AlbumForm, CommentForm, UploadForm
from .models import Album, Category, Image
from .services import make_thumbnail

IMAGES_PER_PAGE = 36


def index(request):
    categories = permissions.categories_where(request.user, "view").filter(parent__isnull=True)
    images = permissions.visible_images(request.user)
    counts = dict(images.values("category").annotate(n=Count("pk")).values_list("category", "n"))
    categories = list(categories)
    for category in categories:
        category.image_count = counts.get(category.pk, 0)
        category.cover = images.filter(category=category).first()
    recent = images.select_related("category")[:12]
    return render(request, "gallery/index.html", {"categories": categories, "recent": recent})


def category_detail(request, pk, slug=None):
    category = get_object_or_404(Category, pk=pk)
    if not permissions.can(request.user, "view", category):
        raise Http404
    albums = permissions.visible_albums(request.user).filter(category=category).select_related("owner")
    images = permissions.visible_images(request.user).filter(category=category, album__isnull=True)
    page = Paginator(images, IMAGES_PER_PAGE).get_page(request.GET.get("page"))
    subcategories = permissions.categories_where(request.user, "view").filter(parent=category)
    return render(request, "gallery/category.html", {
        "category": category, "albums": albums, "page": page, "subcategories": subcategories,
        "can_upload": request.user.is_authenticated and permissions.can(request.user, "upload", category),
    })


def album_detail(request, pk, slug=None):
    album = get_object_or_404(Album.objects.select_related("category", "owner"), pk=pk)
    if not permissions.can_see_album(request.user, album):
        raise Http404
    images = permissions.visible_images(request.user).filter(album=album)
    page = Paginator(images, IMAGES_PER_PAGE).get_page(request.GET.get("page"))
    can_upload = request.user.is_authenticated and (
        album.owner_id == request.user.pk or request.user.is_forum_moderator
    ) and permissions.can(request.user, "upload", album.category)
    return render(request, "gallery/album.html", {"album": album, "page": page, "can_upload": can_upload})


def image_detail(request, pk, slug=None):
    image = get_object_or_404(
        permissions.visible_images(request.user).select_related("category", "album", "uploader"), pk=pk
    )
    can_comment = request.user.is_authenticated and permissions.can(request.user, "comment", image.category)
    form = CommentForm(request.POST or None)
    if request.method == "POST":
        if not can_comment:
            raise PermissionDenied
        if form.is_valid():
            comment = form.save(commit=False)
            comment.image, comment.author, comment.ip_address = image, request.user, client_ip(request)
            comment.save()
            return redirect(f"{image.get_absolute_url()}#comment-{comment.pk}")
    else:
        Image.objects.filter(pk=image.pk).update(view_count=F("view_count") + 1)
    is_mod = request.user.is_authenticated and request.user.is_forum_moderator
    comments = image.comments.select_related("author")
    if not is_mod:
        comments = comments.filter(is_hidden=False)
    siblings = permissions.visible_images(request.user).filter(category=image.category, album=image.album)
    newer = siblings.filter(Q(created_at__gt=image.created_at) | Q(created_at=image.created_at, pk__gt=image.pk)).last()
    older = siblings.filter(Q(created_at__lt=image.created_at) | Q(created_at=image.created_at, pk__lt=image.pk)).first()
    return render(request, "gallery/image.html", {
        "image": image, "comments": comments, "form": form, "can_comment": can_comment,
        "can_delete": request.user.is_authenticated and (is_mod or image.uploader_id == request.user.pk),
        "is_mod": is_mod, "newer": newer, "older": older,
    })


@login_required
def upload(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if not permissions.can(request.user, "upload", category):
        raise PermissionDenied
    albums = Album.objects.filter(category=category)
    if not request.user.is_forum_moderator:
        albums = albums.filter(owner=request.user)
    initial = {"album": request.GET.get("album")}
    form = UploadForm(request.POST or None, request.FILES or None, albums=albums, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        image = Image(
            category=category, album=data["album"], uploader=request.user,
            title=data["title"], description=data["description"],
        )
        image.file.save(data["image"].name, data["image"], save=False)
        image.thumbnail.save("thumb.jpg", make_thumbnail(data["image"]), save=False)
        image.save()
        messages.success(request, "Image uploaded.")
        return redirect(image)
    return render(request, "gallery/upload.html", {"form": form, "category": category})


@login_required
def new_album(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if not permissions.can(request.user, "upload", category):
        raise PermissionDenied
    form = AlbumForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        album = form.save(commit=False)
        album.category, album.owner = category, request.user
        album.save()
        return redirect(album)
    return render(request, "gallery/album_form.html", {"form": form, "category": category})


@login_required
def delete_image(request, pk):
    image = get_object_or_404(Image, pk=pk)
    if request.method != "POST" or not (request.user.is_forum_moderator or image.uploader_id == request.user.pk):
        raise PermissionDenied
    target = image.album or image.category
    image.delete()
    messages.success(request, "Image deleted.")
    return redirect(target)


@login_required
def moderate_comment(request, pk):
    from .models import Comment

    comment = get_object_or_404(Comment.objects.select_related("image"), pk=pk)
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
    return redirect(comment.image)
