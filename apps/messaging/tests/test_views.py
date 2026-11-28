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


class InboxMenuTests(TestCase):
    """The member's own inbox menu: mark read, mark unread, delete, delete all."""

    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        cls.alice = User.objects.create_user("Alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("Bob", "b@x.com", "x", primary_group=members)
        cls.carol = User.objects.create_user("Carol", "c@x.com", "x", primary_group=members)

    def start(self, title, to="bob"):
        self.client.force_login(self.alice)
        self.client.post("/messages/new/", {"to": to, "title": title, "content": f"<p>{title} text</p>"})
        return Conversation.objects.get(title=title)

    def manage(self, user, action, *convos):
        self.client.force_login(user)
        return self.client.post("/messages/", {"action": action, "selected": [c.pk for c in convos]})

    def unread_for(self, user, convo):
        return convo.has_unread_for(user)

    def test_inbox_shows_menu(self):
        self.start("Hi")
        self.client.force_login(self.bob)
        inbox = self.client.get("/messages/")
        self.assertContains(inbox, 'value="unread">Mark unread</button>', html=False)
        self.assertContains(inbox, "Delete all 1 conversation from your inbox?")

    def test_mark_read_and_unread(self):
        one, two = self.start("One"), self.start("Two")
        self.client.force_login(self.bob)
        response = self.client.post("/messages/", {"action": "read", "selected": [one.pk, two.pk], "page": "2"})
        self.assertRedirects(response, "/messages/?page=2", fetch_redirect_response=False)
        self.assertFalse(self.unread_for(self.bob, one))
        self.assertFalse(self.unread_for(self.bob, two))
        self.manage(self.bob, "unread", one)
        self.assertTrue(self.unread_for(self.bob, one))
        self.assertFalse(self.unread_for(self.bob, two))
        self.assertContains(self.client.get("/messages/"), 'Messages <span class="count">1</span>', html=False)
        # Alice's own state is untouched.
        self.assertFalse(self.unread_for(self.alice, one))

    def test_nothing_ticked(self):
        convo = self.start("Hi")
        response = self.manage(self.bob, "read")
        self.assertRedirects(response, "/messages/", fetch_redirect_response=False)
        self.assertTrue(self.unread_for(self.bob, convo))

    def test_cant_touch_other_peoples_conversations(self):
        convo = self.start("Private")
        self.manage(self.carol, "delete", convo)
        self.manage(self.carol, "read", convo)
        self.assertTrue(Conversation.objects.filter(pk=convo.pk).exists())
        self.assertFalse(Participant.objects.filter(user=self.carol).exists())
        self.assertTrue(self.unread_for(self.bob, convo))

    def test_delete_only_from_own_inbox(self):
        convo = self.start("Group", to="bob, carol")
        self.manage(self.bob, "delete", convo)
        self.assertNotContains(self.client.get("/messages/"), "Group</a>")
        for member in (self.alice, self.carol):
            self.client.force_login(member)
            self.assertContains(self.client.get("/messages/"), "Group</a>")
        self.assertEqual(Message.objects.filter(conversation=convo).count(), 1)

    def test_reply_brings_back_only_new_messages(self):
        convo = self.start("Hi")
        self.manage(self.bob, "delete", convo)
        self.client.force_login(self.alice)
        self.client.post(f"/messages/{convo.pk}/", {"content": "<p>Fresh reply</p>"})
        self.client.force_login(self.bob)
        self.assertContains(self.client.get("/messages/"), "Hi</a>")
        page = self.client.get(f"/messages/{convo.pk}/")
        self.assertContains(page, "Fresh reply")
        self.assertNotContains(page, "Hi text")
        # Alice still has the whole conversation.
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(f"/messages/{convo.pk}/"), "Hi text")

    def test_deleted_for_good_once_nobody_has_it(self):
        convo = self.start("Hi")
        self.manage(self.bob, "delete", convo)
        self.assertTrue(Conversation.objects.filter(pk=convo.pk).exists())
        self.manage(self.alice, "delete", convo)
        self.assertFalse(Conversation.objects.filter(pk=convo.pk).exists())
        self.assertFalse(Message.objects.exists())

    def test_delete_all(self):
        self.start("One")
        self.start("Two")
        self.start("Not Bob's", to="carol")
        self.client.force_login(self.bob)
        response = self.client.post("/messages/", {"action": "delete_all"})
        self.assertRedirects(response, "/messages/", fetch_redirect_response=False)
        self.assertContains(self.client.get("/messages/"), "No messages yet.")
        self.assertFalse(Participant.objects.filter(user=self.bob, has_left=False).exists())
        # Alice still has all three.
        self.client.force_login(self.alice)
        inbox = self.client.get("/messages/")
        for title in ("One", "Two", "Not Bob&#x27;s"):
            self.assertContains(inbox, f"{title}</a>")
