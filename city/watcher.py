"""Real-time workspace watcher built on watchdog.

Filesystem events are debounced per path (a burst of saves becomes one sync),
then handed to WorkspaceSync. Sync runs on a timer thread, so database
connections are closed at the end of each job.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path

from django.db import close_old_connections
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from .sync import WorkspaceSync

logger = logging.getLogger(__name__)

DEFAULT_DEBOUNCE_SECONDS = 0.4


class _DebouncedHandler(FileSystemEventHandler):
    def __init__(self, sync: WorkspaceSync, debounce: float):
        self.sync = sync
        self.debounce = debounce
        self._timers: dict[str, threading.Timer] = {}
        self._lock = threading.Lock()  # guards the timer table
        self._sync_lock = threading.Lock()  # serialises database writes

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._schedule(event.src_path, self._sync_path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._schedule(event.src_path, self._sync_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self._schedule(event.src_path, self._remove_path)

    def on_moved(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        self._schedule(event.src_path, self._remove_path)
        self._schedule(event.dest_path, self._sync_path)

    def _schedule(self, path: str, job) -> None:
        key = f"{job.__name__}:{path}"
        with self._lock:
            old = self._timers.pop(key, None)
            if old:
                old.cancel()
            timer = threading.Timer(self.debounce, self._run, args=(key, job, path))
            timer.daemon = True
            self._timers[key] = timer
            timer.start()

    def _run(self, key: str, job, path: str) -> None:
        with self._lock:
            self._timers.pop(key, None)
        # SQLite allows one writer at a time: run jobs one after another.
        with self._sync_lock:
            try:
                job(path)
            except Exception:
                logger.exception("Workspace sync failed for %s", path)
            finally:
                close_old_connections()

    def _sync_path(self, path: str) -> None:
        self.sync.sync_file(path)

    def _remove_path(self, path: str) -> None:
        self.sync.remove_file(path)


class WorkspaceWatcher:
    """Watches a folder and keeps the city graph in step with it."""

    def __init__(self, root: Path, debounce: float = DEFAULT_DEBOUNCE_SECONDS):
        self.root = Path(root).resolve()
        self.sync = WorkspaceSync(self.root)
        self._handler = _DebouncedHandler(self.sync, debounce)
        self._observer = Observer()

    def start(self) -> None:
        self._observer.schedule(self._handler, str(self.root), recursive=True)
        self._observer.start()

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join()
