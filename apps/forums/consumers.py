import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer


def user_group(user_id):
    """Channel-layer group holding every open page of one member."""
    return f"user-{user_id}"


class NotificationConsumer(AsyncWebsocketConsumer):
    """Live pop-up notifications for a signed-in member, on every page they have open.

    Listens for the page saying whether it is in view, and otherwise only sends.
    """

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
            # Err towards emailing: another open page will say it's in view within a minute.
            await self.set_in_view(False)

    async def receive(self, text_data=None, bytes_data=None):
        # The page says whether it's in view ({"type": "view", "visible": true}),
        # every minute while it is. Pop-ups shown on a page in view replace
        # immediate private message emails.
        try:
            data = json.loads(text_data or "")
        except ValueError:
            return
        if isinstance(data, dict) and data.get("type") == "view":
            await self.set_in_view(bool(data.get("visible")))

    async def notify(self, event):
        await self.send(json.dumps(event["notification"]))
        await self.mark_seen(event["notification"].get("type"))  # so it doesn't pop up again on the next page

    @database_sync_to_async
    def mark_seen(self, kind):
        if kind == "message":
            from apps.messaging.notifications import mark_seen
        elif kind == "mention":
            from .mentions import mark_seen
        elif kind == "reaction":
            from .reactions import mark_seen
        else:  # the bell's count, and other features' pop-ups, have nothing to mark
            return

        mark_seen(self.user_id)

    @database_sync_to_async
    def set_in_view(self, in_view):
        from apps.messaging.notifications import mark_in_view

        mark_in_view(self.user_id, in_view)
