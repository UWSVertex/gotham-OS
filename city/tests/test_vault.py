import os
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from city import vault


class VaultChoiceTests(SimpleTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name).resolve()
        self.data = base / "data"
        self.home = base / "home"
        self.default = base / "default"
        self.outside = base / "outside"
        for d in (self.data, self.home, self.default, self.outside):
            d.mkdir()
        self.override = override_settings(DATA_DIR=self.data, HOME_ROOT=self.home, WORKSPACE_ROOT=self.default)
        self.override.enable()

    def tearDown(self):
        self.override.disable()
        self._tmp.cleanup()

    def test_no_choice_uses_default(self):
        self.assertEqual(vault.current_workspace_root(), self.default)

    def test_saved_choice_is_used(self):
        (self.home / "V").mkdir()
        vault.save_vault(self.home / "V")
        self.assertEqual(vault.current_workspace_root(), self.home / "V")

    def test_missing_saved_folder_falls_back(self):
        (self.home / "V").mkdir()
        vault.save_vault(self.home / "V")
        (self.home / "V").rmdir()
        self.assertEqual(vault.current_workspace_root(), self.default)
        self.assertEqual(vault.saved_vault(), self.home / "V")

    def test_broken_json_means_no_choice(self):
        vault.vault_file().write_text("{")
        self.assertIsNone(vault.saved_vault())
        self.assertEqual(vault.current_workspace_root(), self.default)

    def test_clear_vault(self):
        (self.home / "V").mkdir()
        vault.save_vault(self.home / "V")
        vault.clear_vault()
        self.assertIsNone(vault.saved_vault())
        self.assertEqual(vault.current_workspace_root(), self.default)

    def test_display_round_trip(self):
        (self.home / "a" / "b").mkdir(parents=True)
        self.assertEqual(vault.to_display(self.home / "a" / "b"), "~/a/b")
        self.assertEqual(vault.to_display(self.home), "~")
        self.assertEqual(vault.to_display(self.default), str(self.default))
        self.assertEqual(vault.from_display("~/a/b"), (self.home / "a" / "b").resolve())
        self.assertEqual(vault.from_display("~"), self.home)

    def test_from_display_rejects_escape(self):
        os.symlink(self.outside, self.home / "out")
        for bad in ("~/../outside", "/etc", "~/out", "relative/path"):
            with self.subTest(bad=bad), self.assertRaises(vault.VaultPathError):
                vault.from_display(bad)

    def test_from_display_rejects_hidden_folders(self):
        (self.home / ".config" / "gh").mkdir(parents=True)
        for bad in ("~/.config", "~/.config/gh"):
            with self.subTest(bad=bad), self.assertRaises(vault.VaultPathError):
                vault.from_display(bad)

    def test_no_drives_when_browse_roots_empty(self):
        with override_settings(BROWSE_ROOTS=""):
            self.assertEqual(vault.root_labels(), ["~"])

    def test_configured_drive_round_trip(self):
        drive = self.outside
        (drive / "Notes" / "V").mkdir(parents=True)
        with override_settings(BROWSE_ROOTS=f"D:/={drive}, bad, =/x, ~={self.data}, E:={self.data / 'nope'}"):
            self.assertEqual(vault.root_labels(), ["~", "D:"])
            self.assertEqual(vault.to_display(drive / "Notes" / "V"), "D:/Notes/V")
            self.assertEqual(vault.to_display(drive), "D:")
            self.assertEqual(vault.from_display("D:/Notes/V"), (drive / "Notes" / "V").resolve())
            self.assertTrue(vault.is_root(drive))
            self.assertTrue(vault.is_root(self.home))
            self.assertFalse(vault.is_root(drive / "Notes"))
            for bad in ("D:/../data", "D:/.git", "E:/x", "D:x"):
                with self.subTest(bad=bad), self.assertRaises(vault.VaultPathError):
                    vault.from_display(bad)

    def test_list_folders_on_a_drive_hides_system_folders(self):
        drive = self.outside
        for name in ("Notes", "$RECYCLE.BIN", "System Volume Information", ".git"):
            (drive / name).mkdir()
        with override_settings(BROWSE_ROOTS=f"D:={drive}"):
            self.assertEqual(vault.list_folders(drive), [{"name": "Notes", "path": "D:/Notes", "obsidian": False}])

    def test_list_folders(self):
        (self.home / "B").mkdir()
        (self.home / "a" / ".obsidian").mkdir(parents=True)
        (self.home / ".hidden").mkdir()
        (self.home / "file.md").write_text("x")
        os.symlink(self.outside, self.home / "out")
        self.assertEqual(
            vault.list_folders(self.home),
            [
                {"name": "a", "path": "~/a", "obsidian": True},
                {"name": "B", "path": "~/B", "obsidian": False},
            ],
        )
