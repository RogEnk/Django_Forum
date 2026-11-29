from datetime import timedelta
from io import StringIO

from asgiref.sync import sync_to_async
from django.core.management import call_command
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, Reaction, Topic, TopicSubscription
from apps.forums.tests.test_notifications import communicator
from apps.messaging.models import Conversation
from apps.notifications import services
from apps.notifications.models import Notification


def quote(user, post):
    return (
        f'<blockquote class="ipsQuote" data-ipsquote="" data-ipsquote-contentapp="forums" '
        f'data-ipsquote-contentcommentid="{post.pk}" data-ipsquote-timestamp="1500000000" '
        f'data-ipsquote-userid="{user.pk}" data-ipsquote-username="{user.username}">'
        f'<div class="ipsQuote_contents"><p>hi</p></div></blockquote><p>agreed</p>'
    )


class Setup:
    def make(self):
        self.members = MemberGroup.objects.create(name="Members")
        outsiders = MemberGroup.objects.create(name="Outsiders")
        self.forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=self.forum, group=self.members, can_reply=True)
        self.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=self.members)
        self.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=self.members)
        self.carol = User.objects.create_user("carol", "c@example.com", "pw", primary_group=self.members)
        self.outsider = User.objects.create_user("dave", "d@example.com", "pw", primary_group=outsiders)
        self.topic = Topic.objects.create(forum=self.forum, title="Jokes", author=self.alice)
        self.first = Post.objects.create(topic=self.topic, author=self.alice, is_first_post=True, content="<p>joke</p>")

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def reply(self, user, html="<p>ha</p>"):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client_for(user).post(f"/topic/{self.topic.pk}/reply/", {"content": html})
        self.assertEqual(response.status_code, 302)
        return Post.objects.latest("pk")

    def notes(self, user, kind=None):
        rows = Notification.objects.filter(user=user)
        return rows.filter(kind=kind) if kind else rows


class BellTests(Setup, TestCase):
    def setUp(self):
        self.make()

    def test_replies_to_followed_topic_group_until_read(self):
        TopicSubscription.objects.create(user=self.alice, topic=self.topic, frequency="daily")
        TopicSubscription.objects.create(user=self.outsider, topic=self.topic)
        first = self.reply(self.bob)
        self.reply(self.carol)
        self.reply(self.alice)  # her own reply doesn't count
        note = self.notes(self.alice, "reply").get()
        self.assertEqual((note.actor_name, note.where, note.count), ("carol", "Jokes", 2))
        self.assertEqual(note.url, first.get_absolute_url())  # leads to the first unread one
        self.assertFalse(self.notes(self.outsider).exists())  # can't read the forum
        # Opening the topic marks it read; the next reply starts a new line.
        self.client_for(self.alice).get(self.topic.get_absolute_url())
        self.assertEqual(services.unread_count(self.alice), 0)
        self.reply(self.bob)
        self.assertEqual(self.notes(self.alice, "reply").count(), 2)
        self.assertEqual(services.unread_count(self.alice), 1)

    def test_quote_and_mention(self):
        post = self.reply(self.bob, quote(self.alice, self.first))
        note = self.notes(self.alice, "quote").get()
        self.assertEqual((note.actor, note.text, note.url), (self.bob, "quoted your post in", post.get_absolute_url()))
        # Editing doesn't repeat it, even once read.
        services.mark_read(self.alice)
        with self.captureOnCommitCallbacks(execute=True):
            self.client_for(self.bob).post(f"/post/{post.pk}/edit/", {"content": quote(self.alice, self.first) + "<p>x</p>"})
        self.assertEqual(self.notes(self.alice).count(), 1)
        # Quoted and mentioned: just the mention.
        mention = f'<a href="{self.carol.get_absolute_url()}">@carol</a>'
        self.reply(self.bob, quote(self.carol, self.first) + mention)
        self.assertEqual([n.kind for n in self.notes(self.carol)], ["mention"])

    def test_reaction_replaced_when_changed_and_withdrawn_when_taken_back(self):
        haha, _ = Reaction.objects.get_or_create(name="Haha", defaults={"emoji": "1f602"})
        like, _ = Reaction.objects.get_or_create(name="Like", defaults={"emoji": "1f44d"})
        bob = self.client_for(self.bob)
        bob.post(f"/post/{self.first.pk}/react/", {"reaction": haha.pk})
        bob.post(f"/post/{self.first.pk}/react/", {"reaction": like.pk})
        note = self.notes(self.alice, "reaction").get()
        self.assertEqual((note.text, note.count), ("reacted Like to your post in", 1))
        bob.post(f"/post/{self.first.pk}/react/", {"reaction": like.pk})
        self.assertFalse(self.notes(self.alice).exists())

    def test_messages_group_per_conversation_and_reading_clears(self):
        bob = self.client_for(self.bob)
        with self.captureOnCommitCallbacks(execute=True):
            bob.post("/messages/new/", {"to": "alice", "title": "Saturday", "content": "<p>9am</p>"})
        convo = Conversation.objects.latest("pk")
        with self.captureOnCommitCallbacks(execute=True):
            bob.post(f"/messages/{convo.pk}/", {"content": "<p>or 10</p>"})
        note = self.notes(self.alice, "message").get()
        self.assertEqual((note.where, note.count), ("Saturday", 2))
        self.client_for(self.alice).get(f"/messages/{convo.pk}/")
        self.assertEqual(services.unread_count(self.alice), 0)

    def test_pages(self):
        services.notify(self.alice, "report", "reported a post in", "/topic/1/", where="Jokes", actor=self.bob)
        other = services.notify(self.alice, "mention", "mentioned you in", "/x/", where="the chatbox", actor=self.carol)
        services.notify(self.bob, "mention", "mentioned you in", "/y/", actor=self.carol)
        alice = self.client_for(self.alice)
        page = alice.get("/").content.decode()
        self.assertIn('<span class="count bell-count">2</span>', page)
        menu = alice.get("/notifications/menu/").content.decode()
        self.assertIn("reported a post in", menu)
        self.assertNotIn("/y/", menu)
        response = alice.get(f"/notifications/{other.pk}/")
        self.assertRedirects(response, "/x/", fetch_redirect_response=False)
        self.assertEqual(services.unread_count(self.alice), 1)
        self.assertEqual(self.client_for(self.bob).get(f"/notifications/{other.pk}/").status_code, 404)
        self.assertContains(alice.get("/notifications/"), "Mark all read (1)")
        response = alice.post("/notifications/mark-read/", HTTP_X_REQUESTED_WITH="fetch")
        self.assertEqual(response.json(), {"unread": 0})
        self.assertEqual(services.unread_count(self.bob), 1)

    def test_offsite_link_is_not_followed(self):
        note = services.notify(self.alice, "x", "did", "https://evil.example/")
        response = self.client_for(self.alice).get(f"/notifications/{note.pk}/")
        self.assertRedirects(response, "/notifications/", fetch_redirect_response=False)

    def test_prune(self):
        old = timezone.now() - timedelta(days=100)
        read = services.notify(self.alice, "x", "read", "/a/")
        unread = services.notify(self.alice, "x", "unread", "/b/")
        Notification.objects.filter(pk__in=[read.pk, unread.pk]).update(created_at=old)
        services.mark_read(self.alice, ids=[read.pk])
        out = StringIO()
        call_command("prune_notifications", stdout=out)
        self.assertEqual(list(self.notes(self.alice)), [unread])


class LiveBellTests(Setup, TransactionTestCase):
    def setUp(self):
        self.make()

    async def test_count_updates_live_without_marking_pop_ups_seen(self):
        comm = communicator(self.alice)
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        await sync_to_async(services.notify)(self.alice, "report", "reported a post in", "/x/", actor=self.bob)
        self.assertEqual(await comm.receive_json_from(), {"type": "bell", "count": 1})
        await comm.disconnect()
