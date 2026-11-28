from django.conf import settings
from django.urls import path

from .consumers import NotificationConsumer

websocket_urlpatterns = [
    path(f"{settings.URL_PREFIX}ws/notify/", NotificationConsumer.as_asgi()),
]
