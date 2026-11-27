"""Reactions on posts: who gave which, summarised for the topic page."""
from collections import defaultdict

from .models import PostReaction, Reaction

NAMES_SHOWN = 12  # names listed when hovering a reaction


def can_react(user, post):
    return bool(user.is_authenticated and post.author_id != user.pk and not post.is_hidden)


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
    for post in posts:
        counts = by_post.get(post.pk, {})
        post.reaction_summary = sorted(
            ((kinds[rid], len(names), names[:NAMES_SHOWN], max(len(names) - NAMES_SHOWN, 0))
             for rid, names in counts.items()),
            key=lambda item: (-item[1], item[0].position),
        )
        post.my_reaction = mine.get(post.pk)
        post.can_react = can_react(user, post)
        post.reaction_choices = offered
    return posts


def toggle(post, user, reaction):
    """React with ``reaction``; the same one again takes it back. Returns the reaction now given, or None."""
    current = PostReaction.objects.filter(post=post, user=user).first()
    if current and current.reaction_id == reaction.pk:
        current.delete()
        return None
    if current:
        current.reaction = reaction
        current.save(update_fields=["reaction"])
    else:
        PostReaction.objects.create(post=post, user=user, reaction=reaction)
    return reaction
