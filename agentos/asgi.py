"""ASGI entry point: HTTP for the Django API, WebSocket for the live city.

Run locally with:  uvicorn agentos.asgi:application --host 127.0.0.1 --port 8000
"""
import os

from django.contrib.staticfiles.handlers import ASGIStaticFilesHandler
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "agentos.settings")



def revalidate_static(app):
    """Make browsers check /static/ files on every load (a cheap 304 when unchanged).

    Without this, browsers reuse old JavaScript after an update, and new features only
    appear after a hard refresh.
    """
    async def wrapper(scope, receive, send):
        if scope["type"] != "http" or not scope.get("path", "").startswith("/static/"):
            return await app(scope, receive, send)

        async def send_with_header(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                headers.append((b"cache-control", b"no-cache"))
                message = {**message, "headers": headers}
            await send(message)

        return await app(scope, receive, send_with_header)
    return wrapper


# Serve /static/ directly, so the packaged desktop app needs no separate file server.
django_asgi_app = revalidate_static(ASGIStaticFilesHandler(get_asgi_application()))

# Imported after get_asgi_application() so the app registry is ready.
from channels.routing import ProtocolTypeRouter, URLRouter  # noqa: E402
from channels.security.websocket import AllowedHostsOriginValidator  # noqa: E402

from city.routing import websocket_urlpatterns  # noqa: E402

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": AllowedHostsOriginValidator(URLRouter(websocket_urlpatterns)),
})
