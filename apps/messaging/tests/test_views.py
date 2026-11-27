from django.test import TestCase

from apps.accounts.models import MemberGroup, User
from apps.messaging.models import Conversation, Message, Participant


class MessagingViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        no_pm = MemberGroup.objects.create(name="No PM", can_use_messages=False)
        cls.alice = User.objects.create_user("Alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("Bob", "b@x.com", "x", primary_group=members)
        cls.carol = User.objects.create_user("Carol", "c@x.com", "x", primary_group=members)
        cls.muted = User.objects.create_user("Muted", "m@x.com", "x", primary_group=no_pm)

    def send(self, to="bob", title="Hi", content="<p>Hello</p>"):
        self.client.force_login(self.alice)
        return self.client.post("/messages/new/", {"to": to, "title": title, "content": content})

    def test_start_conversation_and_unread_badge(self):
        response = self.send()
        convo = Conversation.objects.get()
        self.assertRedirects(response, f"/messages/{convo.pk}/")
        self.assertEqual(set(convo.participants.all()), {self.alice, self.bob})
        self.client.force_login(self.bob)
        inbox = self.client.get("/messages/")
        self.assertContains(inbox, "Hi")
        self.assertContains(inbox, 'Messages <span class="count">1</span>', html=False)
        self.client.get(f"/messages/{convo.pk}/")
        self.assertNotContains(self.client.get("/messages/"), 'Messages <span class="count">', html=False)

    def test_reply_and_outsiders_get_404(self):
        self.send()
        convo = Conversation.objects.get()
        self.client.force_login(self.bob)
        self.client.post(f"/messages/{convo.pk}/", {"content": "<p>Back at you</p>"})
        self.assertEqual(Message.objects.count(), 2)
        self.client.force_login(self.carol)
        self.assertEqual(self.client.get(f"/messages/{convo.pk}/").status_code, 404)

    def test_unknown_or_blocked_recipient(self):
        self.assertContains(self.send(to="nobody"), "No member called: nobody")
        self.assertContains(self.send(to="muted"), "Can&#x27;t receive messages: Muted")
        self.assertContains(self.send(to="alice"), "Add at least one other member")
        self.assertFalse(Conversation.objects.exists())

    def test_group_without_messages_is_blocked(self):
        self.client.force_login(self.muted)
        self.assertEqual(self.client.get("/messages/").status_code, 403)

    def test_leave_hides_until_new_reply(self):
        self.send()
        convo = Conversation.objects.get()
        self.client.force_login(self.bob)
        self.client.post(f"/messages/{convo.pk}/leave/")
        self.assertNotContains(self.client.get("/messages/"), "Hi</a>")
        self.client.force_login(self.alice)
        self.client.post(f"/messages/{convo.pk}/", {"content": "<p>Still there?</p>"})
        self.assertFalse(Participant.objects.get(user=self.bob).has_left)
