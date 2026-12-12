"""Real-time workspace watcher built on watchdog.

Filesystem events are debounced per path (a burst of saves becomes one sync),
then handed to WorkspaceSync. Sync runs on a timer thread, so database
connections are closed at the end of each job.

Some mounts never deliver change events: a Windows drive shared into Docker
Desktop (9p), network shares, VirtualBox folders. On those the watcher polls the
folder instead (settings.WATCH_POLLING: "auto" detects them, "1" always polls,
"0" never does).
"""
from __future__ import annotations

import logging
import os
import re
import threading
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer
from watchdog.observers.polling import PollingObserver

from .sync import WorkspaceSync

logger = logging.getLogger(__name__)

DEFAULT_DEBOUNCE_SECONDS = 0.4
DEFAULT_POLL_SECONDS = 2.0
MOUNTS_FILE = "/proc/mounts"
# Filesystems whose changes made on the other side never reach inotify.
NO_EVENT_FILESYSTEMS = {"9p", "drvfs", "cifs", "smb3", "smbfs", "nfs", "nfs4", "vboxsf", "fuse.sshfs"}


def _unescape_mount(text: str) -> str:
    """/proc/mounts writes spaces and the like as octal: '\\040'."""
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), text)


def filesystem_type(path: Path, mounts_file: str = MOUNTS_FILE) -> str | None:
    """The filesystem type of the mount holding `path`, or None when it cannot be told."""
    try:
        lines = Path(mounts_file).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    target = str(Path(path).resolve())
    best, best_type = "", None
    for line in lines:
        fields = line.split()
        if len(fields) < 3:
            continue
        point = _unescape_mount(fields[1])
        inside = target == point or target.startswith(point.rstrip("/") + "/")
        if inside and len(point) >= len(best):
            best, best_type = point, fields[2]
    return best_type


def should_poll(root: Path) -> bool:
    mode = str(getattr(settings, "WATCH_POLLING", "auto") or "auto").strip().lower()
    if mode in ("1", "true", "yes", "on"):
        return True
    if mode in ("0", "false", "no", "off"):
        return False
    return filesystem_type(root) in NO_EVENT_FILESYSTEMS


def _poll_seconds() -> float:
    try:
        value = float(getattr(settings, "WATCH_POLL_SECONDS", DEFAULT_POLL_SECONDS))
    except (TypeError, ValueError):
        return DEFAULT_POLL_SECONDS
    return value if value > 0 else DEFAULT_POLL_SECONDS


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
        self.polling = should_poll(self.root)
        if self.polling:
            seconds = _poll_seconds()
            logger.info("Watching %s by checking it every %.1f s (this mount sends no change events).", self.root, seconds)
            self._observer = PollingObserver(timeout=seconds)
        else:
            self._observer = Observer()

    def start(self) -> None:
        self._observer.schedule(self._handler, str(self.root), recursive=True)
        self._observer.start()

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join()
