from datetime import datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.core import mail
from django.core.management import call_command
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums.routing import websocket_urlpatterns
from apps.messaging import notifications
from apps.messaging.models import Conversation, Participant

CHICAGO = ZoneInfo("America/Chicago")


def at(*args):
    return datetime(*args, tzinfo=CHICAGO)


@override_settings(SITE_URL="https://example.com", TOPIC_EMAILS="all", TIME_ZONE="America/Chicago",
                   DIGEST_HOUR=7, DIGEST_WEEKDAY=0)
class MessageEmailTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        members = MemberGroup.objects.create(name="Members")
        no_pm = MemberGroup.objects.create(name="No PM", can_use_messages=False)
        cls.alice = User.objects.create_user("alice", "a@example.com", "x", primary_group=members)
        cls.bob = User.objects.create_user("bob", "b@example.com", "x", primary_group=members)
        cls.carol = User.objects.create_user("carol", "c@example.com", "x", primary_group=members)
        cls.muted = User.objects.create_user("muted", "m@example.com", "x", primary_group=no_pm)

    def send(self, sender, to, title="Saturday", content="<p>Wheels up at 9</p>"):
        self.client.force_login(sender)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post("/messages/new/", {"to": to, "title": title, "content": content})
        self.assertEqual(response.status_code, 302)
        return Conversation.objects.latest("pk")

    def reply(self, sender, convo, content="<p>Roger that</p>"):
        self.client.force_login(sender)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/messages/{convo.pk}/", {"content": content})

    def read(self, user, convo):
        self.client.force_login(user)
        self.assertEqual(self.client.get(f"/messages/{convo.pk}/").status_code, 200)

    def test_new_conversation_is_emailed_at_once_by_default(self):
        convo = self.send(self.alice, "bob, carol")
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["b@example.com", "c@example.com"])
        email = mail.outbox[0]
        self.assertIn("New message from alice: Saturday", email.subject)
        self.assertIn("Wheels up at 9", email.body)
        self.assertIn(f"https://example.com/messages/{convo.pk}/?page=last#message-", email.body)
        self.assertIn("/messages/unsubscribe/", email.extra_headers["List-Unsubscribe"])

    def test_one_email_until_read(self):
        convo = self.send(self.alice, "bob")
        self.reply(self.alice, convo, "<p>Also bring snacks</p>")
        self.assertEqual(len(mail.outbox), 1)
        self.read(self.bob, convo)
        self.reply(self.alice, convo, "<p>And a map</p>")
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn("And a map", mail.outbox[1].body)
        # Bob's own replies are never emailed to him.
        self.reply(self.bob, convo)
        self.assertEqual([m.to[0] for m in mail.outbox[2:]], ["a@example.com"])

    def test_marking_unread_sends_nothing_and_keeps_emails_coming(self):
        convo = self.send(self.alice, "bob")
        self.read(self.bob, convo)
        self.client.post("/messages/", {"action": "unread", "selected": [convo.pk]})
        self.assertEqual(len(mail.outbox), 1)  # just the first message's email
        self.assertTrue(convo.has_unread_for(self.bob))
        # The next message is emailed as usual: marking unread doesn't count as "waiting to read it".
        self.reply(self.alice, convo, "<p>Changed plans</p>")
        self.assertEqual(len(mail.outbox), 2)

    def test_deleted_conversation_gets_no_email_until_it_comes_back(self):
        convo = self.send(self.alice, "bob")
        self.read(self.bob, convo)
        self.client.post("/messages/", {"action": "delete", "selected": [convo.pk]})
        self.reply(self.alice, convo, "<p>Still on?</p>")
        self.assertEqual([m.to[0] for m in mail.outbox], ["b@example.com", "b@example.com"])

    def test_added_members_are_emailed(self):
        convo = self.send(self.alice, "bob")
        self.client.force_login(self.alice)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/messages/{convo.pk}/", {"action": "add_members", "members": "carol"})
        self.assertEqual([m.to[0] for m in mail.outbox], ["b@example.com", "c@example.com"])
        self.assertIn("Added carol to this conversation", mail.outbox[1].body)

    def test_no_email_while_a_page_is_in_view(self):
        User.objects.filter(pk=self.bob.pk).update(page_in_view_at=timezone.now())
        self.send(self.alice, "bob")
        self.assertEqual(mail.outbox, [])
        User.objects.filter(pk=self.bob.pk).update(page_in_view_at=timezone.now() - timedelta(minutes=5))
        self.send(self.alice, "bob", title="Later")
        self.assertEqual(len(mail.outbox), 1)

    def test_never_and_digest_settings_skip_immediate_email(self):
        self.client.force_login(self.bob)
        self.client.post("/messages/email/", {"message_emails": "off"})
        self.client.force_login(self.carol)
        self.client.post("/messages/email/", {"message_emails": "daily"})
        self.send(self.alice, "bob, carol")
        self.assertEqual(mail.outbox, [])

    @override_settings(TOPIC_EMAILS="staff")
    def test_staff_only_guard(self):
        User.objects.filter(pk=self.carol.pk).update(is_staff=True)
        self.send(self.alice, "bob, carol")
        self.assertEqual([m.to[0] for m in mail.outbox], ["c@example.com"])

    @override_settings(TOPIC_EMAILS="off")
    def test_emails_off(self):
        self.send(self.alice, "bob")
        self.assertEqual(mail.outbox, [])

    def test_inbox_setting_and_unsubscribe_link(self):
        self.client.force_login(self.bob)
        page = self.client.get("/messages/")
        self.assertContains(page, 'name="message_emails"')
        self.assertContains(page, '<option value="immediate" selected>Immediately</option>', html=True)
        self.client.post("/messages/email/", {"message_emails": "weekly"})
        self.bob.refresh_from_db()
        self.assertEqual(self.bob.message_emails, "weekly")
        self.assertIsNotNone(self.bob.message_digest_sent_at)
        # The emailed link works signed out, and mail apps' one-click POST needs no CSRF token.
        url = f"/messages/unsubscribe/{notifications.unsubscribe_token(self.bob)}/"
        self.client.logout()
        self.assertContains(self.client.get(url), "Stop message emails")
        self.assertEqual(Client(enforce_csrf_checks=True).post(url).status_code, 200)
        self.bob.refresh_from_db()
        self.assertEqual(self.bob.message_emails, "off")
        self.assertEqual(self.client.get("/messages/unsubscribe/nonsense/").status_code, 404)

    def test_daily_digest(self):
        self.bob.message_emails = "daily"
        self.bob.message_digest_sent_at = at(2026, 3, 1, 7)
        self.bob.save()
        with self.captureOnCommitCallbacks(execute=True):
            convo = self.send(self.alice, "bob")
        Conversation.objects.filter(pk=convo.pk).update(last_message_at=at(2026, 3, 1, 12))
        convo.messages.update(created_at=at(2026, 3, 1, 12))
        self.assertEqual(mail.outbox, [])
        before = at(2026, 3, 2, 6, 30)
        self.assertEqual(notifications.send_digests("daily", now=before, report=lambda _: None), 0)
        due = at(2026, 3, 2, 7, 5)
        self.assertEqual(notifications.send_digests("daily", now=due, report=lambda _: None), 1)
        email = mail.outbox[0]
        self.assertIn("Daily digest: 1 new private message", email.subject)
        self.assertIn("Saturday", email.body)
        self.assertIn("Wheels up at 9", email.body)
        # Sent once; the next run that day has nothing to send.
        self.assertEqual(notifications.send_digests("daily", now=due + timedelta(hours=1), report=lambda _: None), 0)

    def test_digest_leaves_out_read_messages(self):
        self.bob.message_emails = "weekly"
        self.bob.message_digest_sent_at = timezone.now() - timedelta(days=8)
        self.bob.save()
        convo = self.send(self.alice, "bob")
        self.read(self.bob, convo)
        out = StringIO()
        call_command("send_message_digests", "weekly", stdout=out)
        self.assertEqual(mail.outbox, [])
        self.assertIn("weekly message digests: sent 0 email(s) to 1 member(s) due", out.getvalue())


class MessagePopUpTests(TransactionTestCase):
    def setUp(self):
        members = MemberGroup.objects.create(name="Members")
        self.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=members)
        self.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=members)

    def send_as_alice(self):
        client = Client()
        client.force_login(self.alice)
        return client.post("/messages/new/", {"to": "bob", "title": "Saturday", "content": "<p>Wheels up</p>"})

    def communicator(self, user):
        comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/notify/")
        comm.scope["user"] = user
        return comm

    async def test_pop_up_replaces_email_while_page_in_view(self):
        bob = self.communicator(self.bob)
        self.assertTrue((await bob.connect())[0])
        await bob.send_json_to({"type": "view", "visible": True})
        await bob.receive_nothing(timeout=0.2)  # let the consumer save it
        with self.settings(TOPIC_EMAILS="all"):
            await sync_to_async(self.send_as_alice)()
        note = await bob.receive_json_from()
        self.assertEqual(note["type"], "message")
        self.assertEqual(note["username"], "alice")
        self.assertEqual(note["title"], "Saturday")
        self.assertEqual(note["excerpt"], "Wheels up")
        self.assertEqual(mail.outbox, [])
        await sync_to_async(self.bob.refresh_from_db)()
        self.assertIsNotNone(self.bob.messages_seen_at)
        # Hiding the page, or closing it, means emails again.
        await bob.send_json_to({"type": "view", "visible": False})
        await bob.receive_nothing(timeout=0.2)
        await sync_to_async(self.bob.refresh_from_db)()
        self.assertIsNone(self.bob.page_in_view_at)
        await bob.disconnect()

    def test_missed_messages_pop_up_on_next_visit(self):
        client = Client()
        client.force_login(self.bob)
        client.get("/")  # first visit: starts the clock
        self.send_as_alice()
        page = client.get("/")
        self.assertContains(page, '"type": "message"')
        self.assertContains(page, "Saturday")
        self.assertNotContains(client.get("/"), '"type": "message"')  # only once
        convo = Conversation.objects.get()
        self.assertTrue(Participant.objects.filter(conversation=convo, user=self.bob, last_read_at__isnull=True).exists())
