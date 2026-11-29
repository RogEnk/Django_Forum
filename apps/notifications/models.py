from django.conf import settings
from django.db import models
from django.utils import timezone


class Notification(models.Model):
    """One line in a member's notification bell (apps/notifications/services.py).

    Shown as "<actor_name> <text> <where>", e.g. "bob" "replied to" "Jokes".
    """

    MENTION, REACTION, REPLY, QUOTE, MESSAGE = "mention", "reaction", "reply", "quote", "message"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, help_text="mention, reaction, reply, quote, message, or another feature's own.")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    actor_name = models.CharField(max_length=150, blank=True)
    text = models.CharField(max_length=255)
    where = models.CharField(max_length=255, blank=True)
    url = models.CharField(max_length=500)
    image = models.CharField(max_length=500, blank=True, help_text="A small picture instead of the kind's icon.")
    # Unread notifications with the same key are one line: "bob replied to Jokes (+3 more)".
    key = models.CharField(max_length=100, blank=True)
    count = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["user", "read_at"]),
            models.Index(fields=["user", "key"]),
            models.Index(fields=["user", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.user}: {self.actor_name} {self.text} {self.where}".strip()

    @property
    def is_unread(self):
        return self.read_at is None

    @property
    def more(self):
        return self.count - 1
