import hashlib
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from .vault import current_workspace_root

APP_VERSION = "0.7"
STATIC_DIR = Path(__file__).resolve().parent / "static" / "city"


@lru_cache(maxsize=1)
def static_version() -> str:
    """A short fingerprint of the app's own JS and CSS. It changes whenever those files
    change, so browsers fetch the new versions instead of reusing cached ones."""
    digest = hashlib.sha1()
    for path in sorted(STATIC_DIR.glob("*.*")):
        stat = path.stat()
        digest.update(f"{path.name}:{stat.st_size}:{stat.st_mtime_ns}".encode())
    return digest.hexdigest()[:10]


def home(request: HttpRequest) -> HttpResponse:
    """The Gotham city page. It never embeds the API token: the token arrives in the URL fragment."""
    version = static_version() if not settings.DEBUG else static_version.__wrapped__()
    return render(request, "city/index.html", {
        "ws_path": "/ws/city/",
        "workspace_name": current_workspace_root().name or "workspace",
        "app_version": APP_VERSION,
        "v": version,
    })
