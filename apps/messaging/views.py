from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import BooleanField, ExpressionWrapper, F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.models import User
from apps.forums.services import client_ip

from . import services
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
    return render(request, "messaging/inbox.html", {"page": page})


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
