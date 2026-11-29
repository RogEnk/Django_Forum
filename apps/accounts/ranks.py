"""Member ranks (by post count) and the reputation bar (by reactions to posts).

``annotate(members)`` gives each member ``.rank`` and ``.reputation`` for the
templates, using one query for the reputation of all of them.
"""
from bisect import bisect_right
from dataclasses import dataclass

from django.db.models import F, Q, Sum

from .models import Rank, ReputationLevel


@dataclass
class Reputation:
    points: int
    name: str        # level reached, or "Neutral"
    sign: str        # "plus", "minus" or "" (nothing reached yet)
    level: int       # levels reached on this side
    segments: int    # bar segments on this side (the top level replaces the bar)
    is_top: bool     # reached the highest (crown) or lowest (evil) level
    scope: str = ""  # forum name when this is reputation earned only in that forum

    @property
    def cells(self):
        """One bool per bar segment: lit or not."""
        return [i < self.level for i in range(self.segments)]


def active_set_id(ranks):
    return next((r.rank_set_id for r in ranks if r.rank_set and r.rank_set.is_active), None)


def rank_for(member, ranks):
    """The member's rank: an admin's pick, else the highest their post count reaches.

    ``ranks`` are those of the rank theme in use, ordered by posts, plus any
    picked by an admin from another theme.
    """
    if member.rank_override_id:
        return next((r for r in ranks if r.pk == member.rank_override_id), None)
    active = active_set_id(ranks)
    reached = [r for r in ranks if r.rank_set_id == active and r.posts <= member.post_count]
    return reached[-1] if reached else None


def reputation_for(points, levels):
    """Where ``points`` falls on the bar. ``levels`` is ordered by points."""
    good = [lv for lv in levels if lv.points > 0]
    bad = [lv for lv in reversed(levels) if lv.points < 0]  # -5, -15, ...
    if points > 0:
        side, sign = good, "plus"
        level = bisect_right([lv.points for lv in good], points)
    elif points < 0:
        side, sign = bad, "minus"
        level = bisect_right([-lv.points for lv in bad], -points)
    else:
        side, sign, level = good, "", 0
    # The bar has a segment for each level but the last: reaching that one
    # turns the whole bar into the crown (or the evil bar).
    segments = max(max(len(good), len(bad)) - 1, 1)
    is_top = bool(side) and level == len(side)
    name = side[level - 1].name if level else "Neutral"
    return Reputation(points, name, sign if level else "", min(level, segments), segments, is_top)


def reputation_points(member_ids, forum=None):
    """{member id: net reputation} from the values of reactions to their posts.

    Site-wide reputation leaves out forums whose reputation counts only there;
    pass such a ``forum`` to get the reputation earned in it instead.
    """
    from apps.forums.models import PostReaction

    rows = PostReaction.objects.filter(post__author_id__in=member_ids)
    if forum is not None and forum.separate_reputation:
        rows = rows.filter(post__topic__forum=forum)
    else:
        rows = rows.exclude(post__topic__forum__separate_reputation=True)
    rows = (
        rows.exclude(user_id=F("post__author_id"))  # imported data may hold reactions to your own posts
        .values("post__author_id")
        .annotate(points=Sum("reaction__value"))
        .values_list("post__author_id", "points")
    )
    return {pk: points or 0 for pk, points in rows}


def annotate(members, forum=None):
    """Set ``.rank`` and ``.reputation`` on each member (duplicates are fine).

    In a ``forum`` whose reputation counts only there, ``.reputation`` is the
    one earned in that forum.
    """
    members = [m for m in members if m is not None]
    if not members:
        return
    overrides = {m.rank_override_id for m in members if m.rank_override_id}
    ranks = list(
        Rank.objects.filter(Q(rank_set__is_active=True) | Q(pk__in=overrides))
        .select_related("rank_set").order_by("posts")
    )
    levels = list(ReputationLevel.objects.all())
    points = reputation_points({m.pk for m in members}, forum)
    scope = forum.name if forum is not None and forum.separate_reputation else ""
    for member in members:
        member.rank = rank_for(member, ranks)
        member.rank_title = member.rank.title_for(member.gender) if member.rank else ""
        member.reputation = reputation_for(points.get(member.pk, 0), levels)
        member.reputation.scope = scope
