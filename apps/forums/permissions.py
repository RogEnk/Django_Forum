"""Group-based forum permissions.

A member may do something in a forum if any of their groups has a
``ForumPermission`` row for that forum allowing it. Visitors who are not
logged in use the guest group. Superusers and admin groups may do everything.
"""

from apps.accounts.models import MemberGroup

from .models import Forum, ForumPermission

ACTIONS = ("view", "read", "start_topics", "reply", "upload", "download")


def groups_for(user):
    if user is None or not user.is_authenticated:
        guest = MemberGroup.guest_group()
        return [guest] if guest else []
    return user.member_groups()


def is_unrestricted(user):
    return bool(
        user is not None
        and user.is_authenticated
        and (user.is_superuser or user.in_any_group(is_admin=True))
    )


def can(user, action, forum):
    """Return True if ``user`` may perform ``action`` in ``forum``."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown forum action: {action}")
    if is_unrestricted(user):
        return True
    groups = groups_for(user)
    if not groups:
        return False
    return ForumPermission.objects.filter(
        forum=forum, group__in=groups, **{f"can_{action}": True}
    ).exists()


def forums_where(user, action):
    """Queryset of forums where ``user`` may perform ``action``."""
    if action not in ACTIONS:
        raise ValueError(f"Unknown forum action: {action}")
    if is_unrestricted(user):
        return Forum.objects.all()
    groups = groups_for(user)
    return Forum.objects.filter(
        permissions__group__in=groups, **{f"permissions__can_{action}": True}
    ).distinct()
