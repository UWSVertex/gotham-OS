"""Fill an empty folder with a sample Gotham vault, plus demo agents and two weeks of activity.

    python manage.py seed_demo                  # uses WORKSPACE_ROOT
    python manage.py seed_demo --vault ./vault  # another folder

Safety: it only writes into an empty folder, or one it seeded before (marked with
`.gotham-demo`). It never touches a real vault.
"""
import random
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from city import events
from city.districts import ensure_districts
from city.models import AgentEvent
from city.services import register_agent, report
from city.sync import WorkspaceSync
from city.vault import current_workspace_root

MARKER = ".gotham-demo"

NOTES: dict[str, str] = {
    # ---- Wayne Tower (core: system, prompts, index, config)
    "system/index.md": "---\ntitle: Gotham Index\ntags: [core, moc]\n---\n# Gotham Index\nStart here.\n- [[system/alfred]] runs the house\n- [[system/oracle]] runs research\n- [[prompts/nightwing]] and [[prompts/lucius]] are field prompts\n- Projects: [[notes/project-batcave-upgrade]], [[notes/project-voice-alfred]]\n",
    "system/alfred.md": "---\ntitle: Alfred Core\ntags: [orchestrator, core]\n---\nAlfred is the orchestrator. He reads [[system/index]], plans the day in [[notes/daily-2026-11-26]] and hands work to [[prompts/nightwing]], [[system/oracle]] and [[prompts/lucius]].\nRules live in [[system/config-rules]].\n",
    "system/oracle.md": "---\ntitle: Oracle Core\ntags: [research, core]\n---\nOracle watches the feeds in [[inbox/feeds-gotham-gazette]] and writes findings to [[notes/research-wayne-enterprises]]. #research\n",
    "system/config-rules.md": "---\ntitle: House Rules\ntags: [config]\n---\n1. Never write outside your own folder without approval.\n2. Log every run in [[logs/run-log]].\n3. Failed runs go to [[debug/failed-run-17]].\n",
    "prompts/nightwing.md": "---\ntitle: Nightwing Prompt\ntags: [prompt, scout]\n---\nYou are Nightwing, a scout. Patrol the Docks: [[inbox/feeds-gotham-gazette]], [[inbox/clippings-wayne-earnings]]. Report to [[system/alfred]].\n",
    "prompts/lucius.md": "---\ntitle: Lucius Prompt\ntags: [prompt, engineer]\n---\nYou are Lucius, the engineer. Own [[notes/project-batcave-upgrade]] and fix what lands in [[debug/crash-report]].\n",
    "prompts/system-voice.md": "---\ntitle: Alfred Voice Prompt\ntags: [prompt, voice]\n---\nCalm, loyal, dry humour. Short answers. See [[notes/project-voice-alfred]].\n",
    # ---- The Narrows (working notes, daily, drafts, logs)
    "notes/daily-2026-11-24.md": "---\ntitle: Daily 24 Nov\ntags: [daily]\n---\n- Reviewed [[system/index]]\n- Drafted [[notes/project-batcave-upgrade]]\n",
    "notes/daily-2026-11-25.md": "---\ntitle: Daily 25 Nov\ntags: [daily]\n---\n- New HUD for the Batcomputer, see [[notes/project-batcave-upgrade]]\n- Lucius hit [[debug/crash-report]]\n",
    "notes/daily-2026-11-26.md": "---\ntitle: Daily 26 Nov\ntags: [daily]\n---\n- Docker set up\n- Next: [[notes/project-voice-alfred]]\n- Read [[notes/research-wayne-enterprises]]\n",
    "notes/project-batcave-upgrade.md": "---\ntitle: Batcave Upgrade\ntags: [project]\n---\nGoal: a Batcomputer HUD around the Gotham map.\nDepends on [[system/config-rules]]. Owner: [[prompts/lucius]].\nOpen issue: [[debug/crash-report]].\n",
    "notes/project-voice-alfred.md": "---\ntitle: Voice for Alfred\ntags: [project, voice]\n---\nUse VoiceStudio for speech. Persona in [[prompts/system-voice]]. Model chat already works.\n",
    "notes/research-wayne-enterprises.md": "---\ntitle: Research — Wayne Enterprises\ntags: [research]\n---\nSources: [[inbox/clippings-wayne-earnings]], [[inbox/feeds-gotham-gazette]].\nSummary: earnings up, Applied Sciences expanding.\n",
    "notes/ideas-backlog.md": "---\ntitle: Ideas Backlog\ntags: [ideas]\n---\n- Patrol routes on the map\n- Semantic links\n- Talk to [[system/alfred]] by voice\n",
    "drafts/letter-to-commissioner.md": "---\ntitle: Letter to Gordon\ntags: [draft]\n---\nDraft for the commissioner about the [[notes/research-wayne-enterprises]] findings.\n",
    "logs/run-log.md": "# Run log\n- 26 Nov 08:10 Alfred morning briefing\n- 26 Nov 08:15 Nightwing patrol of the Docks\n- 26 Nov 09:02 Lucius run failed, see [[debug/crash-report]]\n",
    # ---- Gotham Docks (incoming: inbox, feeds, connectors, scrapers)
    "inbox/feeds-gotham-gazette.md": "---\ntitle: Gotham Gazette Feed\ntags: [feed]\n---\nHeadlines pulled by [[connectors/gazette-scraper]].\n- Wayne Enterprises earnings beat estimates\n- Narrows bridge repairs scheduled\n",
    "inbox/clippings-wayne-earnings.md": "---\ntitle: Clipping — Wayne Earnings\ntags: [clipping]\n---\nQ3 earnings up 12%. Linked to [[notes/research-wayne-enterprises]].\n",
    "inbox/clippings-ace-chemicals.md": "---\ntitle: Clipping — Ace Chemicals\ntags: [clipping]\n---\nPlant inspection report. Flag for [[system/oracle]].\n",
    "connectors/gazette-scraper.py": "import json\nimport urllib.request\n\nFEED = 'https://example.org/gotham-gazette.json'\n\n\ndef fetch():\n    return json.loads(urllib.request.urlopen(FEED).read())\n",
    "connectors/calendar-api.json": "{\n  \"service\": \"calendar\",\n  \"status\": \"planned\"\n}\n",
    # ---- Arkham Island (errors, debug, failed runs)
    "debug/crash-report.md": "---\ntitle: Crash Report\ntags: [error]\n---\nLucius' run timed out at 03:12 while reading [[system/alfred]].\nRetry planned in [[notes/project-batcave-upgrade]].\n",
    "debug/failed-run-17.md": "---\ntitle: Failed Run 17\ntags: [error]\n---\nNightwing could not parse [[inbox/feeds-gotham-gazette]]. Quarantined.\n",
    "debug/error-log.md": "# Error log\n- Ollama took 10 s to load the model on first call\n- [[debug/crash-report]]\n",
}

AGENTS = [
    ("Alfred", "Butler · orchestrator", "#ffd60a"),
    ("Nightwing", "Scout", "#7d5bff"),
    ("Oracle", "Research", "#3dff7a"),
    ("Lucius", "Engineer", "#ff8a3d"),
]


class Command(BaseCommand):
    help = "Create a sample vault, demo agents and two weeks of agent activity, for trying Gotham out."

    def add_arguments(self, parser):
        parser.add_argument("--vault", type=Path, default=None, help="Folder to fill (default: WORKSPACE_ROOT).")

    def handle(self, *args, **options):
        root = Path(options["vault"] or current_workspace_root()).resolve()
        root.mkdir(parents=True, exist_ok=True)
        existing = [p for p in root.iterdir() if p.name != MARKER]
        if existing and not (root / MARKER).exists():
            raise CommandError(
                f"{root} already has files and was not seeded by this command. "
                "Refusing to write into what may be a real vault; point --vault at an empty folder."
            )

        for rel, text in NOTES.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (root / MARKER).write_text("Created by `manage.py seed_demo`. Safe to delete.\n", encoding="utf-8")

        ensure_districts()
        counts = WorkspaceSync(root).full_scan()

        # Quiet: demo history should not flood any open browser with events.
        original = events.broadcast
        events.broadcast = lambda *a, **k: None
        try:
            AgentEvent.objects.filter(agent__slug__in=[name.lower() for name, _, _ in AGENTS]).delete()
            agents = [register_agent(name, role=role, color=color)[0] for name, role, color in AGENTS]
            rng = random.Random(42)
            paths = list(NOTES)
            for day in range(13, 0, -1):
                for _ in range(rng.randint(1, 7)):
                    agent = rng.choice(agents)
                    event = report(agent, rng.choice(["read", "read", "write", "execute"]), path=rng.choice(paths))
                    AgentEvent.objects.filter(pk=event.pk).update(
                        created_at=timezone.now() - timedelta(days=day, hours=rng.randint(0, 12))
                    )
            alfred, nightwing, oracle, lucius = agents
            report(alfred, "move", path="system/index.md")
            report(alfred, "read", path="notes/daily-2026-11-26.md", message="morning briefing")
            report(nightwing, "move", path="inbox/feeds-gotham-gazette.md")
            report(nightwing, "read", path="inbox/feeds-gotham-gazette.md", message="patrolling the Docks")
            report(oracle, "move", path="notes/research-wayne-enterprises.md")
            report(oracle, "write", path="notes/research-wayne-enterprises.md", message="new findings")
            report(lucius, "move", path="debug/crash-report.md")
            report(lucius, "error", path="debug/crash-report.md", message="timeout reproduced")
        finally:
            events.broadcast = original
        events.broadcast(events.GRAPH_SYNC, {"nodes": counts["synced"]})

        self.stdout.write(self.style.SUCCESS(
            f"Seeded {len(NOTES)} notes in {root}, {len(AGENTS)} agents and {AgentEvent.objects.count()} events."
        ))
