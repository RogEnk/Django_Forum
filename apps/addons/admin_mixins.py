from .models import Addon


class SectionAdminMixin:
    """Leaves an optional section's models off the admin index while it isn't installed."""

    def has_module_permission(self, request):
        return Addon.enabled(self.model._meta.app_label) and super().has_module_permission(request)
