import tempfile
import threading
from pathlib import Path

from django.test import SimpleTestCase, override_settings
from watchdog.observers.polling import PollingObserver

from city import watcher

MOUNTS = """\
overlay / overlay rw,relatime 0 0
D:\\134 /vault 9p rw,noatime,aname=drvfs;path=D:\\ 0 0
/dev/sdf /data ext4 rw,relatime 0 0
/dev/sdf /vault/inner\\040folder ext4 rw 0 0
"""


class RecordingSync:
    def __init__(self):
        self.synced = []
        self.done = threading.Event()

    def sync_file(self, path):
        self.synced.append(Path(path).name)
        self.done.set()

    def remove_file(self, path):
        pass


class FilesystemTypeTests(SimpleTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.mounts = Path(self._tmp.name) / "mounts"
        self.mounts.write_text(MOUNTS)

    def tearDown(self):
        self._tmp.cleanup()

    def kind(self, path):
        return watcher.filesystem_type(Path(path), str(self.mounts))

    def test_deepest_mount_wins(self):
        self.assertEqual(self.kind("/vault"), "9p")
        self.assertEqual(self.kind("/vault/Notes/a.md"), "9p")
        self.assertEqual(self.kind("/vault/inner folder/x"), "ext4")  # \040 is a space
        self.assertEqual(self.kind("/data"), "ext4")
        self.assertEqual(self.kind("/vaultish"), "overlay")  # not inside /vault

    def test_missing_mounts_file_is_unknown(self):
        self.assertIsNone(watcher.filesystem_type(Path("/vault"), str(Path(self._tmp.name) / "nope")))


class PollingChoiceTests(SimpleTestCase):
    def test_modes(self):
        root = Path(tempfile.gettempdir())
        with override_settings(WATCH_POLLING="1"):
            self.assertTrue(watcher.should_poll(root))
        with override_settings(WATCH_POLLING="0"):
            self.assertFalse(watcher.should_poll(root))

    def test_auto_polls_only_on_mounts_without_events(self):
        root = Path(tempfile.gettempdir())
        with override_settings(WATCH_POLLING="auto"):
            for kind, expected in (("9p", True), ("cifs", True), ("ext4", False), (None, False)):
                with self.subTest(kind=kind):
                    original = watcher.filesystem_type
                    watcher.filesystem_type = lambda path, kind=kind: kind
                    try:
                        self.assertIs(watcher.should_poll(root), expected)
                    finally:
                        watcher.filesystem_type = original


class PollingWatcherTests(SimpleTestCase):
    @override_settings(WATCH_POLLING="1", WATCH_POLL_SECONDS="0.2")
    def test_polling_watcher_sees_a_new_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = watcher.WorkspaceWatcher(Path(tmp), debounce=0.05)
            self.assertTrue(w.polling)
            self.assertIsInstance(w._observer, PollingObserver)
            sync = RecordingSync()
            w._handler.sync = sync
            w.start()
            try:
                (Path(tmp) / "new-note.md").write_text("Hello from D:")
                self.assertTrue(sync.done.wait(5), "the polling watcher never saw the new file")
            finally:
                w.stop()
            self.assertIn("new-note.md", sync.synced)

    @override_settings(WATCH_POLLING="0")
    def test_native_watcher_when_polling_is_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = watcher.WorkspaceWatcher(Path(tmp))
            self.assertFalse(w.polling)
            self.assertNotIsInstance(w._observer, PollingObserver)
