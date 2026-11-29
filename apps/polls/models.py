"""Polls on topics, like IPB's: one or more questions, each with its own choices.

A poll belongs to one topic. Members vote once per poll (answering every
question) and may take their vote back while the poll is open. Polls imported
from IPB keep their totals even where the voter's account wasn't imported:
those votes are held in ``extra_votes`` / ``extra_voters``.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone

MAX_QUESTIONS = 10
MAX_CHOICES = 20


class Poll(models.Model):
    topic = models.OneToOneField("forums.Topic", on_delete=models.CASCADE, related_name="poll")
    title = models.CharField(max_length=255)
    created_at = models.DateTimeField(default=timezone.now)
    close_at = models.DateTimeField(
        null=True, blank=True, help_text="Voting stops at this time. Leave empty to keep it open.",
    )
    is_closed = models.BooleanField("closed", default=False, help_text="Closed by hand.")
    public_votes = models.BooleanField(
        "show who voted", default=False, help_text="Everyone can see who picked each choice.",
    )
    # Imported IPB voters whose accounts weren't imported, so they have no Voter row.
    extra_voters = models.PositiveIntegerField(default=0, editable=False)
    ipb_id = models.PositiveIntegerField(null=True, blank=True, unique=True, editable=False)

    def __str__(self):
        return self.title

    @property
    def is_open(self):
        return not self.is_closed and (self.close_at is None or self.close_at > timezone.now())

    @property
    def has_closed_by_date(self):
        return not self.is_closed and self.close_at is not None and self.close_at <= timezone.now()


class Question(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="questions")
    text = models.CharField(max_length=255)
    multiple = models.BooleanField("several answers allowed", default=False)
    position = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.text


class Choice(models.Model):
    question = models.ForeignKey(Question, on_delete=models.CASCADE, related_name="choices")
    text = models.CharField(max_length=255)
    position = models.PositiveIntegerField(default=0)
    # Imported IPB votes from voters with no account here (see Poll.extra_voters).
    extra_votes = models.PositiveIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["position", "pk"]

    def __str__(self):
        return self.text


class Voter(models.Model):
    """A member who has voted in a poll."""

    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="voters")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="poll_votes")
    voted_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["poll", "user"], name="one_vote_per_poll")]

    def __str__(self):
        return f"{self.user} voted in {self.poll}"


class Vote(models.Model):
    """One choice a voter picked."""

    voter = models.ForeignKey(Voter, on_delete=models.CASCADE, related_name="votes")
    choice = models.ForeignKey(Choice, on_delete=models.CASCADE, related_name="votes")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["voter", "choice"], name="one_vote_per_choice")]
