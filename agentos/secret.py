"""Django's SECRET_KEY when none is configured: made once, then kept in the data folder."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

FILE_NAME = "secret_key"


def load_or_create_secret_key(data_dir: Path) -> str:
    path = Path(data_dir) / FILE_NAME
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = path.read_text(encoding="utf-8").strip()
        if key:
            return key
        path.unlink()  # empty file from an interrupted first run: make a new key
        return load_or_create_secret_key(data_dir)
    key = secrets.token_urlsafe(48)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(key)
    return key
