from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import BooleanField, ExpressionWrapper, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from apps.accounts.models import User
from apps.forums.services import client_ip

from . import notifications, services
from .forms import MessageForm, NewConversationForm
from .models import Conversation, Participant


def messaging_allowed(view):
    @login_required
    def wrapper(request, *args, **kwargs):
        if not request.user.can_use_messages:
            raise PermissionDenied
        return view(request, *args, **kwargs)

    wrapper.__name__ = view.__name__
    return wrapper


@messaging_allowed
def inbox(request):
    rows = (
        Participant.objects.filter(user=request.user, has_left=False)
        .select_related("conversation", "conversation__starter")
        .annotate(
            unread=ExpressionWrapper(
                Q(last_read_at__isnull=True) | Q(last_read_at__lt=F("conversation__last_message_at")),
                output_field=BooleanField(),
            )
        )
        .order_by("-conversation__last_message_at")
    )
    page = Paginator(rows, 30).get_page(request.GET.get("page"))
    return render(request, "messaging/inbox.html", {
        "page": page,
        "email_choices": User.MESSAGE_EMAILS,
    })


def _participant(request, pk):
    participant = (
        Participant.objects.filter(conversation_id=pk, user=request.user)
        .select_related("conversation").first()
    )
    if participant is None:
        raise Http404
    return participant


@messaging_allowed
def conversation(request, pk):
    participant = _participant(request, pk)
    convo = participant.conversation
    form = MessageForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        message = services.add_message(convo, request.user, form.cleaned_data["content"], ip=client_ip(request))
        return redirect(f"{request.path}?page=last#message-{message.pk}")
    messages_qs = convo.messages.select_related("author", "author__primary_group")
    page = Paginator(messages_qs, 20).get_page(request.GET.get("page") or "last")
    Participant.objects.filter(pk=participant.pk).update(last_read_at=timezone.now())
    others = convo.participants.exclude(pk=request.user.pk)
    return render(
        request, "messaging/conversation.html",
        {"convo": convo, "page": page, "form": form, "others": others},
    )


@messaging_allowed
def new_conversation(request):
    initial = {}
    if request.GET.get("to"):
        recipient = User.objects.filter(pk=request.GET["to"]).first()
        if recipient:
            initial["to"] = recipient.username
    form = NewConversationForm(request.POST or None, sender=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        convo = services.start_conversation(
            request.user, form.cleaned_data["to"], form.cleaned_data["title"],
            form.cleaned_data["content"], ip=client_ip(request),
        )
        return redirect("messaging:conversation", convo.pk)
    return render(request, "messaging/new.html", {"form": form})


@messaging_allowed
def leave(request, pk):
    if request.method != "POST":
        raise PermissionDenied
    participant = _participant(request, pk)
    participant.has_left = True
    participant.save(update_fields=["has_left"])
    return redirect("messaging:inbox")


@messaging_allowed
def email_settings(request):
    """How new messages are emailed to the member: at once, in a digest, or never."""
    if request.method != "POST":
        return redirect("messaging:inbox")
    frequency = request.POST.get("message_emails", "")
    if frequency in dict(User.MESSAGE_EMAILS):
        notifications.set_frequency(request.user, frequency)
        if frequency == notifications.OFF:
            messages.success(request, "New messages won't be emailed to you.")
        elif not request.user.email:
            messages.warning(request, "Saved, but your profile has no email address to send messages to.")
        elif frequency == notifications.IMMEDIATE:
            messages.success(request, "New messages will be emailed to you right away, "
                             "unless you're on the site to see them pop up.")
        else:
            label = dict(User.MESSAGE_EMAILS)[frequency].lower()
            messages.success(request, f"New messages will come in your {label}.")
    return redirect("messaging:inbox")


@csrf_exempt  # the signed link is the proof; mail apps' one-click unsubscribe POSTs without a CSRF token
def unsubscribe(request, token):
    """Stop message emails from an email link, without signing in."""
    member = notifications.read_token(token)
    if member is None:
        raise Http404
    done = member.message_emails == notifications.OFF
    if request.method == "POST":
        if not done:
            notifications.set_frequency(member, notifications.OFF)
        done = True
    return render(request, "messaging/unsubscribe.html", {"done": done})
