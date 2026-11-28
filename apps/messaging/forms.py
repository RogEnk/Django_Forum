from django import forms
from django.urls import reverse_lazy

from apps.accounts.models import User
from apps.forums.forms import ContentField


class RecipientsField(forms.CharField):
    """Comma-separated member names, resolved to users ignoring case.

    The box suggests member names as you type (static/js/member-lookup.js).
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.widget.attrs.update({
            "data-member-lookup": reverse_lazy("messaging:lookup"),
            "autocomplete": "off",
            "spellcheck": "false",
        })

    def clean(self, value):
        names = [n.strip() for n in (super().clean(value) or "").split(",") if n.strip()]
        if not names:
            raise forms.ValidationError("Add at least one member.")
        users, missing = [], []
        for name in dict.fromkeys(names):
            user = User.objects.filter(username__iexact=name, is_active=True).first()
            (users.append(user) if user else missing.append(name))
        if missing:
            raise forms.ValidationError(f"No member called: {', '.join(missing)}")
        return users


class NewConversationForm(forms.Form):
    to = RecipientsField(label="To", help_text="Member names, separated by commas.")
    title = forms.CharField(max_length=255, label="Subject")
    content = ContentField()

    def __init__(self, *args, sender=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.sender = sender

    def clean_to(self):
        users = [u for u in self.cleaned_data["to"] if u != self.sender]
        if not users:
            raise forms.ValidationError("Add at least one other member.")
        blocked = [u.username for u in users if not u.can_use_messages]
        if blocked:
            raise forms.ValidationError(f"Can't receive messages: {', '.join(blocked)}")
        return users


class MessageForm(forms.Form):
    content = ContentField()


class AddMembersForm(forms.Form):
    """The conversation starter adds more members to it."""

    members = RecipientsField(label="Add members", help_text="Member names, separated by commas.")
    show_earlier = forms.BooleanField(
        required=False, label="Let them read the earlier messages",
        help_text="Otherwise they only see messages from now on.",
    )

    def __init__(self, *args, conversation=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.conversation = conversation

    def clean_members(self):
        already = set(
            self.conversation.participant_set.filter(has_left=False).values_list("user_id", flat=True)
        )
        users = [u for u in self.cleaned_data["members"] if u.pk not in already]
        if not users:
            raise forms.ValidationError("They're already in this conversation.")
        blocked = [u.username for u in users if not u.can_use_messages]
        if blocked:
            raise forms.ValidationError(f"Can't receive messages: {', '.join(blocked)}")
        return users
