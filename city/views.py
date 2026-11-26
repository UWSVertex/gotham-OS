from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

APP_VERSION = "0.6"


def home(request: HttpRequest) -> HttpResponse:
    """The Gotham city page. It never embeds the API token: the token arrives in the URL fragment."""
    return render(request, "city/index.html", {
        "ws_path": "/ws/city/",
        "workspace_name": Path(settings.WORKSPACE_ROOT).name or "workspace",
        "app_version": APP_VERSION,
    })
