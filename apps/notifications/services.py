"""The notification bell: a history of what happened for a member.

Other features call ``notify()``; it stores a line and updates the count in the
bell on every page the member has open. Live pop-ups (apps/forums/notify.js)
are separate and unchanged: the bell is the record of them, plus things that
don't pop up (replies to followed topics, quotes).

    from apps.notifications.services import notify
    notify(moderator, "report", "reported a post in", url, where=topic.title, actor=reporter)
"""
import logging
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

from .models import Notification

MENU_SIZE = 8  # shown in the bell's drop-down
KEEP_READ = timedelta(days=90)
KEEP_UNREAD = timedelta(days=365)

log = logging.getLogger(__name__)


def _user_id(user):
    return getattr(user, "pk", user)


def notify(user, kind, text, url, *, where="", actor=None, key="", image="", bump=True):
    """Add a line to ``user``'s bell. ``user`` may be a member or their id.

    With a ``key``, an unread line with the same key is updated instead of adding
    another: ``bump`` counts it as one more ("+2 more"), otherwise it is replaced
    (a member changing their reaction). The link of the first one is kept, so it
    leads to the earliest thing not yet seen.
    """
    user_id = _user_id(user)
    if not user_id:
        return None
    actor_name = getattr(actor, "username", "") or ""
    now = timezone.now()
    note = None
    if key:
        note = Notification.objects.filter(user_id=user_id, key=key, read_at__isnull=True).order_by("-pk").first()
    if note:
        note.kind, note.text, note.where = kind, text, where[:255]
        note.actor, note.actor_name, note.image = actor, actor_name, image
        note.created_at = now
        if bump:
            note.count += 1
        else:
            note.url = url[:500]
        note.save()
    else:
        note = Notification.objects.create(
            user_id=user_id, kind=kind, text=text, where=where[:255], url=url[:500],
            actor=actor, actor_name=actor_name, image=image, key=key, created_at=now,
        )
    send_count(user_id)
    return note


def withdraw(user, key):
    """Take back an unread line, e.g. a reaction that was taken back."""
    deleted, _ = Notification.objects.filter(user_id=_user_id(user), key=key, read_at__isnull=True).delete()
    if deleted:
        send_count(_user_id(user))


def exists(user, key):
    """Whether ``user`` has ever had a line with ``key`` (read or not), to avoid repeats after an edit."""
    return Notification.objects.filter(user_id=_user_id(user), key=key).exists()


def unread_count(user):
    return Notification.objects.filter(user_id=_user_id(user), read_at__isnull=True).count()


def recent(user, size=MENU_SIZE):
    return list(Notification.objects.filter(user_id=_user_id(user)).select_related("actor")[:size])


def mark_read(user, ids=None, key=None):
    """Mark the member's notifications read: all of them, those ``ids``, or those with ``key``."""
    rows = Notification.objects.filter(user_id=_user_id(user), read_at__isnull=True)
    if ids is not None:
        rows = rows.filter(pk__in=ids)
    if key is not None:
        rows = rows.filter(key=key)
    changed = rows.update(read_at=timezone.now())
    if changed:
        send_count(_user_id(user))
    return changed


def send_count(user_id):
    """Update the bell on every page the member has open. Best effort."""
    from apps.forums.consumers import user_group

    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            user_group(user_id),
            {"type": "notify", "notification": {"type": "bell", "count": unread_count(user_id)}},
        )
    except Exception:  # never worth failing whatever caused the notification
        log.warning("Could not update the notification bell", exc_info=True)


def prune(now=None):
    """Forget read notifications after KEEP_READ and unread ones after KEEP_UNREAD."""
    now = now or timezone.now()
    read, _ = Notification.objects.filter(read_at__isnull=False, created_at__lt=now - KEEP_READ).delete()
    unread, _ = Notification.objects.filter(read_at__isnull=True, created_at__lt=now - KEEP_UNREAD).delete()
    return read + unread
