import os
import stat
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase, override_settings

from agentos.secret import load_or_create_secret_key
from city import vault, workspace_runtime
from city.models import MemoryNode
from city.sync import WorkspaceSync
from city.workspace_runtime import WorkspaceRuntime


class SecretKeyTests(SimpleTestCase):
    def test_secret_key_created_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = load_or_create_secret_key(Path(tmp))
            second = load_or_create_secret_key(Path(tmp))
            mode = stat.S_IMODE(os.stat(Path(tmp) / "secret_key").st_mode)
        self.assertEqual(first, second)
        self.assertGreaterEqual(len(first), 40)
        self.assertEqual(mode, 0o600)


class FakeWatcher:
    def __init__(self, root):
        self.root = Path(root)
        self.started = self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class FakeRunner(FakeWatcher):
    pass


class RuntimeTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name).resolve()
        self.data, self.default, self.a, self.b = base / "data", base / "default", base / "A", base / "B"
        for d in (self.data, self.default, self.a, self.b):
            d.mkdir()
        (self.a / "old.md").write_text("Old case")
        (self.b / "new.md").write_text("New case")
        self.override = override_settings(DATA_DIR=self.data, HOME_ROOT=base, WORKSPACE_ROOT=self.default)
        self.override.enable()
        self.watchers, self.runners = [], []

        def watcher_factory(root):
            w = FakeWatcher(root)
            self.watchers.append(w)
            return w

        def runner_factory(root):
            r = FakeRunner(root)
            r.start()
            self.runners.append(r)
            return r

        self.rt = WorkspaceRuntime(watcher_factory=watcher_factory, runner_factory=runner_factory)

    def tearDown(self):
        workspace_runtime.set_runtime(None)
        self.override.disable()
        self._tmp.cleanup()

    def test_switch_stops_old_and_starts_new(self):
        self.rt.start()
        self.rt.switch(self.b)
        old_w, new_w = self.watchers
        old_r, new_r = self.runners
        self.assertTrue(old_w.stopped and old_r.stopped)
        self.assertEqual(old_w.root, self.default)
        self.assertEqual((new_w.root, new_r.root), (self.b, self.b))
        self.assertTrue(new_w.started and new_r.started)
        self.assertEqual(vault.saved_vault(), self.b)

    def test_switch_rescans_and_drops_old_buildings(self):
        WorkspaceSync(self.a).full_scan()
        self.rt.start()
        counts = self.rt.switch(self.b)
        self.assertEqual(list(MemoryNode.objects.values_list("path", flat=True)), ["new.md"])
        self.assertEqual(counts, {"synced": 1, "removed": 1})
        self.assertEqual((self.a / "old.md").read_text(), "Old case")

    def test_switch_to_default_clears_choice(self):
        self.rt.start()
        self.rt.switch(self.b)
        self.rt.switch(None)
        self.assertIsNone(vault.saved_vault())
        self.assertEqual(self.watchers[-1].root, self.default)

    def test_runner_factory_may_return_none(self):
        rt = WorkspaceRuntime(watcher_factory=FakeWatcher, runner_factory=lambda root: None)
        rt.start()
        rt.switch(self.b)
        rt.stop()

    def test_watcher_failure_still_starts_runner_and_returns_counts(self):
        def broken_watcher(root):
            w = FakeWatcher(root)
            if Path(root) == self.b:
                def boom():
                    raise OSError("inotify watch limit reached")
                w.start = boom
            return w

        rt = WorkspaceRuntime(watcher_factory=broken_watcher, runner_factory=lambda root: FakeRunner(root))
        rt.start()
        counts = rt.switch(self.b)
        self.assertEqual(counts["synced"], 1)
        self.assertIsNotNone(rt._runner)
        self.assertEqual(rt._runner.root, self.b)
        rt.stop()

    def test_switch_vault_without_runtime(self):
        workspace_runtime.set_runtime(None)
        counts = workspace_runtime.switch_vault(self.b)
        self.assertEqual(vault.saved_vault(), self.b)
        self.assertEqual(counts["synced"], 1)
        self.assertTrue(MemoryNode.objects.filter(path="new.md").exists())

    def test_switch_vault_uses_the_runtime(self):
        self.rt.start()
        workspace_runtime.set_runtime(self.rt)
        workspace_runtime.switch_vault(self.b)
        self.assertEqual(self.watchers[-1].root, self.b)
