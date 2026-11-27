import json
import tempfile
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase

from integrations import gotham_hook as hook


class PayloadTests(SimpleTestCase):
    def test_claude_style_payload(self):
        p = hook.read_payload(json.dumps({"tool_name": "Read", "tool_input": {"file_path": "/v/a.md"}, "cwd": "/v", "agent_type": "Explore"}))
        self.assertEqual((p["tool"], p["input"], p["agent_type"]), ("Read", {"file_path": "/v/a.md"}, "Explore"))

    def test_copilot_style_payload_with_json_string_args(self):
        p = hook.read_payload(json.dumps({"toolName": "view", "toolArgs": json.dumps({"path": "notes/a.md"}), "cwd": "/v"}))
        self.assertEqual((p["tool"], p["input"]), ("view", {"path": "notes/a.md"}))

    def test_bad_input_is_harmless(self):
        self.assertEqual(hook.read_payload("not json"), {})
        self.assertEqual(hook.read_payload("[1, 2]"), {})


class ClassifyTests(SimpleTestCase):
    def test_tool_names(self):
        cases = {"view": "read", "Read": "read", "edit": "write", "str_replace_editor": "write", "create": "write",
                 "Write": "write", "bash": "execute", "Bash": "execute", "grep": "search", "Glob": "search",
                 "TodoWrite": "ignore", "report_intent": "ignore", "web_search": "search", "Task": "other"}
        for tool, kind in cases.items():
            self.assertEqual(hook.classify(tool), kind, tool)


class PathTests(SimpleTestCase):
    def test_paths_inside_and_outside_the_vault(self):
        with tempfile.TemporaryDirectory() as vault:
            self.assertEqual(hook.file_in_vault({"path": f"{vault}/00 Home/Home.md"}, "/", vault), "00 Home/Home.md")
            self.assertEqual(hook.file_in_vault({"file_path": "notes/a.md"}, vault, vault), "notes/a.md")
            self.assertIsNone(hook.file_in_vault({"path": "/etc/passwd"}, vault, vault))
            self.assertIsNone(hook.file_in_vault({"command": "ls"}, vault, vault))
            self.assertIsNone(hook.file_in_vault({"path": "a.md"}, vault, ""))


class IdentityTests(SimpleTestCase):
    def test_subagent_then_launcher_then_cli(self):
        self.assertEqual(hook.agent_identity({"agent_type": "Explore"}, {"GOTHAM_PROVIDER": "Claude"}), ("Explore", "Claude"))
        self.assertEqual(hook.agent_identity({"agent_type": ""}, {"GOTHAM_AGENT": "Nightwing", "COPILOT_CLI": "1"}), ("Nightwing", "Copilot"))
        self.assertEqual(hook.agent_identity({"agent_type": ""}, {}), ("CLI", "Claude"))
        self.assertEqual(hook.slugify("Copilot Nightwing"), "copilot-nightwing")


class ReportTests(SimpleTestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.vault = self._tmp.name
        self.env = {"GOTHAM_VAULT": self.vault}

    def tearDown(self):
        self._tmp.cleanup()

    def reports(self, event, raw):
        return hook.build_reports(event, hook.read_payload(json.dumps(raw)), self.env)

    def test_read_write_execute_search(self):
        self.assertEqual(self.reports("post-tool", {"toolName": "view", "toolArgs": json.dumps({"path": f"{self.vault}/a.md"})}),
                         [{"action": "read", "path": "a.md", "message": "view"}])
        self.assertEqual(self.reports("post-tool", {"tool_name": "Edit", "tool_input": {"file_path": f"{self.vault}/b.md"}})[0]["action"], "write")
        self.assertEqual(self.reports("post-tool", {"tool_name": "Bash", "tool_input": {"command": "ls -la"}}),
                         [{"action": "execute", "message": "ls -la"}])
        self.assertEqual(self.reports("post-tool", {"tool_name": "Grep", "tool_input": {"pattern": "TODO"}})[0]["status"], "reading")
        self.assertEqual(self.reports("post-tool", {"tool_name": "TodoWrite", "tool_input": {}}), [])

    def test_failure_and_lifecycle(self):
        r = self.reports("tool-failure", {"tool_name": "Read", "tool_input": {"file_path": f"{self.vault}/a.md"}, "error": "not found"})
        self.assertEqual(r[0]["action"], "error")
        self.assertIn("not found", r[0]["message"])
        self.assertEqual(self.reports("subagent-start", {})[0]["status"], "executing")
        self.assertEqual(self.reports("stop", {})[0]["status"], "idle")

    def test_main_never_fails_and_prints_json(self):
        with mock.patch.object(hook, "_post", return_value=0) as post, \
             mock.patch("sys.stdin") as stdin, mock.patch("builtins.print") as printed:
            stdin.read.return_value = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}})
            self.assertEqual(hook.main(["gotham_hook.py", "post-tool"]), 0)
        printed.assert_called_with("{}")
        self.assertTrue(post.called)
