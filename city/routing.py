from django.urls import path

from .consumers import CityConsumer

websocket_urlpatterns = [
    path("ws/city/", CityConsumer.as_asgi()),
]
