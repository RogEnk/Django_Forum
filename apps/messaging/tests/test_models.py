from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.messaging.models import Conversation, Message, Participant


class ConversationTests(TestCase):
    def test_unread_tracking(self):
        alice = User.objects.create(username="alice")
        bob = User.objects.create(username="bob")
        convo = Conversation.objects.create(title="Hi", starter=alice)
        Participant.objects.create(conversation=convo, user=alice, last_read_at=timezone.now())
        Participant.objects.create(conversation=convo, user=bob)
        Message.objects.create(conversation=convo, author=alice, content="Hello")
        convo.last_message_at = timezone.now() - timedelta(seconds=1)
        convo.save()
        self.assertFalse(convo.has_unread_for(alice))
        self.assertTrue(convo.has_unread_for(bob))
        self.assertEqual(set(convo.participants.all()), {alice, bob})
