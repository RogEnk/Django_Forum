from . import reactions


def missed_reactions(request):
    """Reactions to the member's posts, and private messages, that arrived while
    they were away, popped up on the page."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    def load():
        from apps.messaging import notifications

        shown, more = reactions.missed(user)
        data = {"items": shown, "more": more}
        if user.can_use_messages:
            data["messages"], data["more_messages"] = notifications.missed(user)
        return data

    return {"missed_reactions": load}
