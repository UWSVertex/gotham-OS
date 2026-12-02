import os
import urllib.request
from unittest import mock

from django.test import SimpleTestCase

from desktop import launcher


class LauncherTests(SimpleTestCase):
    def test_free_port_is_a_valid_port_number(self):
        port = launcher.find_free_port()
        self.assertTrue(1024 <= port <= 65535)

    def test_url_puts_token_in_fragment_only(self):
        url = launcher.build_url(8123, "abc")
        self.assertEqual(url, "http://127.0.0.1:8123/#token=abc")
        self.assertNotIn("?", url)
        self.assertNotIn("token", url.split("#", 1)[0])

    def test_url_without_token_has_no_fragment(self):
        self.assertEqual(launcher.build_url(8000, "", host="0.0.0.0"), "http://127.0.0.1:8000/")

    def test_keep_env_token_uses_the_environment(self):
        with mock.patch.dict(os.environ, {"AGENTOS_API_TOKEN": "from-env"}, clear=False):
            self.assertEqual(launcher.configure_environment(keep_token=True), "from-env")
            self.assertEqual(os.environ["AGENTOS_API_TOKEN"], "from-env")

    def test_configure_environment_sets_a_fresh_token(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            first = launcher.configure_environment()
            second = launcher.configure_environment()
            self.assertNotEqual(first, second)
            self.assertEqual(os.environ["AGENTOS_API_TOKEN"], second)
            self.assertEqual(os.environ["AGENTOS_DEBUG"], os.environ.get("AGENTOS_DEBUG", "0"))

    def test_tool_folders_are_added_to_path_when_they_exist(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as home:
            (Path(home) / ".local" / "bin").mkdir(parents=True)
            env = {"PATH": "/usr/bin:/bin", "HOME": home}
            with mock.patch.dict(os.environ, {"HOME": home}):
                launcher.add_tool_folders_to_path(env)
            parts = env["PATH"].split(os.pathsep)
            self.assertEqual(parts[:2], ["/usr/bin", "/bin"])
            self.assertIn(str(Path(home) / ".local" / "bin"), parts)
            for folder in parts[2:]:
                self.assertTrue(Path(folder).is_dir())  # only folders that exist are added

    def test_tool_folders_are_not_added_twice(self):
        env = {"PATH": "/usr/bin:/opt/homebrew/bin"}
        with mock.patch("desktop.launcher.Path.is_dir", return_value=True):
            launcher.add_tool_folders_to_path(env)
        self.assertEqual(env["PATH"].split(os.pathsep).count("/opt/homebrew/bin"), 1)

    def test_configure_environment_leaves_secret_key_unset(self):
        env = {k: v for k, v in os.environ.items() if k != "AGENTOS_SECRET_KEY"}
        with mock.patch.dict(os.environ, env, clear=True):
            launcher.configure_environment()
            self.assertNotIn("AGENTOS_SECRET_KEY", os.environ)

    def test_server_starts_serves_the_page_and_stops(self):
        port = launcher.find_free_port()
        running = launcher.start_server(port)
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn(b"<title>Gotham Agent OS</title>", resp.read())
        finally:
            running.stop()
        self.assertFalse(running.thread.is_alive())
