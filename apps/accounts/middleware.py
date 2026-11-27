from datetime import timedelta

from django.utils import timezone

# How often a signed-in member's "last active" time is saved, at most.
TOUCH_EVERY = timedelta(minutes=5)


class LastActivityMiddleware:
    """Keeps ``User.last_activity`` current for the Who's Online list."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            last = user.last_activity
            if last is None or timezone.now() - last > TOUCH_EVERY:
                user.touch()
        return self.get_response(request)
