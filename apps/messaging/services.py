import logging
from datetime import timedelta

from django.db import transaction
from django.utils.html import escape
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


@transaction.atomic
def add_members(convo, adder, users, show_earlier=False, ip=None):
    """Add members to a conversation, with or without its earlier messages.

    A short message from the adder tells everyone who joined (and pops up or
    is emailed like any other message, so the new members hear about it).
    Someone who had left or deleted the conversation is brought back the same way.
    """
    now = timezone.now()
    # Without the earlier messages they see only what comes after this moment.
    cleared_at = None if show_earlier else now - timedelta(microseconds=1)
    existing = {p.user_id: p for p in Participant.objects.filter(conversation=convo, user__in=users)}
    for user in users:
        participant = existing.get(user.pk)
        if participant is None:
            Participant.objects.create(conversation=convo, user=user, cleared_at=cleared_at)
        else:
            participant.has_left = False
            participant.last_read_at = None
            if show_earlier:
                participant.cleared_at = None
            participant.save(update_fields=["has_left", "last_read_at", "cleared_at"])
    names = [escape(u.username) for u in users]
    joined = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    history = "with" if show_earlier else "without"
    content = f"<p><em>Added {joined} to this conversation, {history} the earlier messages.</em></p>"
    return add_message(convo, adder, content, ip=ip)


def _notify_after_commit(message):
    from .notifications import notify_message

    def notify():
        try:
            notify_message(message)
        except Exception:  # noqa: BLE001 - a pop-up or email problem must never break messaging
            log.exception("Couldn't send notifications for message %s", message.pk)

    transaction.on_commit(notify)


# Inbox management ----------------------------------------------------------
# Each of these only touches the member's own participant rows, so the other
# people in a conversation never see a change.

def _own(user, conversation_ids=None):
    rows = Participant.objects.filter(user=user)
    if conversation_ids is not None:
        rows = rows.filter(conversation_id__in=conversation_ids)
    return rows


def mark_read(user, conversation_ids):
    return _own(user, conversation_ids).update(last_read_at=timezone.now())


def mark_unread(user, conversation_ids):
    """Show conversations as unread again, as if the latest message had just arrived.

    Nothing is popped up or emailed. If the member was emailed about the
    conversation and has read it since, that email is forgotten, so the next
    new message can be emailed as usual.
    """
    changed = 0
    for participant in _own(user, conversation_ids).select_related("conversation"):
        latest = participant.conversation.last_message_at
        read = participant.last_read_at
        if read is None or read < latest:
            continue  # already unread
        participant.last_read_at = latest - timedelta(microseconds=1)
        participant.last_emailed_at = None
        participant.save(update_fields=["last_read_at", "last_emailed_at"])
        changed += 1
    return changed


@transaction.atomic
def delete_conversations(user, conversation_ids=None):
    """Delete conversations from the member's own inbox (all of them if no ids are given).

    The others in each conversation keep it. If someone replies later it comes
    back, showing only the new messages. A conversation nobody has in their
    inbox any more is deleted for good.
    """
    rows = _own(user, conversation_ids)
    ids = list(rows.values_list("conversation_id", flat=True))
    now = timezone.now()
    rows.update(has_left=True, cleared_at=now, last_read_at=now)
    still_wanted = Participant.objects.filter(conversation_id__in=ids, has_left=False).values("conversation_id")
    Conversation.objects.filter(pk__in=ids).exclude(pk__in=still_wanted).delete()
    return len(ids)


def unread_count(user):
    from django.db.models import F, Q

    return Participant.objects.filter(user=user, has_left=False).filter(
        Q(last_read_at__isnull=True) | Q(last_read_at__lt=F("conversation__last_message_at"))
    ).count()
