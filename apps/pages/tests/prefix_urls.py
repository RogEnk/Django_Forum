"""The production URL layout (forum under /forums/), for tests."""

from config.urls import build_urlpatterns

urlpatterns = build_urlpatterns("forums/")
