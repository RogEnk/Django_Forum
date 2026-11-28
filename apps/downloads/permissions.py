"""Group permissions for downloads categories, mirroring apps.gallery.permissions."""

from apps.forums.permissions import groups_for, is_unrestricted

from .models import Category, CategoryPermission, File

ACTIONS = ("view", "download", "submit", "comment")


def can(user, action, category):
    if action not in ACTIONS:
        raise ValueError(f"Unknown downloads action: {action}")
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


def visible_files(user):
    files = File.objects.filter(category__in=categories_where(user, "view"))
    if not (user.is_authenticated and user.is_forum_moderator):
        files = files.filter(is_hidden=False)
    return files
