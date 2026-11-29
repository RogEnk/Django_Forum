"""Whether setup finished while this process was running (settings only change on restart)."""

from django.conf import settings

finished = False


def wizard_open():
    return not (finished or settings.SETUP_COMPLETE) and (settings.SETUP_MODE or settings.SETUP_STAGE == "admin")
