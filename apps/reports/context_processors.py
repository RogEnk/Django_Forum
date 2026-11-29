def open_reports(request):
    """How many reports are waiting, for the Reports link moderators see in the header."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_forum_moderator:
        return {}

    def count():
        from .services import open_count

        return open_count()

    return {"open_report_count": count, "can_see_reports": True}
