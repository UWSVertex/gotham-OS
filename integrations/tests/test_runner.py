from unittest import mock

from django.test import SimpleTestCase

from integrations import gotham_runner as runner

STEP = {"id": 1, "provider": "Copilot", "cli_id": "nightwing", "agent_name": "Nightwing · Copilot", "instruction": "Survey 04."}


class RunnerTests(SimpleTestCase):
    def test_command_for_copilot(self):
        cmd = runner.build_command(STEP)
        self.assertEqual(cmd[:3], ["copilot", "--agent", "nightwing"])
        self.assertIn("Survey 04.", cmd[4])
        self.assertIn("-s", cmd)

    def test_other_providers_are_refused(self):
        with self.assertRaises(ValueError):
            runner.build_command({**STEP, "provider": "Claude"})

    def test_run_step_sets_the_agent_for_the_hook(self):
        done = mock.Mock(returncode=0, stdout="Report text\n", stderr="")
        with mock.patch("subprocess.run", return_value=done) as run:
            ok, out, err = runner.run_step(STEP, "/vault", {})
        self.assertEqual((ok, out, err), (True, "Report text", ""))
        env = run.call_args.kwargs["env"]
        self.assertEqual((env["GOTHAM_AGENT"], env["GOTHAM_PROVIDER"]), ("Nightwing", "Copilot"))
        self.assertEqual(run.call_args.kwargs["cwd"], "/vault")

    def test_failures_are_reported_not_raised(self):
        with mock.patch("subprocess.run", side_effect=FileNotFoundError):
            self.assertFalse(runner.run_step(STEP, "/vault", {})[0])
        bad = mock.Mock(returncode=1, stdout="", stderr="auth required")
        with mock.patch("subprocess.run", return_value=bad):
            ok, _, err = runner.run_step(STEP, "/vault", {})
        self.assertFalse(ok)
        self.assertIn("auth required", err)


class DirectPromptTests(SimpleTestCase):
    def test_direct_messages_use_the_conversational_prompt(self):
        cmd = runner.build_command({**STEP, "mode": "direct", "instruction": "Hello there"})
        self.assertIn("Message from the user", cmd[4])
        self.assertNotIn("Mission step from Alfred", cmd[4])
