"""Group permissions for downloads categories, mirroring apps.gallery.permissions."""

from django.db.models import Q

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


def is_moderator(user):
    return bool(user is not None and user.is_authenticated and user.is_forum_moderator)


def visible_files(user):
    """Files the user may see: hidden and unapproved ones only for moderators,
    plus the member's own files that are still waiting for approval."""
    files = File.objects.filter(category__in=categories_where(user, "view"))
    if is_moderator(user):
        return files
    shown = Q(is_hidden=False, is_approved=True)
    if user is not None and user.is_authenticated:
        shown |= Q(is_hidden=False, is_approved=False, submitter=user)
    return files.filter(shown)


def needs_approval(user, category):
    """Whether a file this user adds to the category waits for a moderator."""
    return category.approve_submissions and not is_moderator(user)


def approval_queue(user):
    """Files waiting for approval that this moderator can see; none for anyone else."""
    if not is_moderator(user):
        return File.objects.none()
    return visible_files(user).filter(is_approved=False)
