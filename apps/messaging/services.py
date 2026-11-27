from django.db import transaction
from django.utils import timezone

from .models import Conversation, Message, Participant


@transaction.atomic
def start_conversation(sender, recipients, title, content, ip=None):
    now = timezone.now()
    convo = Conversation.objects.create(title=title, starter=sender, created_at=now, last_message_at=now)
    Participant.objects.create(conversation=convo, user=sender, last_read_at=now)
    Participant.objects.bulk_create([Participant(conversation=convo, user=u) for u in recipients])
    Message.objects.create(conversation=convo, author=sender, content=content, created_at=now, ip_address=ip)
    return convo


@transaction.atomic
def add_message(convo, author, content, ip=None):
    now = timezone.now()
    message = Message.objects.create(conversation=convo, author=author, content=content, created_at=now, ip_address=ip)
    Conversation.objects.filter(pk=convo.pk).update(last_message_at=now)
    # Replying brings back anyone who had left, as IPB did, and marks it read for the author.
    Participant.objects.filter(conversation=convo).update(has_left=False)
    Participant.objects.filter(conversation=convo, user=author).update(last_read_at=now)
    return message


def unread_count(user):
    from django.db.models import F, Q

    return Participant.objects.filter(user=user, has_left=False).filter(
        Q(last_read_at__isnull=True) | Q(last_read_at__lt=F("conversation__last_message_at"))
    ).count()
