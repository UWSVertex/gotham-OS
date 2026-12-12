"""Show, browse and pick the vault folder (the HUD's Vault panel).

  GET  /api/vault/                    the current vault and the default
  GET  /api/vault/browse/?path=~/x    subfolders of ~/x (inside the home folder, or a drive: D:/x)
  POST /api/vault/  {"path": "~/x"}   use ~/x as the vault; {"path": "default"} goes back to the default
"""
from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from . import services, vault
from .api import _body, _error, _not_json, _unauthorised
from .models import MissionStep
from .workspace_runtime import switch_vault


def _is_empty(folder: Path) -> bool:
    try:
        return not any(p for p in folder.iterdir() if not p.name.startswith("."))
    except OSError:
        return True


def _state() -> dict:
    saved = vault.saved_vault()
    chosen = saved is not None and saved.is_dir()
    default = Path(settings.WORKSPACE_ROOT)
    return {
        "current": vault.to_display(vault.current_workspace_root()),
        "chosen": chosen,
        "missing": vault.to_display(saved) if saved is not None and not chosen else None,
        "default": vault.to_display(default),
        "default_empty": _is_empty(default),
        "home": "~",
        "roots": vault.root_labels(),
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def vault_view(request: HttpRequest) -> JsonResponse:
    if (denied := _unauthorised(request)) is not None:
        return denied
    if request.method == "GET":
        return JsonResponse(_state())

    if (bad := _not_json(request)) is not None:
        return bad
    try:
        raw = _body(request).get("path")
    except services.TelemetryError as exc:
        return _error(str(exc), 400)
    if not isinstance(raw, str):
        return _error("Send {\"path\": \"~/your/vault\"}.", 400)
    if raw == "default":
        target = None
    else:
        try:
            target = vault.from_display(raw)
        except vault.VaultPathError as exc:
            return _error(str(exc), 400)
        if vault.is_root(target):
            return _error("Choose a folder inside it, not the whole home folder or drive.", 400)
        if not target.is_dir():
            return _error("That is not a folder.", 400)
    if MissionStep.objects.filter(status=MissionStep.Status.RUNNING).exists():
        return _error("A crew step is running in the current vault. Try again when it has finished.", 409)
    scan = switch_vault(target)
    return JsonResponse({**_state(), "scan": scan})


@require_GET
def vault_browse(request: HttpRequest) -> JsonResponse:
    if (denied := _unauthorised(request)) is not None:
        return denied
    try:
        folder = vault.from_display(request.GET.get("path") or "~")
    except vault.VaultPathError as exc:
        return _error(str(exc), 400)
    if not folder.is_dir():
        return _error("Folder not found.", 404)
    try:
        folders = vault.list_folders(folder)
    except PermissionError:
        return _error("Gotham is not allowed to open this folder.", 403)
    shown = vault.to_display(folder)
    parent = None if vault.is_root(folder) else vault.to_display(folder.parent)
    return JsonResponse({
        "path": shown,
        "parent": parent,
        "roots": vault.root_labels(),
        "obsidian": (folder / ".obsidian").is_dir(),
        "folders": folders,
    })
