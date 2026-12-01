"""The running watcher and mission runner, and switching them to another vault folder.

The launcher creates one WorkspaceRuntime, starts it and registers it with set_runtime().
The vault API calls switch_vault(), which works with or without a registered runtime
(tests and a plain `uvicorn` run have none: the choice is saved and the folder scanned).
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

from .sync import WorkspaceSync
from .vault import clear_vault, current_workspace_root, save_vault

log = logging.getLogger(__name__)


def _default_watcher(root: Path):
    from .watcher import WorkspaceWatcher

    return WorkspaceWatcher(root)


def _default_runner(root: Path):
    from .runner_worker import start_inline_runner

    return start_inline_runner(root)


_switch_lock = threading.Lock()


def _save_and_scan(path: Path | None) -> dict:
    if path is None:
        clear_vault()
    else:
        save_vault(path)
    root = current_workspace_root()
    root.mkdir(parents=True, exist_ok=True)
    counts = WorkspaceSync(root).full_scan()  # also broadcasts graph.sync
    log.info("Vault is now %s: %d file(s) synced, %d removed", root, counts["synced"], counts["removed"])
    return counts


class WorkspaceRuntime:
    """Owns the file watcher and the inline runner for the current vault folder."""

    def __init__(
        self,
        watcher_factory: Callable[[Path], object] = _default_watcher,
        runner_factory: Callable[[Path], object | None] = _default_runner,
    ):
        self._watcher_factory = watcher_factory
        self._runner_factory = runner_factory
        self._watcher = None
        self._runner = None

    def start(self) -> None:
        root = current_workspace_root()
        try:
            watcher = self._watcher_factory(root)
            watcher.start()
            self._watcher = watcher  # only once started, so stop() never joins an unstarted thread
        except Exception:
            # e.g. the inotify watch limit on a very large folder: the map still works, only live updates stop
            log.exception("Could not watch %s for changes; live updates are off", root)
        self._runner = self._runner_factory(root)  # starts itself; None when it is off

    def stop(self) -> None:
        if self._runner is not None:
            self._runner.stop()
            self._runner = None
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None

    def switch(self, path: Path | None) -> dict:
        """Point Gotham at `path` (None = the default vault). Returns the scan counts."""
        with _switch_lock:
            self.stop()
            try:
                return _save_and_scan(path)
            finally:
                self.start()


_runtime: WorkspaceRuntime | None = None


def set_runtime(rt: WorkspaceRuntime | None) -> None:
    global _runtime
    _runtime = rt


def switch_vault(path: Path | None) -> dict:
    if _runtime is not None:
        return _runtime.switch(path)
    with _switch_lock:
        return _save_and_scan(path)
