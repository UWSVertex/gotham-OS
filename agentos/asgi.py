"""ASGI entry point: HTTP for the Django API, WebSocket for the live city.

Run locally with:  uvicorn agentos.asgi:application --host 127.0.0.1 --port 8000
"""
import os

from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "agentos.settings")

# Serve /static/ directly, so the packaged desktop app needs no separate file server.
django_asgi_app = ASGIStaticFilesHandler(get_asgi_application())

# Imported after get_asgi_application() so the app registry is ready.
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from city.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns)),
})
