from django import forms

from apps.accounts.models import User
from apps.forums.forms import ContentField


class RecipientsField(forms.CharField):
    """Comma-separated member names, resolved to users ignoring case."""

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
