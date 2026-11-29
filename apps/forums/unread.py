"""Which topics and forums a member hasn't read yet.

Works like IPB's read markers rather than storing a row per post:

- Posts older than the unread window (Site settings, default 30 days) and
  anything from before the member joined always count as read.
- "Mark all read" stores one ``ForumRead`` row with no forum; "Mark forum
  read" stores one per forum. Everything up to that time is read.
- Opening a topic stores a ``TopicRead`` with the time of the newest post the
  member has seen, but only while that says more than the markers above.

A topic is unread when its last post is newer than all of those. Guests see
everything as read.
"""

from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.pages import site_settings

from .models import Forum, ForumRead, Topic, TopicRead


def window_days():
    return max(int(site_settings.get().UNREAD_DAYS or 0), 1)


def window_start(now=None):
    return (now or timezone.now()) - timedelta(days=window_days())


class Tracker:
    """A member's read markers, loaded once per request."""

    def __init__(self, user):
        self.user = user
        self.active = bool(user and user.is_authenticated)
        self._topic_reads = {}
        if not self.active:
            return
        self.base = window_start()
        if user.date_joined and user.date_joined > self.base:
            self.base = user.date_joined
        self.forum_marks = {}
        for forum_id, read_at in ForumRead.objects.filter(user=user).values_list("forum_id", "read_at"):
            if forum_id is None:
                self.base = max(self.base, read_at)
            else:
                self.forum_marks[forum_id] = read_at

    def forum_cutoff(self, forum_id):
        mark = self.forum_marks.get(forum_id)
        return max(self.base, mark) if mark else self.base

    def load_topic_reads(self, topic_ids):
        wanted = [pk for pk in topic_ids if pk not in self._topic_reads]
        if self.active and wanted:
            found = dict(TopicRead.objects.filter(user=self.user, topic_id__in=wanted).values_list("topic_id", "read_at"))
            for pk in wanted:
                self._topic_reads[pk] = found.get(pk)

    def read_up_to(self, topic_id, forum_id):
        """Posts in the topic up to this time are read."""
        cutoff = self.forum_cutoff(forum_id)
        if topic_id not in self._topic_reads:
            self.load_topic_reads([topic_id])
        read_at = self._topic_reads.get(topic_id)
        return max(cutoff, read_at) if read_at else cutoff

    def is_unread(self, topic):
        if not self.active:
            return False
        return topic.last_post_at > self.read_up_to(topic.pk, topic.forum_id)

    def annotate(self, topics):
        """Set ``topic.is_unread`` on each topic, with one query for the lot."""
        topics = list(topics)
        if self.active:
            self.load_topic_reads([t.pk for t in topics if t.last_post_at > self.forum_cutoff(t.forum_id)])
        for topic in topics:
            topic.is_unread = self.is_unread(topic)
        return topics

    def unread_topics(self, forum_ids):
        """Visible unread topics in these forums, newest activity first.

        Only topics active since the earliest marker are fetched, so this stays
        a small query even on a large forum.
        """
        if not self.active:
            return Topic.objects.none()
        forum_ids = set(forum_ids)
        if not forum_ids:
            return Topic.objects.none()
        # Topics newer than the member-wide cutoff, minus the forums marked read since.
        candidates = Topic.objects.filter(forum_id__in=forum_ids, is_hidden=False, last_post_at__gt=self.base)
        later = Q()
        for forum_id, mark in self.forum_marks.items():
            if forum_id in forum_ids and mark > self.base:
                later |= Q(forum_id=forum_id, last_post_at__lte=mark)
        if later:
            candidates = candidates.exclude(later)
        rows = list(candidates.values_list("pk", "forum_id", "last_post_at"))
        self.load_topic_reads([pk for pk, _f, _t in rows])
        unread = [pk for pk, forum_id, last in rows if last > self.read_up_to(pk, forum_id)]
        return Topic.objects.filter(pk__in=unread)

    def unread_forum_ids(self, forum_ids):
        """Forums (from ``forum_ids``) with an unread topic in them or a subforum."""
        if not self.active:
            return set()
        direct = set(self.unread_topics(forum_ids).values_list("forum_id", flat=True).distinct())
        if not direct:
            return direct
        parents = dict(Forum.objects.values_list("pk", "parent_id"))
        result = set()
        for forum_id in direct:
            seen = set()
            while forum_id is not None and forum_id not in seen:
                seen.add(forum_id)
                result.add(forum_id)
                forum_id = parents.get(forum_id)
        return result


def first_unread_post(tracker, topic, posts):
    """The first post in ``posts`` the member hasn't read, or None."""
    if not tracker.active:
        return None
    return posts.filter(created_at__gt=tracker.read_up_to(topic.pk, topic.forum_id)).order_by("created_at", "pk").first()


def mark_topic_read(tracker, topic, up_to):
    """Remember the member has read ``topic`` up to the post time ``up_to``."""
    if not tracker.active or up_to is None:
        return
    if up_to <= tracker.read_up_to(topic.pk, topic.forum_id):
        return  # nothing new; the forum or site marker may already cover it
    user = tracker.user
    tracker._topic_reads[topic.pk] = up_to
    updated = TopicRead.objects.filter(user=user, topic=topic, read_at__lt=up_to).update(read_at=up_to)
    if not updated:
        TopicRead.objects.get_or_create(user=user, topic=topic, defaults={"read_at": up_to})


def descendants(forum):
    """``forum`` and every forum below it."""
    children = {}
    for pk, parent_id in Forum.objects.values_list("pk", "parent_id"):
        children.setdefault(parent_id, []).append(pk)
    found, todo = [], [forum.pk]
    while todo:
        pk = todo.pop()
        if pk not in found:
            found.append(pk)
            todo.extend(children.get(pk, []))
    return found


def mark_forum_read(user, forum, now=None):
    """Mark ``forum`` and its subforums read."""
    now = now or timezone.now()
    ids = descendants(forum)
    for forum_id in ids:
        ForumRead.objects.update_or_create(user=user, forum_id=forum_id, defaults={"read_at": now})
    TopicRead.objects.filter(user=user, topic__forum_id__in=ids, read_at__lte=now).delete()


def mark_all_read(user, now=None):
    now = now or timezone.now()
    ForumRead.objects.update_or_create(user=user, forum=None, defaults={"read_at": now})
    ForumRead.objects.filter(user=user, forum__isnull=False, read_at__lte=now).delete()
    TopicRead.objects.filter(user=user, read_at__lte=now).delete()


def prune(now=None):
    """Delete markers that no longer change anything: older than the unread window."""
    start = window_start(now)
    topics, _ = TopicRead.objects.filter(read_at__lt=start).delete()
    forums, _ = ForumRead.objects.filter(forum__isnull=False, read_at__lt=start).delete()
    return topics + forums
