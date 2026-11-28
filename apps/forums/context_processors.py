from . import reactions


def missed_reactions(request):
    """Reactions to the member's posts while they were away, popped up on the page."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}

    def load():
        shown, more = reactions.missed(user)
        return {"items": shown, "more": more}

    return {"missed_reactions": load}
