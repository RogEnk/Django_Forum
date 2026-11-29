"""Members report posts, private messages and chat lines; moderators work the queue.

One ``Report`` per reported item while it is open. Further reports of the same
item, moderator comments and moderator actions are ``ReportEntry`` rows on it,
so the queue shows one line per item with its whole history.
"""

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Report(models.Model):
    POST, MESSAGE, CHAT = "post", "message", "chat"
    KINDS = [(POST, "Post"), (MESSAGE, "Private message"), (CHAT, "Chat message")]
    OPEN, CLOSED = "open", "closed"
    STATUSES = [(OPEN, "Open"), (CLOSED, "Closed")]

    kind = models.CharField(max_length=10, choices=KINDS)
    # The reported item. Kept as SET_NULL so the report (and its copy of the
    # text) survives when a moderator deletes the item.
    post = models.ForeignKey(
        "forums.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
    )
    message = models.ForeignKey(
        "messaging.Message", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
    )
    chat_message = models.ForeignKey(
        "chat.ChatMessage", null=True, blank=True, on_delete=models.SET_NULL, related_name="reports",
    )
    content_author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    content_author_name = models.CharField(max_length=255, blank=True)
    where = models.CharField(max_length=255, help_text="Topic title, conversation title, or 'the chatbox'.")
    # A copy of the text as it was when first reported (sanitised HTML for posts
    # and messages, plain text for chat), so moderators see what was reported
    # even after it is edited or deleted, and without joining a private conversation.
    snapshot = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUSES, default=OPEN, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
    )
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-updated_at", "-pk"]

    def __str__(self):
        return f"Report of {self.get_kind_display().lower()} by {self.content_author_name or 'unknown'} in {self.where}"

    def get_absolute_url(self):
        return reverse("reports:detail", args=[self.pk])

    @property
    def is_open(self):
        return self.status == self.OPEN

    @property
    def item(self):
        return {self.POST: self.post, self.MESSAGE: self.message, self.CHAT: self.chat_message}[self.kind]

    @property
    def item_exists(self):
        item = self.item
        if item is None:
            return False
        return not (self.kind == self.CHAT and item.is_deleted)

    @property
    def item_url(self):
        """Where moderators can see the item in place, if they can."""
        if self.kind == self.POST and self.post_id:
            return reverse("forums:post", args=[self.post_id])
        if self.kind == self.CHAT:
            return reverse("forums:index") + "#chatbox"
        return ""  # private conversations: moderators see the copy in the report


class ReportEntry(models.Model):
    """One line in a report's history: a member's report, a moderator's comment or action."""

    REPORT, COMMENT, ACTION = "report", "comment", "action"
    KINDS = [(REPORT, "Report"), (COMMENT, "Comment"), (ACTION, "Action")]

    SPAM, ABUSE, OFF_TOPIC, ILLEGAL, OTHER = "spam", "abuse", "off_topic", "illegal", "other"
    REASONS = [
        (SPAM, "Spam or advertising"),
        (ABUSE, "Abusive or harassing"),
        (OFF_TOPIC, "Off topic or in the wrong place"),
        (ILLEGAL, "Illegal or copyrighted content"),
        (OTHER, "Something else"),
    ]

    report = models.ForeignKey(Report, on_delete=models.CASCADE, related_name="entries")
    kind = models.CharField(max_length=10, choices=KINDS)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="report_entries",
    )
    user_name = models.CharField(max_length=150, blank=True)
    reason = models.CharField(max_length=20, choices=REASONS, blank=True)
    text = models.TextField(blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["created_at", "pk"]
        verbose_name_plural = "report entries"

    def __str__(self):
        return f"{self.get_kind_display()} by {self.user_name}"

    def save(self, *args, **kwargs):
        if self.user and not self.user_name:
            self.user_name = self.user.username
        super().save(*args, **kwargs)
