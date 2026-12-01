from pathlib import Path

from django.core.management.base import BaseCommand

from city.districts import ensure_districts
from city.sync import WorkspaceSync
from city.vault import current_workspace_root


class Command(BaseCommand):
    help = "One-off full sync of the workspace folder into the city graph."

    def add_arguments(self, parser):
        parser.add_argument(
            "--root",
            type=Path,
            default=None,
            help="Workspace folder (default: the vault chosen in Gotham, else AGENTOS_WORKSPACE or the data dir).",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-parse every file, even unchanged ones (use after a parser change).",
        )

    def handle(self, *args, **options):
        root: Path = options["root"] or current_workspace_root()
        if not root.is_dir():
            self.stderr.write(f"Workspace folder does not exist: {root}")
            return
        ensure_districts()
        counts = WorkspaceSync(root).full_scan(force=options["force"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Synced {counts['synced']} file(s), removed {counts['removed']} stale node(s) from {root}"
            )
        )
