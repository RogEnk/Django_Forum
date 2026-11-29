"""The site's URLs as they are during the wizard's second step (SETUP_STAGE=admin)."""

from django.urls import include, path

from config.urls import urlpatterns as site_urlpatterns

urlpatterns = [path("setup/", include("apps.setup.urls")), *site_urlpatterns]
