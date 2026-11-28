import logging

from django.db import transaction
from django.utils import timezone

from .models import Conversation, Message, Participant

log = logging.getLogger(__name__)


@transaction.atomic
def start_conversation(sender, recipients, title, content, ip=None, notify=True):
    now = timezone.now()
    convo = Conversation.objects.create(title=title, starter=sender, created_at=now, last_message_at=now)
    Participant.objects.create(conversation=convo, user=sender, last_read_at=now)
    Participant.objects.bulk_create([Participant(conversation=convo, user=u) for u in recipients])
    message = Message.objects.create(conversation=convo, author=sender, content=content, created_at=now, ip_address=ip)
    if notify:
        _notify_after_commit(message)
    return convo


@transaction.atomic
def add_message(convo, author, content, ip=None, notify=True):
    now = timezone.now()
    message = Message.objects.create(conversation=convo, author=author, content=content, created_at=now, ip_address=ip)
    Conversation.objects.filter(pk=convo.pk).update(last_message_at=now)
    # Replying brings back anyone who had left, as IPB did, and marks it read for the author.
    Participant.objects.filter(conversation=convo).update(has_left=False)
    Participant.objects.filter(conversation=convo, user=author).update(last_read_at=now)
    if notify:
        _notify_after_commit(message)
    return message


def _notify_after_commit(message):
    from .notifications import notify_message

    def notify():
        try:
            notify_message(message)
        except Exception:  # noqa: BLE001 - a pop-up or email problem must never break messaging
            log.exception("Couldn't send notifications for message %s", message.pk)

    transaction.on_commit(notify)


def unread_count(user):
    from django.db.models import F, Q

    return Participant.objects.filter(user=user, has_left=False).filter(
        Q(last_read_at__isnull=True) | Q(last_read_at__lt=F("conversation__last_message_at"))
    ).count()
