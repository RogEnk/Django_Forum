from django.conf import settings
from django.urls import path

from .consumers import ChatConsumer

websocket_urlpatterns = [
    path(f"{settings.URL_PREFIX}ws/chat/", ChatConsumer.as_asgi()),
]
