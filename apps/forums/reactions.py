"""Reactions on posts: who gave which, summarised for the topic page."""
import logging
from collections import defaultdict

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.notifications import services as bell

from .consumers import user_group
from .models import PostReaction, Reaction

NAMES_SHOWN = 12  # names listed when hovering a reaction
MISSED_SHOWN = 4  # missed reactions popped up on the next visit

log = logging.getLogger(__name__)


def can_react(user, post):
    return bool(user.is_authenticated and post.author_id != user.pk and not post.is_hidden)


def allowed(reaction, forum):
    """Negative reactions can only be given in forums that allow them."""
    return reaction.value >= 0 or forum.allow_negative_reactions


def annotate(posts, user):
    """Give each post .reaction_summary [(reaction, count, names, others)], .my_reaction and .can_react."""
    posts = list(posts)
    by_post = defaultdict(lambda: defaultdict(list))
    mine = {}
    rows = (
        PostReaction.objects.filter(post__in=posts)
        .select_related("user")
        .order_by("-created_at")
        .values_list("post_id", "reaction_id", "user_id", "user__username")
    )
    for post_id, reaction_id, user_id, username in rows:
        by_post[post_id][reaction_id].append(username)
        if user.is_authenticated and user_id == user.pk:
            mine[post_id] = reaction_id
    kinds = {r.pk: r for r in Reaction.objects.all()}
    offered = [r for r in kinds.values() if r.is_active]
    positive_only = [r for r in offered if r.value >= 0]
    for post in posts:
        counts = by_post.get(post.pk, {})
        post.reaction_summary = sorted(
            ((kinds[rid], len(names), names[:NAMES_SHOWN], max(len(names) - NAMES_SHOWN, 0))
             for rid, names in counts.items()),
            key=lambda item: (-item[1], item[0].position),
        )
        post.my_reaction = mine.get(post.pk)
        post.can_react = can_react(user, post)
        post.reaction_choices = offered if post.topic.forum.allow_negative_reactions else positive_only
    return posts


def toggle(post, user, reaction):
    """React with ``reaction``; the same one again takes it back. Returns the reaction now given, or None."""
    current = PostReaction.objects.filter(post=post, user=user).first()
    if current and current.reaction_id == reaction.pk:
        current.delete()
        return None
    if current:
        current.reaction = reaction
        current.created_at = timezone.now()  # a changed reaction counts as new for pop-ups
        current.save(update_fields=["reaction", "created_at"])
    else:
        PostReaction.objects.create(post=post, user=user, reaction=reaction)
    return reaction


def as_notification(post, user, reaction):
    return {
        "type": "reaction",
        "username": user.username,
        "reaction": reaction.name,
        "image": reaction.image_url,
        "topic": post.topic.title,
        "url": post.get_absolute_url(),
    }


def mark_seen(user_id):
    get_user_model().objects.filter(pk=user_id).update(reactions_seen_at=timezone.now())


def missed(user):
    """Reactions to ``user``'s posts since their last pop-up, newest last; marks them seen.

    Returns (notifications, how many more there were).
    """
    now = timezone.now()
    since = user.reactions_seen_at
    get_user_model().objects.filter(pk=user.pk).update(reactions_seen_at=now)
    user.reactions_seen_at = now
    if since is None:  # first visit since this feature: don't replay old reactions
        return [], 0
    rows = (
        PostReaction.objects.filter(post__author=user, created_at__gt=since, created_at__lte=now)
        .exclude(user=user)
        .select_related("user", "reaction", "post__topic")
        .order_by("-created_at")
    )
    total = rows.count()
    shown = [as_notification(r.post, r.user, r.reaction) for r in rows[:MISSED_SHOWN]]
    return shown[::-1], max(total - MISSED_SHOWN, 0)


def bell_key(post, user):
    return f"reaction:{post.pk}:{user.pk}"


def withdraw(post, user):
    """A reaction taken back: take its unread bell line back too."""
    if post.author_id:
        bell.withdraw(post.author_id, bell_key(post, user))


def notify_author(post, user, reaction):
    """Pop up "user reacted" on every page the post's author has open. Best effort."""
    if not post.author_id or post.author_id == user.pk:
        return
    try:
        _pop_up(post, user, reaction)
    finally:
        _bell(post, user, reaction)


def _pop_up(post, user, reaction):
    layer = get_channel_layer()
    if layer is None:
        return
    notification = as_notification(post, user, reaction)
    try:
        async_to_sync(layer.group_send)(
            user_group(post.author_id), {"type": "notify", "notification": notification}
        )
    except Exception:  # a pop-up is never worth failing the reaction over
        log.warning("Could not send reaction notification", exc_info=True)


def _bell(post, user, reaction):
    # One line per member and post: changing the reaction replaces it.
    bell.notify(
        post.author_id, "reaction", f"reacted {reaction.name} to your post in", post.get_absolute_url(),
        where=post.topic.title, actor=user, image=reaction.image_url, key=bell_key(post, user), bump=False,
    )
