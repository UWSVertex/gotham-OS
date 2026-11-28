import os
import tempfile
from pathlib import Path

from django.test import TestCase

from city.districts import district_kind_for_path
from city.models import District, MemoryLink, MemoryNode
from city.sync import WorkspaceSync


class DistrictRuleTests(TestCase):
    def test_rules(self):
        self.assertEqual(district_kind_for_path("system/orchestrator.md"), District.Kind.MIDTOWN)
        self.assertEqual(district_kind_for_path("scraper/feed.py"), District.Kind.DOCKS)
        self.assertEqual(district_kind_for_path("logs/run.log"), District.Kind.NARROWS)
        self.assertEqual(district_kind_for_path("debug/failed-run.md"), District.Kind.ARKHAM)
        self.assertEqual(district_kind_for_path("random/thing.md"), District.Kind.NARROWS)

    def test_vault_top_folders(self):
        cases = {
            "00 Home/Home.md": District.Kind.MIDTOWN,
            "01 Work/Meetings/Standup.md": District.Kind.NARROWS,
            "02 Everyday Life/Daily/2026-11-26.md": District.Kind.NARROWS,
            "03 Projects/Gotham Agent OS/Gotham Agent OS.md": District.Kind.MIDTOWN,
            "04 Programming Documentation/Python/Debugging.md": District.Kind.DOCKS,
            "04 Programming Documentation/Debug.md": District.Kind.DOCKS,  # folder beats the word "debug"
            "05 Business/Ideas.md": District.Kind.MIDTOWN,
            "06 Inbox/clip.md": District.Kind.DOCKS,
            "07 Archive/old project.md": District.Kind.ARKHAM,
            "Gotham/Journal/2026-11-26.md": District.Kind.NARROWS,
            "Welcome.md": District.Kind.NARROWS,
        }
        for path, kind in cases.items():
            self.assertEqual(district_kind_for_path(path), kind, path)

    def test_catalog_does_not_match_log(self):
        self.assertEqual(district_kind_for_path("catalog/item.md"), District.Kind.NARROWS)
        # Arkham beats Midtown: a failed prompt is quarantined.
        self.assertEqual(district_kind_for_path("prompts/failed.md"), District.Kind.ARKHAM)


class WorkspaceSyncTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.sync = WorkspaceSync(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_full_scan_creates_nodes_districts_and_links(self):
        self.write("system/orchestrator.md", "---\ntitle: Alfred Core\n---\nLinks to [[notes/todo]]")
        self.write("notes/todo.md", "Ask [[orchestrator]] about #tasks")
        self.write("scraper/feed.py", "import json\n")
        self.write("image.png", "not tracked")
        self.write("Templates/Daily Note.md", "template, not a memory")
        self.write(".hidden/secret.md", "nope")

        counts = self.sync.full_scan()
        self.assertEqual(counts["synced"], 3)

        core = MemoryNode.objects.get(path="system/orchestrator.md")
        self.assertEqual(core.title, "Alfred Core")
        self.assertEqual(core.district.kind, District.Kind.MIDTOWN)
        self.assertEqual(MemoryNode.objects.get(path="scraper/feed.py").district.kind, District.Kind.DOCKS)
        self.assertFalse(MemoryNode.objects.filter(path__contains="png").exists())
        self.assertFalse(MemoryNode.objects.filter(path__startswith=".hidden").exists())
        self.assertFalse(MemoryNode.objects.filter(path__startswith="Templates").exists())

        todo = MemoryNode.objects.get(path="notes/todo.md")
        link = MemoryLink.objects.get(source=core)
        self.assertEqual(link.target, todo)
        back = MemoryLink.objects.get(source=todo)
        self.assertEqual(back.target, core)  # resolved by basename
        self.assertIn("tasks", todo.tags)

    def test_unresolved_link_resolves_when_target_appears(self):
        self.write("a.md", "[[later]]")
        self.sync.full_scan()
        link = MemoryLink.objects.get(target_ref="later")
        self.assertIsNone(link.target)

        self.write("later.md", "hi")
        self.sync.sync_file(self.root / "later.md")
        link.refresh_from_db()
        self.assertEqual(link.target.path, "later.md")

    def test_link_without_extension_resolves_to_python_file(self):
        self.write("scraper/feed.py", "x = 1\n")
        self.write("a.md", "[[scraper/feed]]")
        self.sync.full_scan()
        link = MemoryLink.objects.get(target_ref="scraper/feed")
        self.assertEqual(link.target.path, "scraper/feed.py")

    def test_delete_keeps_incoming_link_unresolved(self):
        self.write("a.md", "[[b]]")
        self.write("b.md", "x")
        self.sync.full_scan()
        target_path = self.root / "b.md"
        target_path.unlink()
        self.assertTrue(self.sync.remove_file(target_path))

        link = MemoryLink.objects.get(target_ref="b")
        self.assertIsNone(link.target)
        self.assertFalse(MemoryNode.objects.filter(path="b.md").exists())

    def test_moving_a_note_keeps_its_links(self):
        # Write the new copy first, then delete the old one (what a folder move looks like).
        self.write("a.md", "[[Guide]]")
        old = self.write("old/Guide.md", "guide")
        self.sync.full_scan()
        self.write("new/Guide.md", "guide")
        self.sync.sync_file(self.root / "new/Guide.md")
        old.unlink()
        self.sync.remove_file(old)
        link = MemoryLink.objects.get(target_ref="Guide")
        self.assertEqual(link.target.path, "new/Guide.md")

    def test_unchanged_file_is_not_rewritten(self):
        path = self.write("a.md", "hello")
        first = self.sync.sync_file(path)
        updated_at = first.updated_at
        second = self.sync.sync_file(path)
        self.assertEqual(second.updated_at, updated_at)

    def test_layout_positions_and_heights_are_set(self):
        self.write("system/a.md", "x" * 5000)
        self.write("system/b.md", "y")
        self.sync.full_scan()
        a = MemoryNode.objects.get(path="system/a.md")
        b = MemoryNode.objects.get(path="system/b.md")
        self.assertNotEqual((a.x, a.z), (b.x, b.z))
        self.assertGreater(a.height, b.height)

    def test_full_scan_removes_stale_nodes(self):
        path = self.write("gone.md", "bye")
        self.sync.full_scan()
        path.unlink()
        counts = self.sync.full_scan()
        self.assertEqual(counts["removed"], 1)
        self.assertFalse(MemoryNode.objects.filter(path="gone.md").exists())


class SeedDemoTests(TestCase):
    def test_seeds_an_empty_folder_and_refuses_a_real_vault(self):
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from city.models import Agent, AgentEvent
        with tempfile.TemporaryDirectory() as tmp:
            call_command("seed_demo", vault=Path(tmp), stdout=open(os.devnull, "w"))
            self.assertTrue((Path(tmp) / ".gotham-demo").exists())
            self.assertGreater(MemoryNode.objects.count(), 20)
            self.assertEqual(Agent.objects.count(), 4)
            self.assertGreater(AgentEvent.objects.count(), 8)
            # Running it again on its own folder is allowed.
            call_command("seed_demo", vault=Path(tmp), stdout=open(os.devnull, "w"))
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "my-note.md").write_text("mine")
            with self.assertRaises(CommandError):
                call_command("seed_demo", vault=Path(tmp), stdout=open(os.devnull, "w"))
            self.assertEqual((Path(tmp) / "my-note.md").read_text(), "mine")


class AgentConfigTests(TestCase):
    AGENT = "---\nname: Nightwing\ndescription: Research specialist. Read-only.\ntools:\n  - read\n  - search\n---\nYou are Nightwing.\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.sync = WorkspaceSync(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def test_agent_file_registers_an_idle_agent_on_its_own_building(self):
        from city.models import Agent
        self.write("Gotham/Agents/Copilot/nightwing/nightwing.agent.md", self.AGENT)
        self.write("Gotham/Agents/README.md", "not an agent")
        self.sync.full_scan()
        agent = Agent.objects.get()
        self.assertEqual(agent.slug, "copilot-nightwing")
        self.assertEqual(agent.name, "Nightwing · Copilot")
        self.assertEqual(agent.provider, "Copilot")
        self.assertEqual(agent.tools, ["read", "search"])
        self.assertEqual(agent.role, "Research specialist.")
        self.assertEqual(agent.status, Agent.Status.IDLE)
        self.assertEqual(agent.current_node.path, "Gotham/Agents/Copilot/nightwing/nightwing.agent.md")

    def test_edit_updates_and_delete_unlinks_but_keeps_the_agent(self):
        from city.models import Agent
        path = self.write("Gotham/Agents/Copilot/nightwing/nightwing.agent.md", self.AGENT)
        self.sync.full_scan()
        self.write("Gotham/Agents/Copilot/nightwing/nightwing.agent.md", self.AGENT.replace("Research specialist.", "Scout."))
        self.sync.sync_file(path)
        self.assertEqual(Agent.objects.get().role, "Scout.")
        path.unlink()
        self.sync.remove_file(path)
        agent = Agent.objects.get()
        self.assertEqual(agent.config_path, "")
        self.assertIsNone(agent.current_node)

    def test_files_outside_the_agents_folder_are_ignored(self):
        from city.models import Agent
        self.write("03 Projects/thing.agent.md", self.AGENT)
        self.sync.full_scan()
        self.assertFalse(Agent.objects.exists())
