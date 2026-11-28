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


class AddMembersTests(TestCase):
    """The conversation's starter adds people, with or without the earlier messages."""

    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        no_pm = MemberGroup.objects.create(name="No PM", can_use_messages=False)
        cls.alice = User.objects.create_user("Alice", "a@x.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("Bob", "b@x.com", "x", primary_group=members)
        cls.carol = User.objects.create_user("Carol", "c@x.com", "x", primary_group=members)
        cls.dave = User.objects.create_user("Dave", "d@x.com", "x", primary_group=members)
        cls.muted = User.objects.create_user("Muted", "m@x.com", "x", primary_group=no_pm)

    def setUp(self):
        self.client.force_login(self.alice)
        self.client.post("/messages/new/", {"to": "bob", "title": "Plans", "content": "<p>Secret plans</p>"})
        self.convo = Conversation.objects.get()

    def add(self, names, show_earlier=False, user=None):
        self.client.force_login(user or self.alice)
        data = {"action": "add_members", "members": names}
        if show_earlier:
            data["show_earlier"] = "on"
        return self.client.post(f"/messages/{self.convo.pk}/", data)

    def test_starter_sees_form_others_dont(self):
        self.client.force_login(self.alice)
        self.assertContains(self.client.get(f"/messages/{self.convo.pk}/"), "Let them read the earlier messages")
        self.client.force_login(self.bob)
        self.assertNotContains(self.client.get(f"/messages/{self.convo.pk}/"), "Let them read the earlier messages")
        self.assertEqual(self.add("carol", user=self.bob).status_code, 403)
        self.assertFalse(Participant.objects.filter(user=self.carol).exists())

    def test_add_without_earlier_messages(self):
        response = self.add("carol, Dave")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(set(self.convo.participants.all()), {self.alice, self.bob, self.carol, self.dave})
        self.client.force_login(self.carol)
        self.assertContains(self.client.get("/messages/"), "Plans</a>")
        page = self.client.get(f"/messages/{self.convo.pk}/")
        self.assertNotContains(page, "Secret plans")
        self.assertContains(page, "Added Carol and Dave to this conversation, without the earlier messages.")
        # Bob, already there, still sees everything plus the note.
        self.client.force_login(self.bob)
        page = self.client.get(f"/messages/{self.convo.pk}/")
        self.assertContains(page, "Secret plans")
        self.assertContains(page, "Added Carol and Dave")

    def test_add_with_earlier_messages(self):
        self.add("carol", show_earlier=True)
        self.client.force_login(self.carol)
        page = self.client.get(f"/messages/{self.convo.pk}/")
        self.assertContains(page, "Secret plans")
        self.assertContains(page, "with the earlier messages.")

    def test_bad_names(self):
        self.assertContains(self.add("bob"), "already in this conversation")
        self.assertContains(self.add("nobody"), "No member called: nobody")
        self.assertContains(self.add("muted"), "Can&#x27;t receive messages: Muted")
        self.assertEqual(self.convo.participant_set.count(), 2)

    def test_brings_back_someone_who_deleted_it(self):
        self.client.force_login(self.bob)
        self.client.post("/messages/", {"action": "delete", "selected": [self.convo.pk]})
        self.add("bob", show_earlier=True)
        bob = Participant.objects.get(user=self.bob)
        self.assertFalse(bob.has_left)
        self.assertIsNone(bob.cleared_at)
        self.assertTrue(self.convo.has_unread_for(self.bob))


class MemberLookupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        no_pm = MemberGroup.objects.create(name="No PM", can_use_messages=False)
        cls.alice = User.objects.create_user("Alice", "a@x.com", "x", primary_group=members)
        cls.albert = User.objects.create_user("Albert", "al@x.com", "x", primary_group=members)
        cls.alfred = User.objects.create_user("alfred", "af@x.com", "x", primary_group=no_pm)
        cls.alma = User.objects.create_user("Alma", "am@x.com", "x", primary_group=no_pm)
        cls.alma.secondary_groups.add(members)
        cls.gone = User.objects.create_user("Alvin", "av@x.com", "x", primary_group=members, is_active=False)
        cls.bob = User.objects.create_user("Bob", "b@x.com", "x", primary_group=members)

    def names(self, typed, user=None):
        self.client.force_login(user or self.alice)
        response = self.client.get("/messages/lookup/", {"q": typed})
        self.assertEqual(response.status_code, 200)
        return [m["name"] for m in response.json()["members"]]

    def test_suggests_members_who_can_receive(self):
        # Not herself, not alfred (no messages), not Alvin (inactive); Alma via a secondary group.
        self.assertEqual(self.names("al"), ["Albert", "Alma"])
        self.assertEqual(self.names("AL", user=self.bob), ["Albert", "Alice", "Alma"])
        self.assertEqual(self.names(""), [])
        self.assertEqual(self.names("zz"), [])

    def test_needs_sign_in(self):
        response = self.client.get("/messages/lookup/", {"q": "al"})
        self.assertEqual(response.status_code, 302)

    def test_boxes_are_hooked_up(self):
        self.client.force_login(self.alice)
        self.assertContains(self.client.get("/messages/new/"), 'data-member-lookup="/messages/lookup/"')
        self.assertContains(self.client.get("/messages/new/"), "js/member-lookup.js")
