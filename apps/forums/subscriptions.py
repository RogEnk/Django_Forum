"""Following topics: members get new replies by email, at once or in a digest.

Immediate emails go out when a reply is posted. To avoid a flood from a busy
topic, a member gets one email per topic until they have opened it again.

Daily and weekly digests are sent by ``manage.py send_topic_digests``, which
the server runs every hour (see docs/DEPLOY.md). Each run sends whatever is
due, so a missed run is caught up by the next one.
"""

import html
import logging
import re
from datetime import datetime, time, timedelta

from django.core import signing
from django.core.mail import EmailMessage, get_connection
from django.db.models import F, Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags
from django.utils.text import Truncator

from apps.notifications import services as bell
from apps.pages import site_settings

from . import permissions
from .models import TopicSubscription

log = logging.getLogger(__name__)

TOKEN_SALT = "apps.forums.subscriptions.unsubscribe"
DIGEST_POSTS_PER_TOPIC = 5

_QUOTE_RE = re.compile(r"<blockquote\b[^>]*>(?:(?!<blockquote\b).)*?</blockquote>", re.S | re.I)
_BREAK_RE = re.compile(r"<(?:br|/p|/div|/li|/h\d)\b[^>]*>", re.I)


# Following and unfollowing ------------------------------------------------

def follow(user, topic, frequency):
    """Follow ``topic`` (or change how), and return the subscription."""
    if frequency not in dict(TopicSubscription.FREQUENCIES):
        raise ValueError(f"Unknown frequency: {frequency}")
    now = timezone.now()
    sub, created = TopicSubscription.objects.get_or_create(
        user=user, topic=topic, defaults={"frequency": frequency, "created_at": now, "last_seen_at": now},
    )
    if not created and sub.frequency != frequency:
        sub.frequency = frequency
        # Immediate: email the next reply. Digest: start from now, not from
        # replies already emailed one by one.
        sub.last_sent_at = None if frequency == TopicSubscription.IMMEDIATE else now
        sub.last_seen_at = now
        sub.save(update_fields=["frequency", "last_sent_at", "last_seen_at"])
    return sub


def unfollow(user, topic):
    TopicSubscription.objects.filter(user=user, topic=topic).delete()


def mark_seen(user, topic):
    """The member opened the topic, so the next reply may be emailed again."""
    if user.is_authenticated:
        TopicSubscription.objects.filter(user=user, topic=topic).update(last_seen_at=timezone.now())


# Unsubscribe links (work without signing in) ------------------------------

def unsubscribe_token(sub):
    return signing.dumps(["topic", sub.pk, sub.user_id], salt=TOKEN_SALT, compress=True)


def unsubscribe_all_token(user):
    return signing.dumps(["all", user.pk], salt=TOKEN_SALT, compress=True)


def read_token(token):
    """("topic", subscription or None) or ("all", user or None); None if the link is bad."""
    from apps.accounts.models import User

    try:
        data = signing.loads(token, salt=TOKEN_SALT)
    except signing.BadSignature:
        return None
    if data[:1] == ["topic"] and len(data) == 3:
        return "topic", TopicSubscription.objects.select_related("topic", "user").filter(
            pk=data[1], user_id=data[2]).first()
    if data[:1] == ["all"] and len(data) == 2:
        return "all", User.objects.filter(pk=data[1]).first()
    return None


# Building emails ------------------------------------------------------------

def absolute(path):
    return f"{site_settings.get().SITE_URL}{path}"


def excerpt(content, length):
    """Plain text from a post's HTML, without the posts it quotes."""
    text = content or ""
    while True:
        stripped = _QUOTE_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    text = html.unescape(strip_tags(_BREAK_RE.sub("\n", text)))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = "\n".join(line for line in lines if line)
    if not text and "<img" in (content or ""):
        text = "[picture]"
    return Truncator(text).chars(length)


def sending_emails():
    """False when member emails are switched off (TOPIC_EMAILS=off)."""
    return site_settings.get().TOPIC_EMAILS in ("all", "staff")


def may_email(user):
    if not (user.is_active and user.email):
        return False
    mode = site_settings.get().TOPIC_EMAILS
    if mode == "all":
        return True
    if mode == "staff":
        return user.is_staff or user.is_superuser
    return False


def can_receive(user, topic):
    return may_email(user) and not topic.is_hidden and permissions.can(user, "read", topic.forum)


def build_email(user, subject, body, unsubscribe_url):
    return EmailMessage(
        subject=" ".join(subject.split()),
        body=body,
        from_email=site_settings.get().DEFAULT_FROM_EMAIL,
        to=[user.email],
        headers={
            # Lets mail apps show their own "Unsubscribe" button (one click, RFC 8058).
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            "Auto-Submitted": "auto-generated",
        },
    )


def send_emails(messages):
    """Send ``messages`` over one connection. Returns True when they all went."""
    if not messages:
        return True
    try:
        get_connection().send_messages(messages)
    except Exception:  # noqa: BLE001 - a mail problem must never break posting
        log.exception("Couldn't send %d email(s)", len(messages))
        return False
    return True


def _common(user):
    return {
        "user": user,
        "SITE_NAME": site_settings.get().SITE_NAME,
        "manage_url": absolute(reverse("forums:followed")),
    }


# The notification bell --------------------------------------------------------

def bell_key(topic):
    return f"topic:{topic.pk}"


def bell_reply(post):
    """A line in the bell for everyone following the topic, however often they get emails.

    Unread replies to one topic are one line ("bob replied to Jokes +2 more"),
    linking to the first of them; opening the topic marks it read.
    """
    topic = post.topic
    if post.is_hidden or topic.is_hidden:
        return 0
    subs = TopicSubscription.objects.filter(topic=topic).exclude(user_id=post.author_id).select_related("user")
    sent = 0
    for sub in subs:
        if not sub.user.is_active or not permissions.can(sub.user, "read", topic.forum):
            continue
        bell.notify(
            sub.user, "reply", "replied to", post.get_absolute_url(),
            where=topic.title, actor=post.author, key=bell_key(topic),
        )
        sent += 1
    return sent


# Immediate emails -----------------------------------------------------------

def notify_reply(post):
    """Email the reply to members who follow the topic immediately."""
    if not sending_emails():
        return 0
    topic = post.topic
    subs = (
        TopicSubscription.objects.filter(topic=topic, frequency=TopicSubscription.IMMEDIATE)
        .filter(Q(last_sent_at__isnull=True) | Q(last_seen_at__gte=F("last_sent_at")))
        .exclude(user_id=post.author_id)
        .select_related("user")
    )
    messages, sent = [], []
    for sub in subs:
        if not can_receive(sub.user, topic):
            continue
        unsubscribe_url = absolute(reverse("forums:unsubscribe", args=[unsubscribe_token(sub)]))
        context = {
            **_common(sub.user),
            "topic": topic,
            "post": post,
            "excerpt": excerpt(post.content, 1000),
            "post_url": absolute(post.get_absolute_url()),
            "unsubscribe_url": unsubscribe_url,
        }
        messages.append(build_email(
            sub.user,
            render_to_string("forums/email/reply_subject.txt", context),
            render_to_string("forums/email/reply.txt", context),
            unsubscribe_url,
        ))
        sent.append(sub.pk)
    if send_emails(messages):
        TopicSubscription.objects.filter(pk__in=sent).update(last_sent_at=timezone.now())
        return len(sent)
    return 0


# Digests ----------------------------------------------------------------------

def last_digest_time(frequency, now=None):
    """When the most recent daily or weekly digest was due, in the site's time zone."""
    site = site_settings.get()
    local = timezone.localtime(now or timezone.now())
    day = local.date()
    if local.time() < time(site.DIGEST_HOUR):
        day -= timedelta(days=1)
    if frequency == TopicSubscription.WEEKLY:
        day -= timedelta(days=(day.weekday() - site.DIGEST_WEEKDAY) % 7)
    return timezone.make_aware(datetime.combine(day, time(site.DIGEST_HOUR)))


def send_digests(frequency, now=None, report=log.info):
    """Send every digest of ``frequency`` that is due. Returns how many emails went."""
    now = now or timezone.now()
    due_since = last_digest_time(frequency, now)
    due = (
        TopicSubscription.objects.filter(frequency=frequency)
        .filter(Q(last_sent_at__isnull=True) | Q(last_sent_at__lt=due_since))
        .select_related("user", "topic__forum")
        .order_by("user_id", "-topic__last_post_at")
    )
    by_user = {}
    for sub in due:
        by_user.setdefault(sub.user_id, []).append(sub)
    if not by_user:
        report(f"{frequency} digests: none due")
        return 0

    emails = 0
    sending = sending_emails()
    for subs in by_user.values():
        user = subs[0].user
        items = []
        if sending and may_email(user):
            for sub in subs:
                item = _digest_item(sub, user, now)
                if item:
                    items.append(item)
        if items:
            unsubscribe_url = absolute(reverse("forums:unsubscribe", args=[unsubscribe_all_token(user)]))
            context = {
                **_common(user),
                "frequency": frequency,
                "items": items,
                "reply_count": sum(item["count"] for item in items),
                "unsubscribe_url": unsubscribe_url,
            }
            message = build_email(
                user,
                render_to_string("forums/email/digest_subject.txt", context),
                render_to_string("forums/email/digest.txt", context),
                unsubscribe_url,
            )
            if not send_emails([message]):
                continue  # try again next run
            emails += 1
        # Nothing new, or sent: either way these replies are done with.
        TopicSubscription.objects.filter(pk__in=[s.pk for s in subs]).update(last_sent_at=now)
    report(f"{frequency} digests: sent {emails} email(s) to {len(by_user)} member(s) due")
    return emails


def _digest_item(sub, user, now):
    topic = sub.topic
    if not can_receive(user, topic):
        return None
    since = sub.last_sent_at or sub.created_at
    posts = (
        topic.posts.filter(is_hidden=False, created_at__gt=since, created_at__lte=now)
        .exclude(author_id=user.pk)
        .order_by("created_at", "pk")
    )
    count = posts.count()
    if not count:
        return None
    shown = list(posts[:DIGEST_POSTS_PER_TOPIC])
    for post in shown:
        post.excerpt = excerpt(post.content, 300)
    return {
        "topic": topic,
        "count": count,
        "posts": shown,
        "more": count - len(shown),
        "url": absolute(shown[0].get_absolute_url()),
        "unsubscribe_url": absolute(reverse("forums:unsubscribe", args=[unsubscribe_token(sub)])),
    }
