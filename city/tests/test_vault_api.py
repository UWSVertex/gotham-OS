import json
import os
import tempfile
import unittest
from pathlib import Path

from django.test import TestCase, override_settings

from city import vault, workspace_runtime


class VaultApiTests(TestCase):
    def setUp(self):
        workspace_runtime.set_runtime(None)
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name).resolve()
        self.data, self.home, self.default = base / "data", base / "home", base / "default"
        for d in (self.data, self.home, self.default):
            d.mkdir()
        (self.home / "Docs" / "V" / ".obsidian").mkdir(parents=True)
        (self.home / "Docs" / "V" / "case.md").write_text("Riddler case")
        (self.default / "old.md").write_text("Old default note")
        self.override = override_settings(DATA_DIR=self.data, HOME_ROOT=self.home, WORKSPACE_ROOT=self.default)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self._tmp.cleanup()

    def post(self, path, **extra):
        return self.client.post("/api/vault/", json.dumps({"path": path}), content_type="application/json", **extra)

    def test_get_with_no_choice(self):
        data = self.client.get("/api/vault/").json()
        self.assertEqual(data["current"], str(self.default))
        self.assertFalse(data["chosen"])
        self.assertIsNone(data["missing"])
        self.assertEqual(data["default"], str(self.default))
        self.assertFalse(data["default_empty"])
        self.assertEqual(data["home"], "~")

    def test_browse_home_lists_folders(self):
        data = self.client.get("/api/vault/browse/").json()
        self.assertEqual(data["path"], "~")
        self.assertIsNone(data["parent"])
        self.assertEqual(data["folders"], [{"name": "Docs", "path": "~/Docs", "obsidian": False}])

    def test_browse_subfolder_marks_obsidian(self):
        data = self.client.get("/api/vault/browse/", {"path": "~/Docs/V"}).json()
        self.assertEqual(data["parent"], "~/Docs")
        self.assertTrue(data["obsidian"])

    def test_browse_outside_home_is_400(self):
        for bad in ("~/../", "/etc"):
            with self.subTest(bad=bad):
                self.assertEqual(self.client.get("/api/vault/browse/", {"path": bad}).status_code, 400)

    def test_browse_missing_folder_is_404(self):
        self.assertEqual(self.client.get("/api/vault/browse/", {"path": "~/nope"}).status_code, 404)

    @unittest.skipIf(os.geteuid() == 0, "root can read any folder")
    def test_browse_unreadable_folder_is_403(self):
        locked = self.home / "locked"
        locked.mkdir()
        locked.chmod(0)
        try:
            r = self.client.get("/api/vault/browse/", {"path": "~/locked"})
        finally:
            locked.chmod(0o700)
        self.assertEqual(r.status_code, 403)
        self.assertIn("error", r.json())

    def test_pick_folder_switches_the_vault(self):
        from city.sync import WorkspaceSync

        WorkspaceSync(self.default).full_scan()
        r = self.post("~/Docs/V")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["chosen"])
        self.assertEqual(data["current"], "~/Docs/V")
        self.assertEqual(data["scan"], {"synced": 1, "removed": 1})
        self.assertEqual(self.client.get("/api/files/", {"path": "case.md"}).json()["content"], "Riddler case")
        self.assertEqual(self.client.get("/api/files/", {"path": "old.md"}).status_code, 404)

    def test_pick_default_clears_choice(self):
        self.post("~/Docs/V")
        data = self.post("default").json()
        self.assertFalse(data["chosen"])
        self.assertIsNone(vault.saved_vault())

    def test_pick_outside_home_is_400(self):
        for bad in ("/etc", "~/../data", "~/Docs/V/case.md", "~/nope", ""):
            with self.subTest(bad=bad):
                self.assertEqual(self.post(bad).status_code, 400)
        self.assertIsNone(vault.saved_vault())

    def test_pick_home_itself_or_hidden_is_400(self):
        (self.home / ".config").mkdir()
        for bad in ("~", "~/.config"):
            with self.subTest(bad=bad):
                self.assertEqual(self.post(bad).status_code, 400)
        self.assertIsNone(vault.saved_vault())

    def test_drive_can_be_browsed_and_picked(self):
        drive = Path(self._tmp.name).resolve() / "drive"
        (drive / "Brain" / ".obsidian").mkdir(parents=True)
        (drive / "Brain" / "note.md").write_text("On D")
        with override_settings(BROWSE_ROOTS=f"D:={drive}"):
            self.assertEqual(self.client.get("/api/vault/").json()["roots"], ["~", "D:"])
            top = self.client.get("/api/vault/browse/", {"path": "D:"}).json()
            self.assertIsNone(top["parent"])
            self.assertEqual(top["roots"], ["~", "D:"])
            self.assertEqual(top["folders"], [{"name": "Brain", "path": "D:/Brain", "obsidian": True}])
            self.assertEqual(self.client.get("/api/vault/browse/", {"path": "D:/Brain"}).json()["parent"], "D:")
            self.assertEqual(self.post("D:").status_code, 400)  # a whole drive is too big
            r = self.post("D:/Brain")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["current"], "D:/Brain")
            self.assertEqual(vault.saved_vault(), drive / "Brain")

    def test_pick_needs_json_content_type(self):
        r = self.client.post("/api/vault/", json.dumps({"path": "~/Docs/V"}), content_type="text/plain")
        self.assertEqual(r.status_code, 415)
        self.assertIsNone(vault.saved_vault())

    def test_file_save_needs_json_content_type(self):
        from city.sync import WorkspaceSync

        WorkspaceSync(self.default).full_scan()
        r = self.client.post("/api/files/?path=old.md", json.dumps({"content": "hacked"}), content_type="text/plain")
        self.assertEqual(r.status_code, 415)
        self.assertEqual((self.default / "old.md").read_text(), "Old default note")

    def test_pick_refused_while_a_crew_step_runs(self):
        from city.models import Mission, MissionStep

        mission = Mission.objects.create(request="look", kind=Mission.Kind.MISSION, status=Mission.Status.RUNNING)
        MissionStep.objects.create(mission=mission, order=1, instruction="x", status=MissionStep.Status.RUNNING)
        r = self.post("~/Docs/V")
        self.assertEqual(r.status_code, 409)
        self.assertIsNone(vault.saved_vault())

    def test_saved_but_deleted_folder_is_reported_missing(self):
        gone = self.home / "Gone"
        gone.mkdir()
        vault.save_vault(gone)
        gone.rmdir()
        data = self.client.get("/api/vault/").json()
        self.assertFalse(data["chosen"])
        self.assertEqual(data["missing"], "~/Gone")

    @override_settings(AGENTOS_API_TOKEN="tok")
    def test_token_required(self):
        self.assertEqual(self.client.get("/api/vault/").status_code, 401)
        self.assertEqual(self.client.get("/api/vault/browse/").status_code, 401)
        self.assertEqual(self.post("~/Docs/V").status_code, 401)
        ok = self.client.get("/api/vault/", HTTP_AUTHORIZATION="Bearer tok")
        self.assertEqual(ok.status_code, 200)
