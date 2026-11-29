from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import Client, TransactionTestCase

from apps.accounts.models import MemberGroup, User
from apps.forums.models import Forum, ForumPermission, Post, Reaction, Topic
from apps.forums.routing import websocket_urlpatterns


def communicator(user):
    comm = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/notify/")
    comm.scope["user"] = user
    return comm


class ReactionNotificationTests(TransactionTestCase):
    def setUp(self):
        members = MemberGroup.objects.create(name="Members")
        forum = Forum.objects.create(name="Chat")
        ForumPermission.objects.create(forum=forum, group=members)
        self.alice = User.objects.create_user("alice", "a@example.com", "pw", primary_group=members)
        self.bob = User.objects.create_user("bob", "b@example.com", "pw", primary_group=members)
        topic = Topic.objects.create(forum=forum, title="Jokes", author=self.alice)
        self.post = Post.objects.create(topic=topic, author=self.alice, is_first_post=True, content="<p>joke</p>")
        # TransactionTestCase flushes the data migration's defaults after each test.
        self.haha, _ = Reaction.objects.get_or_create(name="Haha", defaults={"emoji": "1f602"})

    def react_as_bob(self):
        client = Client()
        client.force_login(self.bob)
        return client.post(f"/post/{self.post.pk}/react/", {"reaction": self.haha.pk})

    async def test_guest_cannot_connect(self):
        connected, _ = await communicator(AnonymousUser()).connect()
        self.assertFalse(connected)

    async def test_author_gets_pop_up_and_not_when_taken_back(self):
        author, other = communicator(self.alice), communicator(self.bob)
        self.assertTrue((await author.connect())[0])
        self.assertTrue((await other.connect())[0])
        await sync_to_async(self.react_as_bob)()
        note = await author.receive_json_from()
        self.assertEqual(note["type"], "reaction")
        self.assertEqual(note["username"], "bob")
        self.assertEqual(note["reaction"], "Haha")
        self.assertEqual(note["topic"], "Jokes")
        self.assertEqual(note["url"], self.post.get_absolute_url())
        self.assertEqual(await author.receive_json_from(), {"type": "bell", "count": 1})  # the bell's count
        self.assertTrue(await other.receive_nothing())  # only the author hears about it
        await sync_to_async(self.alice.refresh_from_db)()
        self.assertIsNotNone(self.alice.reactions_seen_at)  # so it won't pop up again on the next page
        await sync_to_async(self.react_as_bob)()  # taking it back: no pop-up, just the bell going down
        self.assertEqual(await author.receive_json_from(), {"type": "bell", "count": 0})
        self.assertTrue(await author.receive_nothing())
        await author.disconnect()
        await other.disconnect()
