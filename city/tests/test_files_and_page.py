import json
import tempfile
from pathlib import Path

from django.test import TestCase, override_settings

from city.models import MemoryNode
from city.sync import WorkspaceSync


class FileApiTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.override = override_settings(WORKSPACE_ROOT=self.root, DATA_DIR=self.root.parent / f"{self.root.name}-data", HOME_ROOT=self.root)
        self.override.enable()
        (self.root / "system").mkdir()
        (self.root / "system" / "alfred.md").write_text("---\ntitle: Alfred\n---\nSee [[notes/plan]] #core")
        (self.root / "notes").mkdir()
        (self.root / "notes" / "plan.md").write_text("Plan [[alfred]] and [[ghost]]")
        WorkspaceSync(self.root).full_scan()

    def tearDown(self):
        self.override.disable()
        self._tmp.cleanup()

    def test_get_returns_content_metadata_and_links(self):
        r = self.client.get("/api/files/", {"path": "system/alfred.md"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["title"], "Alfred")
        self.assertIn("[[notes/plan]]", data["content"])
        self.assertEqual(data["links_out"][0]["target"], "notes/plan.md")
        self.assertEqual(data["links_in"][0]["source"], "notes/plan.md")
        self.assertIn("core", data["tags"])
        self.assertFalse(data["truncated"])

    def test_unresolved_link_is_reported_with_its_ref(self):
        data = self.client.get("/api/files/", {"path": "notes/plan.md"}).json()
        ghost = [l for l in data["links_out"] if l["target_ref"] == "ghost"][0]
        self.assertIsNone(ghost["target"])

    def test_missing_or_untracked_path_is_404(self):
        self.assertEqual(self.client.get("/api/files/", {"path": "nope.md"}).status_code, 404)
        self.assertEqual(self.client.get("/api/files/").status_code, 400)

    def test_path_escape_is_refused_even_if_a_node_row_exists(self):
        outside = self.root.parent / "secret.md"
        outside.write_text("do not read")
        MemoryNode.objects.create(path="../secret.md", title="evil")
        self.assertEqual(self.client.get("/api/files/", {"path": "../secret.md"}).status_code, 404)
        outside.unlink()

    def test_save_writes_file_and_updates_graph(self):
        body = json.dumps({"content": "Rewritten [[notes/plan]] #fresh"})
        r = self.client.post("/api/files/?path=system/alfred.md", data=body, content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((self.root / "system" / "alfred.md").read_text(), "Rewritten [[notes/plan]] #fresh")
        node = MemoryNode.objects.get(path="system/alfred.md")
        self.assertIn("fresh", node.tags)
        self.assertFalse((self.root / "system" / ".alfred.md.agentos-tmp").exists())

    def test_save_rejects_bad_bodies(self):
        url = "/api/files/?path=system/alfred.md"
        self.assertEqual(self.client.post(url, data="{", content_type="application/json").status_code, 400)
        self.assertEqual(self.client.post(url, data=json.dumps({"content": 5}), content_type="application/json").status_code, 400)

    @override_settings(AGENTOS_API_TOKEN="tok")
    def test_token_protects_file_api(self):
        self.assertEqual(self.client.get("/api/files/", {"path": "system/alfred.md"}).status_code, 401)


class SavedVaultFileApiTests(TestCase):
    def test_files_api_reads_from_saved_vault(self):
        from city import vault
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            default, chosen = base / "default", base / "chosen"
            default.mkdir()
            chosen.mkdir()
            (chosen / "case.md").write_text("Penguin file")
            with override_settings(DATA_DIR=base, HOME_ROOT=base, WORKSPACE_ROOT=default):
                WorkspaceSync(chosen).full_scan()
                vault.save_vault(chosen)
                r = self.client.get("/api/files/", {"path": "case.md"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["content"], "Penguin file")


class PageTests(TestCase):
    def test_home_page_loads_module_and_importmap(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("<title>Gotham Agent OS</title>", html)
        self.assertIn('type="importmap"', html)
        self.assertIn("city/app.js", html)
        self.assertIn("city/vendor/three.module.js", html)
        self.assertIn('id="city-ws-path"', html)

    def test_page_shows_saved_vault_name(self):
        from city import vault
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            (base / "Batcave Vault").mkdir()
            with override_settings(DATA_DIR=base, HOME_ROOT=base):
                vault.save_vault(base / "Batcave Vault")
                html = self.client.get("/").content.decode()
        self.assertIn("Batcave Vault", html)



class StaticCachingTests(TestCase):
    async def test_static_files_must_be_revalidated(self):
        from asgiref.testing import ApplicationCommunicator
        from agentos.asgi import application
        comm = ApplicationCommunicator(application, {
            "type": "http", "method": "GET", "path": "/static/city/app.js", "raw_path": b"/static/city/app.js",
            "query_string": b"", "headers": [(b"host", b"127.0.0.1")], "http_version": "1.1", "scheme": "http",
            "server": ("127.0.0.1", 8000), "client": ("127.0.0.1", 1234),
        })
        await comm.send_input({"type": "http.request", "body": b"", "more_body": False})
        start = await comm.receive_output(timeout=5)
        self.assertEqual(start["status"], 200)
        self.assertIn((b"cache-control", b"no-cache"), start["headers"])
