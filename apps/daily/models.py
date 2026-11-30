from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

QUOTE = "quote"
JOKE = "joke"
KINDS = [(QUOTE, "Quote"), (JOKE, "Joke")]


class DailyItem(models.Model):
    """A quote or a joke in the daily rotation."""

    BUNDLED = "bundled"
    OWN = "own"
    ICANHAZDADJOKE = "icanhazdadjoke"
    SOURCES = [
        (BUNDLED, "Djangora collection"),
        (OWN, "Added here"),
        (ICANHAZDADJOKE, "icanhazdadjoke.com"),
    ]

    kind = models.CharField(max_length=10, choices=KINDS)
    text = models.TextField(help_text="The quote, or the joke's setup. A line or two reads best.")
    punchline = models.CharField(
        max_length=500, blank=True,
        help_text="Jokes only: kept hidden until the reader clicks \"Tell me\". Empty: the text is the whole joke.",
    )
    author = models.CharField(max_length=255, blank=True, help_text="Quotes: who said it. Shown under the quote.")
    source = models.CharField(max_length=20, choices=SOURCES, default=OWN, editable=False)
    source_id = models.CharField(max_length=100, blank=True, editable=False)
    is_active = models.BooleanField(default=True, help_text="Include it in the daily rotation.")
    last_shown_on = models.DateField(
        null=True, blank=True, editable=False,
        help_text="Items not shown for longest come up first, so nothing repeats until all have had a turn.",
    )
    times_shown = models.PositiveIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["kind", "-created_at"]
        verbose_name = "quote or joke"
        verbose_name_plural = "quotes and jokes"
        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_id"], condition=~models.Q(source_id=""), name="daily_item_source_unique"
            ),
        ]

    def __str__(self):
        return self.text[:60]


class DailyPick(models.Model):
    """Which item is the quote or joke of a given day, so everyone sees the same one all day."""

    day = models.DateField()
    kind = models.CharField(max_length=10, choices=KINDS)
    item = models.ForeignKey(DailyItem, on_delete=models.CASCADE, related_name="picks")

    class Meta:
        ordering = ["-day", "kind"]
        constraints = [models.UniqueConstraint(fields=["day", "kind"], name="daily_pick_one_per_day")]

    def __str__(self):
        return f"{self.get_kind_display()} of {self.day}"


class DailyPost(models.Model):
    """Posts the quote or joke of the day to the forum once a day."""

    NEW_TOPIC = "topic"
    REPLY = "reply"
    WHERE = [
        (NEW_TOPIC, "A new topic each day in a forum"),
        (REPLY, "A new reply each day in one topic"),
    ]

    kind = models.CharField(max_length=10, choices=KINDS, default=JOKE)
    where = models.CharField(max_length=10, choices=WHERE, default=NEW_TOPIC)
    forum = models.ForeignKey(
        "forums.Forum", null=True, blank=True, on_delete=models.CASCADE, related_name="+",
        help_text="For a new topic each day: the forum it goes in.",
    )
    topic = models.ForeignKey(
        "forums.Topic", null=True, blank=True, on_delete=models.CASCADE, related_name="+",
        help_text="For a reply each day: the topic it goes in. Its ID is in the address: /topic/ID-...",
    )
    poster = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+",
        help_text="The member it's posted as, for example a bot account made for this.",
    )
    title = models.CharField(
        max_length=200, default="{kind} of the day: {date}",
        help_text="New topics only. {kind} becomes Quote or Joke, {date} today's date.",
    )
    hour = models.PositiveSmallIntegerField(
        default=8, choices=[(h, f"{h:02d}:00") for h in range(24)],
        help_text="Posts at or after this hour (site time zone). Needs the hourly digest job.",
    )
    is_active = models.BooleanField(default=True)
    last_posted_on = models.DateField(null=True, blank=True, editable=False)
    last_post = models.ForeignKey(
        "forums.Post", null=True, blank=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )

    class Meta:
        ordering = ["kind", "hour"]
        verbose_name = "daily post"
        verbose_name_plural = "daily posts"

    def __str__(self):
        place = self.forum if self.where == self.NEW_TOPIC else self.topic
        return f"{self.get_kind_display()} of the day in {place}"

    def clean(self):
        errors = {}
        if self.where == self.NEW_TOPIC:
            if not self.forum_id:
                errors["forum"] = "Pick the forum for the daily topics."
            elif self.forum.is_category:
                errors["forum"] = "That's a category. Pick a forum inside it."
        elif not self.topic_id:
            errors["topic"] = "Pick the topic the daily replies go in."
        if not self.poster_id:
            errors["poster"] = "Pick the member it's posted as."
        if errors:
            raise ValidationError(errors)
