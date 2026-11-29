from asgiref.sync import sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser
from django.test import TransactionTestCase

from apps.accounts.models import MemberGroup, User
from apps.chat.models import ChatMessage
from apps.chat.routing import websocket_urlpatterns


def communicator(user):
    app = URLRouter(websocket_urlpatterns)
    comm = WebsocketCommunicator(app, "/ws/chat/")
    comm.scope["user"] = user
    return comm


class ChatConsumerTests(TransactionTestCase):
    async def test_guest_receives_history_but_cannot_post(self):
        await sync_to_async(ChatMessage.objects.create)(username="bob", content="earlier")
        comm = communicator(AnonymousUser())
        connected, _ = await comm.connect()
        self.assertTrue(connected)
        history = await comm.receive_json_from()
        self.assertEqual(history["type"], "history")
        self.assertEqual(history["messages"][0]["content"], "earlier")
        await comm.send_json_to({"content": "hi"})
        self.assertEqual((await comm.receive_json_from())["error"], "not_allowed")
        await comm.disconnect()

    async def test_member_message_is_broadcast_and_stripped(self):
        group = await sync_to_async(MemberGroup.objects.create)(name="Members")
        user = await sync_to_async(User.objects.create)(username="alice", primary_group=group)
        sender, watcher = communicator(user), communicator(AnonymousUser())
        for comm in (sender, watcher):
            await comm.connect()
            await comm.receive_json_from()  # history
        await sender.send_json_to({"content": "<b>hello</b> all"})
        for comm in (sender, watcher):
            event = await comm.receive_json_from()
            self.assertEqual(event["message"]["content"], "hello all")
            self.assertEqual(event["message"]["username"], "alice")
        self.assertEqual(await sync_to_async(ChatMessage.objects.count)(), 1)
        for comm in (sender, watcher):
            await comm.disconnect()

    async def test_member_without_chat_rights_cannot_post(self):
        group = await sync_to_async(MemberGroup.objects.create)(name="Muted", can_use_chat=False)
        user = await sync_to_async(User.objects.create)(username="m", primary_group=group)
        comm = communicator(user)
        await comm.connect()
        await comm.receive_json_from()
        await comm.send_json_to({"content": "hi"})
        self.assertEqual((await comm.receive_json_from())["error"], "not_allowed")
        await comm.disconnect()


class ChatModerationTests(TransactionTestCase):
    async def test_rate_limit_and_moderator_delete(self):
        members = await sync_to_async(MemberGroup.objects.create)(name="Members")
        mods = await sync_to_async(MemberGroup.objects.create)(name="Mods", is_moderator=True)
        user = await sync_to_async(User.objects.create)(username="alice", primary_group=members)
        mod = await sync_to_async(User.objects.create)(username="mod", primary_group=mods)
        sender, moderator = communicator(user), communicator(mod)
        await sender.connect()
        self.assertFalse((await sender.receive_json_from())["can_moderate"])
        await moderator.connect()
        self.assertTrue((await moderator.receive_json_from())["can_moderate"])

        await sender.send_json_to({"content": "one"})
        first = (await sender.receive_json_from())["message"]
        await moderator.receive_json_from()
        await sender.send_json_to({"content": "two"})
        self.assertEqual((await sender.receive_json_from())["error"], "too_fast")

        await sender.send_json_to({"action": "delete", "id": first["id"]})  # ignored
        await moderator.send_json_to({"action": "delete", "id": first["id"]})
        self.assertEqual(await sender.receive_json_from(), {"type": "deleted", "id": first["id"]})
        deleted = await sync_to_async(ChatMessage.objects.get)(pk=first["id"])
        self.assertTrue(deleted.is_deleted)
        for comm in (sender, moderator):
            await comm.disconnect()


class ChatMentionConsumerTests(TransactionTestCase):
    async def test_mentions_and_profile_are_sent(self):
        group = await sync_to_async(MemberGroup.objects.create)(name="Members")
        alice = await sync_to_async(User.objects.create)(username="alice", primary_group=group)
        bob = await sync_to_async(User.objects.create)(username="Bob Smith")
        comm = communicator(alice)
        await comm.connect()
        await comm.receive_json_from()
        await comm.send_json_to({"content": "hey @bob smith"})
        message = (await comm.receive_json_from())["message"]
        self.assertEqual(message["mentions"], [{"name": "Bob Smith", "url": bob.get_absolute_url()}])
        self.assertEqual(message["profile"], alice.get_absolute_url())
        stored = await sync_to_async(ChatMessage.objects.get)()
        self.assertEqual(stored.mentions[0]["id"], bob.pk)
        await comm.disconnect()

    async def test_mentioned_member_gets_a_mention(self):
        from apps.forums.models import Mention

        group = await sync_to_async(MemberGroup.objects.create)(name="Members")
        alice = await sync_to_async(User.objects.create)(username="alice", primary_group=group)
        bob = await sync_to_async(User.objects.create)(username="bob")
        comm = communicator(alice)
        await comm.connect()
        await comm.receive_json_from()
        await comm.send_json_to({"content": "@bob @alice hi"})
        await comm.receive_json_from()
        mention = await sync_to_async(Mention.objects.get)()
        self.assertEqual((mention.user_id, mention.where), (bob.pk, "the chatbox"))
        await comm.disconnect()
