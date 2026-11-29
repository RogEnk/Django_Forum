import logging

from django.apps import AppConfig
from django.conf import settings

logger = logging.getLogger("djangora.setup")


class SetupConfig(AppConfig):
    name = "apps.setup"
    verbose_name = "First-run setup"

    def ready(self):
        if settings.SETUP_MODE or settings.SETUP_STAGE == "admin":
            from . import keyfile

            code = keyfile.ensure_key()
            if code:
                logger.warning("Setup wizard is on. Its code is in %s: %s", settings.SETUP_KEY_FILE, code)
            else:
                logger.warning("Setup wizard is on, but %s couldn't be created. Upload a file there "
                               "holding a code of at least %d characters.", settings.SETUP_KEY_FILE,
                               keyfile.MIN_LENGTH)
