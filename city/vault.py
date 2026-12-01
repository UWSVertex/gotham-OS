"""Which folder is the vault, and the rules for picking one.

The vault chosen in the HUD is saved in <DATA_DIR>/vault.json as {"path": "<absolute path>"}.
With no choice (or a choice whose folder is gone) Gotham uses settings.WORKSPACE_ROOT.

Folders are picked from inside settings.HOME_ROOT (the user's home folder; /host-home in Docker)
and shown to the user as "~/...". Nothing outside HOME_ROOT can be listed or picked.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from django.conf import settings


class VaultPathError(ValueError):
    """The path is outside the home folder or is not a usable path."""


def _home() -> Path:
    return Path(settings.HOME_ROOT).resolve()


def vault_file() -> Path:
    return Path(settings.DATA_DIR) / "vault.json"


def saved_vault() -> Path | None:
    """The saved choice, even if its folder no longer exists. None when nothing (valid) is saved."""
    try:
        data = json.loads(vault_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    path = data.get("path") if isinstance(data, dict) else None
    return Path(path) if isinstance(path, str) and path else None


def save_vault(path: Path) -> None:
    target = vault_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".vault-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"path": str(Path(path))}, fh)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def clear_vault() -> None:
    vault_file().unlink(missing_ok=True)


def current_workspace_root() -> Path:
    chosen = saved_vault()
    if chosen is not None and chosen.is_dir():
        return chosen
    return Path(settings.WORKSPACE_ROOT)


def to_display(path: Path) -> str:
    """'~/a/b' for folders inside the home folder; the plain path otherwise."""
    path = Path(path)
    home = _home()
    try:
        rel = path.resolve().relative_to(home)
    except ValueError:
        return str(path)
    return "~" if str(rel) == "." else f"~/{rel.as_posix()}"


def from_display(text: str) -> Path:
    """Turn '~' or '~/a/b' into a resolved path inside the home folder, or raise VaultPathError."""
    text = (text or "").strip()
    if text != "~" and not text.startswith("~/"):
        raise VaultPathError("Choose a folder inside your home folder (~).")
    home = _home()
    target = (home / text[2:]).resolve() if text != "~" else home
    try:
        rel = target.relative_to(home)
    except ValueError:
        raise VaultPathError("That folder is outside your home folder.") from None
    if any(part.startswith(".") for part in rel.parts):
        raise VaultPathError("Hidden folders cannot be used.")
    return target


def list_folders(folder: Path) -> list[dict]:
    """Visible subfolders of `folder` that stay inside the home folder, sorted by name.

    PermissionError from reading `folder` is passed on to the caller.
    """
    home = _home()
    found = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if not entry.is_dir():
                    continue
                real = Path(entry.path).resolve()
                real.relative_to(home)
            except (OSError, ValueError):
                continue
            found.append({
                "name": entry.name,
                "path": to_display(Path(entry.path)),
                "obsidian": (real / ".obsidian").is_dir(),
            })
    found.sort(key=lambda f: f["name"].casefold())
    return found
