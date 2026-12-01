import time
from pathlib import Path

from django.core.management.base import BaseCommand

from city.districts import ensure_districts
from city.runner_worker import start_inline_runner
from city.sync import WorkspaceSync
from city.vault import current_workspace_root
from city.watcher import WorkspaceWatcher


class Command(BaseCommand):
    help = "Full sync, then keep the city graph updated as the workspace folder changes."

    def add_arguments(self, parser):
        parser.add_argument("--root", type=Path, default=None)

    def handle(self, *args, **options):
        root: Path = options["root"] or current_workspace_root()
        if not root.is_dir():
            self.stderr.write(f"Workspace folder does not exist: {root}")
            return
        ensure_districts()
        counts = WorkspaceSync(root).full_scan()
        self.stdout.write(f"Initial sync: {counts['synced']} file(s). Watching {root} (Ctrl+C to stop).")

        watcher = WorkspaceWatcher(root)
        watcher.start()
        inline = start_inline_runner(root)
        if inline is not None:
            self.stdout.write("Mission runner on: approved crew steps run here (GOTHAM_INLINE_RUNNER=0 turns it off).")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            if inline is not None:
                inline.stop()
            watcher.stop()
            self.stdout.write("Watcher stopped.")
