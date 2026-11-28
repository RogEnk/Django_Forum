import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer


def user_group(user_id):
    """Channel-layer group holding every open page of one member."""
    return f"user-{user_id}"


class NotificationConsumer(AsyncWebsocketConsumer):
    """Live pop-up notifications for a signed-in member, on every page they have open."""

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close()
            return
        self.user_id = user.pk
        self.group = user_group(user.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if getattr(self, "group", None):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        pass  # listen-only

    async def notify(self, event):
        await self.send(json.dumps(event["notification"]))
        await self.mark_seen()  # so it doesn't pop up again on the next page

    @database_sync_to_async
    def mark_seen(self):
        from .reactions import mark_seen

        mark_seen(self.user_id)
