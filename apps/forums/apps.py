from django.apps import AppConfig


class ForumsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.forums"

    def ready(self):
        from . import attachments  # noqa: F401  (removes files with their attachments)
