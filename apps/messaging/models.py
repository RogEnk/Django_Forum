from django.conf import settings
from django.db import models
from django.utils import timezone


class Conversation(models.Model):
    """A private message conversation between two or more members."""

    title = models.CharField(max_length=255)
    starter = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="started_conversations",
    )
    participants = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="Participant", related_name="conversations"
    )
    created_at = models.DateTimeField(default=timezone.now)
    last_message_at = models.DateTimeField(default=timezone.now, db_index=True)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["-last_message_at"]

    def __str__(self):
        return self.title

    def has_unread_for(self, user):
        participant = self.participant_set.filter(user=user).first()
        if participant is None:
            return False
        return participant.last_read_at is None or participant.last_read_at < self.last_message_at


class Participant(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    last_read_at = models.DateTimeField(null=True, blank=True)
    has_left = models.BooleanField(default=False)
    # When the last "new message" email went out. No more are sent for the
    # conversation until the member has read it again.
    last_emailed_at = models.DateTimeField(null=True, blank=True)
    # When the member deleted the conversation from their inbox. If someone
    # replies it comes back, showing only the messages after this.
    cleared_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "user"], name="unique_conversation_participant"
            )
        ]

    def __str__(self):
        return f"{self.user} in {self.conversation}"


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="private_messages",
    )
    content = models.TextField()
    created_at = models.DateTimeField(default=timezone.now)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True)

    class Meta:
        ordering = ["created_at", "pk"]

    def __str__(self):
        return f"Message {self.pk} in {self.conversation}"
