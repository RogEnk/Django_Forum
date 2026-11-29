from django import forms
from django.utils import timezone

from .models import MAX_CHOICES, MAX_QUESTIONS


class PollForm(forms.Form):
    """A poll's title, settings and questions.

    Questions aren't Django fields: the page shows as many as are filled in
    plus a spare, and poll-form.js adds more. Each question posts
    ``q<n>-text``, ``q<n>-choices`` (one choice per line) and ``q<n>-multiple``.
    """

    title = forms.CharField(
        label="Poll title", max_length=255, required=False,
        help_text="Leave empty to use the topic's title.",
    )
    close_at = forms.DateTimeField(
        label="Close voting on", required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        help_text="Optional. Members can't vote after this time.",
    )
    public_votes = forms.BooleanField(
        label="Show who voted for each choice", required=False,
    )

    def __init__(self, *args, poll=None, required=False, **kwargs):
        self.poll = poll
        self.poll_required = required
        if poll is not None and not kwargs.get("initial"):
            kwargs["initial"] = {
                "title": poll.title,
                "close_at": timezone.localtime(poll.close_at) if poll.close_at else None,
                "public_votes": poll.public_votes,
            }
        super().__init__(*args, **kwargs)
        self.questions = self._read_questions()
        self.question_errors = {}

    def _read_questions(self):
        """The questions as typed, for showing the form again."""
        if self.is_bound:
            rows = []
            for n in range(MAX_QUESTIONS):
                text = (self.data.get(self.add_prefix(f"q{n}-text")) or "").strip()
                choices = self.data.get(self.add_prefix(f"q{n}-choices")) or ""
                multiple = bool(self.data.get(self.add_prefix(f"q{n}-multiple")))
                if text or choices.strip():
                    rows.append({"text": text, "choices": choices, "multiple": multiple})
            return rows
        if self.poll is not None:
            return [
                {"text": q.text, "multiple": q.multiple,
                 "choices": "\n".join(c.text for c in q.choices.all())}
                for q in self.poll.questions.all()
            ]
        return []

    @property
    def question_rows(self):
        """Filled questions plus one spare, numbered for the field names."""
        rows = list(self.questions)
        if len(rows) < MAX_QUESTIONS:
            rows.append({"text": "", "choices": "", "multiple": False})
        return [
            dict(row, n=n, prefix=self.add_prefix(f"q{n}"), errors=self.question_errors.get(n, []))
            for n, row in enumerate(rows)
        ]

    @property
    def max_questions(self):
        return MAX_QUESTIONS

    @property
    def has_poll(self):
        """Whether anything poll-like was filled in (the new-topic form's poll is optional)."""
        return bool(self.questions)

    def clean_close_at(self):
        value = self.cleaned_data.get("close_at")
        unchanged = self.poll is not None and value == self.poll.close_at
        if value and not unchanged and value <= timezone.now():
            raise forms.ValidationError("Pick a time in the future, or leave it empty.")
        return value

    def clean(self):
        cleaned = super().clean()
        if not self.questions:
            if self.poll_required:
                raise forms.ValidationError("Add at least one question with its choices.")
            cleaned["questions"] = []
            return cleaned
        questions = []
        for n, row in enumerate(self.questions):
            problems = []
            choices = [line.strip()[:255] for line in row["choices"].splitlines() if line.strip()]
            if not row["text"]:
                problems.append("Write the question.")
            if len(choices) < 2:
                problems.append("Give at least two choices, one per line.")
            if len(choices) > MAX_CHOICES:
                problems.append(f"A question can have at most {MAX_CHOICES} choices.")
            if problems:
                self.question_errors[n] = problems
            questions.append({"text": row["text"][:255], "multiple": row["multiple"], "choices": choices})
        if self.question_errors:
            raise forms.ValidationError("Some poll questions need fixing.")
        cleaned["questions"] = questions
        return cleaned
