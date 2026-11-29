"""Moderator tools that move posts between topics: merge, split and move posts.

Posts keep their ids, so quote links (``/post/<id>/``), reactions, attachments
and messages of the day follow them. Old links to a post's former topic
(``?comment=<id>``, as in mention pop-ups and IPB links) are sent on by the
topic view, and a merged topic leaves a ``TopicRedirect`` so its old address
still works.

Read markers: a member who had read all of the moved posts doesn't see them as
unread again in their new topic, and posts they hadn't read stay unread.
"""

import re

from django.db import transaction
from django.db.models import F, Max

from . import unread
from .models import Forum, Post, Topic, TopicRead, TopicRedirect, TopicSubscription
from .services import recount_forum, recount_topic

_TOPIC_LINK_RE = re.compile(r"/topic/(\d+)")


def find_topic(text):
    """The topic a moderator pasted: a link to it, or its number. None if not found."""
    text = (text or "").strip()
    match = _TOPIC_LINK_RE.search(text)
    pk = match.group(1) if match else (text.lstrip("#") if text.lstrip("#").isdigit() else None)
    if pk is None:
        return None
    topic = Topic.objects.select_related("forum").filter(pk=int(pk)).first()
    if topic is None:
        redirect = TopicRedirect.objects.select_related("topic__forum").filter(old_topic_id=int(pk)).first()
        topic = redirect.topic if redirect else None
    return topic


def set_first_post(topic):
    """Make the topic's oldest post its first post, and take the topic's author and date from it."""
    posts = topic.posts.order_by("created_at", "pk")
    first = posts.filter(is_hidden=False).first() or posts.first()
    if first is None:
        return
    topic.posts.filter(is_first_post=True).exclude(pk=first.pk).update(is_first_post=False)
    if not first.is_first_post:
        Post.objects.filter(pk=first.pk).update(is_first_post=True)
    topic.author_id = first.author_id
    topic.author_name = first.author_name
    topic.created_at = first.created_at
    topic.save(update_fields=["author", "author_name", "created_at"])


def _plan_reads(groups):
    """How far each member will have read the topic these groups of posts end up in.

    ``groups`` is a list of (topic the posts come from, newest of those posts).
    Only members with a read marker on one of those topics need a new one; the
    rest are covered by their forum and site markers. The new marker is the
    earliest point a member stopped reading any group they hadn't finished, so
    no unread post counts as read; if they had read everything, it's the newest
    post.
    """
    groups = [(topic, newest) for topic, newest in groups if newest]
    if not groups:
        return {}
    topic_ids = [topic.pk for topic, _ in groups]
    user_ids = set(TopicRead.objects.filter(topic_id__in=topic_ids).values_list("user_id", flat=True))
    from apps.accounts.models import User

    plan = {}
    for user in User.objects.filter(pk__in=user_ids):
        tracker = unread.Tracker(user)
        tracker.load_topic_reads(topic_ids)
        stops = []
        for topic, newest in groups:
            read_up_to = tracker.read_up_to(topic.pk, topic.forum_id)
            if newest > read_up_to:
                stops.append(read_up_to)
        plan[user.pk] = min(stops) if stops else max(newest for _, newest in groups)
    return plan


def _apply_reads(plan, topic):
    for user_id, read_at in plan.items():
        TopicRead.objects.update_or_create(user_id=user_id, topic=topic, defaults={"read_at": read_at})


def _newest(posts):
    return posts.aggregate(newest=Max("created_at"))["newest"]


@transaction.atomic
def merge_topics(source, target, title=None):
    """Move every post of ``source`` into ``target`` and remove ``source``. Returns ``target``."""
    if source.pk == target.pk:
        raise ValueError("Pick a different topic to merge with.")
    plan = _plan_reads([(source, _newest(source.posts.all())), (target, _newest(target.posts.all()))])
    source_forum = source.forum

    source.posts.update(topic=target)
    # Followers of the old topic now follow the merged one (unless they already do).
    already = TopicSubscription.objects.filter(topic=target).values_list("user_id", flat=True)
    TopicSubscription.objects.filter(topic=source).exclude(user_id__in=list(already)).update(topic=target)
    # Old links to this topic, and to topics merged into it before, lead to the merged topic.
    TopicRedirect.objects.filter(topic=source).update(topic=target)
    TopicRedirect.objects.update_or_create(old_topic_id=source.pk, defaults={"topic": target})

    # The old topic's poll comes along, unless the merged topic has its own.
    from apps.polls.models import Poll

    if not Poll.objects.filter(topic=target).exists():
        Poll.objects.filter(topic=source).update(topic=target)

    Topic.objects.filter(pk=target.pk).update(view_count=F("view_count") + source.view_count)
    source.delete()
    target.refresh_from_db()
    if title and title.strip():
        target.title = title.strip()[:255]
        target.save(update_fields=["title"])
    set_first_post(target)
    recount_topic(target)
    recount_forum(target.forum)
    if source_forum.pk != target.forum_id:
        recount_forum(source_forum)
    _apply_reads(plan, target)
    return target


@transaction.atomic
def move_posts(source, post_ids, target=None, title=None, forum=None):
    """Move some of ``source``'s posts into ``target``, or into a new topic called ``title`` in ``forum``.

    Returns the topic the posts went to. Moving every post into another topic
    is a merge.
    """
    posts = source.posts.filter(pk__in=post_ids)
    count = posts.count()
    if not count:
        raise ValueError("Select the posts to move first.")
    if target is not None and target.pk == source.pk:
        raise ValueError("Pick a different topic to move the posts to.")
    all_posts = count == source.posts.count()
    if all_posts and target is not None:
        return merge_topics(source, target)
    if all_posts:
        raise ValueError("Leave at least one post behind. To move the whole topic, use Move or Merge.")
    newest = _newest(posts)

    if target is None:
        title = (title or "").strip()
        if not title:
            raise ValueError("Give the new topic a title.")
        if forum is None or forum.is_category:
            raise ValueError("Pick a forum for the new topic.")
        first = posts.order_by("created_at", "pk").first()
        plan = _plan_reads([(source, newest)])
        target = Topic.objects.create(
            forum=forum, title=title[:255], author=first.author, author_name=first.author_name,
            created_at=first.created_at, last_post_at=newest,
        )
    else:
        plan = _plan_reads([(source, newest), (target, _newest(target.posts.all()))])

    posts.update(topic=target)
    for topic in (source, target):
        set_first_post(topic)
        recount_topic(topic)
    forums = {source.forum_id, target.forum_id}
    for forum_obj in Forum.objects.filter(pk__in=forums):
        recount_forum(forum_obj)
    _apply_reads(plan, target)
    return target
