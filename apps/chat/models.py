from django.conf import settings
from django.db import models
from django.utils import timezone


class ChatMessage(models.Model):
    """A line in the realtime chatbox at the top of the front page."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
        related_name="chat_messages",
    )
    username = models.CharField(max_length=150)
    content = models.CharField(max_length=1000)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    is_deleted = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.username}: {self.content[:50]}"

    def as_dict(self):
        return {
            "id": self.pk,
            "username": self.username,
            "avatar": self.user.avatar.url if self.user and self.user.avatar else "",
            "content": self.content,
            "created_at": self.created_at.isoformat(),
        }


class Emoticon(models.Model):
    """A smiley for the chatbox: typing its code shows the picture."""

    code = models.CharField(max_length=50, unique=True, help_text="What people type, e.g. :) or :lol:")
    image = models.ImageField(upload_to="emoticons/", max_length=500)
    position = models.PositiveIntegerField(default=0, help_text="Order in the picker.")
    in_picker = models.BooleanField(default=True, help_text="Show it in the chatbox's smiley picker.")
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["position", "code"]

    def __str__(self):
        return self.code

    def as_dict(self):
        return {"code": self.code, "url": self.image.url, "picker": self.in_picker}
