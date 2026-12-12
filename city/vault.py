"""Which folder is the vault, and the rules for picking one.

The vault chosen in the HUD is saved in <DATA_DIR>/vault.json as {"path": "<absolute path>"}.
With no choice (or a choice whose folder is gone) Gotham uses settings.WORKSPACE_ROOT.

Folders are picked from inside a browse root. The first root is always settings.HOME_ROOT
(the user's home folder; /host-home in Docker), shown as "~". Other roots are drives:
  - settings.BROWSE_ROOTS, "label=path" pairs separated by commas (Docker sets it for a
    mounted drive, e.g. "D:=/host-drive"), shown as "<label>/...".
  - When BROWSE_ROOTS is not set at all, on Windows every drive other than the home
    folder's drive, shown as "D:", "E:"...
Nothing outside a root can be listed or picked, and a whole root cannot be the vault.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from django.conf import settings

HOME_LABEL = "~"
# Windows folders every drive has that are never a vault.
SYSTEM_FOLDERS = {"system volume information"}


class VaultPathError(ValueError):
    """The path is outside every browse root or is not a usable path."""


def _home() -> Path:
    return Path(settings.HOME_ROOT).resolve()


def _clean_label(label: str) -> str:
    """'D:\\' or 'D:/' -> 'D:'; backslashes become slashes. Empty when unusable."""
    label = label.strip().replace("\\", "/").rstrip("/")
    if not label or label == HOME_LABEL or label.startswith((".", "~")):
        return ""
    return label


def _configured_roots(spec: str) -> list[tuple[str, Path]]:
    roots = []
    for item in spec.split(","):
        label, sep, path = item.partition("=")
        label = _clean_label(label)
        if not sep or not label or not path.strip():
            continue
        roots.append((label, Path(path.strip())))
    return roots


def _windows_drives(home: Path) -> list[tuple[str, Path]]:
    if os.name != "nt" or not hasattr(os, "listdrives"):
        return []
    roots = []
    for drive in os.listdrives():  # "C:\\", "D:\\" ...
        label = _clean_label(drive)
        if label and label.casefold() != home.drive.casefold():
            roots.append((label, Path(drive)))
    return roots


def browse_roots() -> list[tuple[str, Path]]:
    """[(label, resolved folder)]: the home folder first, then drives that exist."""
    home = _home()
    spec = getattr(settings, "BROWSE_ROOTS", None)
    extra = _windows_drives(home) if spec is None else _configured_roots(spec)
    roots = [(HOME_LABEL, home)]
    seen = {HOME_LABEL}
    for label, path in extra:
        if label in seen or not path.is_dir():
            continue
        seen.add(label)
        roots.append((label, path.resolve()))
    return roots


def root_labels() -> list[str]:
    return [label for label, _ in browse_roots()]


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


def _join(label: str, rel: Path) -> str:
    return label if str(rel) == "." else f"{label}/{rel.as_posix()}"


def _root_of(path: Path) -> tuple[str, Path, Path] | None:
    """(label, root, path relative to root) for the deepest root holding `path`."""
    real = path.resolve()
    best = None
    for label, root in browse_roots():
        try:
            rel = real.relative_to(root)
        except ValueError:
            continue
        if best is None or len(root.parts) > len(best[1].parts):
            best = (label, root, rel)
    return best


def to_display(path: Path) -> str:
    """'~/a/b' in the home folder, 'D:/a/b' on a drive; the plain path otherwise."""
    found = _root_of(Path(path))
    return str(path) if found is None else _join(found[0], found[2])


def from_display(text: str) -> Path:
    """Turn '~/a/b' or 'D:/a/b' into a resolved path inside that root, or raise VaultPathError."""
    text = (text or "").strip()
    roots = browse_roots()
    match = None
    for label, root in roots:
        if (text == label or text.startswith(label + "/")) and (match is None or len(label) > len(match[0])):
            match = (label, root)
    if match is None:
        if len(roots) > 1:
            raise VaultPathError("Choose a folder inside your home folder (~) or on a drive Gotham can see.")
        raise VaultPathError("Choose a folder inside your home folder (~).")
    label, root = match
    target = (root / text[len(label) + 1:]).resolve() if text != label else root
    try:
        rel = target.relative_to(root)
    except ValueError:
        where = "your home folder" if label == HOME_LABEL else label
        raise VaultPathError(f"That folder is outside {where}.") from None
    if any(part.startswith(".") for part in rel.parts):
        raise VaultPathError("Hidden folders cannot be used.")
    return target


def is_root(path: Path) -> bool:
    """True for the home folder or a whole drive: too big to be a vault."""
    real = Path(path).resolve()
    return any(real == root for _, root in browse_roots())


def list_folders(folder: Path) -> list[dict]:
    """Visible subfolders of `folder` that stay inside its root, sorted by name.

    PermissionError from reading `folder` is passed on to the caller.
    """
    found_root = _root_of(Path(folder))
    if found_root is None:
        return []
    label, root, _ = found_root
    found = []
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith((".", "$")) or entry.name.casefold() in SYSTEM_FOLDERS:
                continue
            try:
                if not entry.is_dir():
                    continue
                real = Path(entry.path).resolve()
                rel = real.relative_to(root)
            except (OSError, ValueError):
                continue
            found.append({
                "name": entry.name,
                "path": _join(label, rel),
                "obsidian": (real / ".obsidian").is_dir(),
            })
    found.sort(key=lambda f: f["name"].casefold())
    return found
