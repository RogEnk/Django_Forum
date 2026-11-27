"""Group permissions for gallery categories, mirroring apps.forums.permissions."""

from django.db.models import Q

from apps.forums.permissions import groups_for, is_unrestricted

from .models import Album, Category, CategoryPermission

ACTIONS = ("view", "upload", "comment")


def can(user, action, category):
    if action not in ACTIONS:
        raise ValueError(f"Unknown gallery action: {action}")
    if is_unrestricted(user):
        return True
    groups = groups_for(user)
    return bool(groups) and CategoryPermission.objects.filter(
        category=category, group__in=groups, **{f"can_{action}": True}
    ).exists()


def categories_where(user, action):
    if is_unrestricted(user):
        return Category.objects.all()
    return Category.objects.filter(
        permissions__group__in=groups_for(user), **{f"permissions__can_{action}": True}
    ).distinct()


def visible_albums(user):
    """Albums in viewable categories; private albums only for their owner and moderators."""
    albums = Album.objects.filter(category__in=categories_where(user, "view"))
    if user.is_authenticated and user.is_forum_moderator:
        return albums
    owner = Q(owner=user) if user.is_authenticated else Q(pk__in=[])
    return albums.filter(Q(visibility=Album.PUBLIC) | owner)


def can_see_album(user, album):
    return album is None or visible_albums(user).filter(pk=album.pk).exists()


def visible_images(user):
    from .models import Image

    images = Image.objects.filter(category__in=categories_where(user, "view"))
    is_mod = user.is_authenticated and user.is_forum_moderator
    if not is_mod:
        images = images.filter(is_hidden=False)
        images = images.filter(Q(album__isnull=True) | Q(album__in=visible_albums(user)))
    return images
