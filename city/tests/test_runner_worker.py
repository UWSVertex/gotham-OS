from pathlib import Path
from unittest import mock

from django.test import TestCase, override_settings

from city import events, runner_worker
from city.models import Agent, MemoryNode, Mission, MissionStep


class InlineRunnerTests(TestCase):
    def setUp(self):
        self._orig = events.broadcast
        events.broadcast = lambda e, p: None
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/nightwing/nightwing.agent.md", title="nightwing")
        self.agent = Agent.objects.create(
            name="Nightwing · Copilot", slug="copilot-nightwing", provider="Copilot",
            description="Read-only research specialist.", tools=["read", "search"],
            config_path=node.path, current_node=node,
        )
        self.mission = Mission.objects.create(request="look", kind=Mission.Kind.MISSION, status=Mission.Status.RUNNING)
        self.step = MissionStep.objects.create(
            mission=self.mission, order=1, agent=self.agent, instruction="Find the bridges.",
            status=MissionStep.Status.QUEUED,
        )

    def tearDown(self):
        events.broadcast = self._orig

    def test_runs_a_queued_step_and_records_the_report(self):
        runner = runner_worker.InlineRunner(Path("/vault"), name="test-host")
        with mock.patch("integrations.gotham_runner.run_step", return_value=(True, "Three bridges.", "")) as run:
            self.assertTrue(runner.run_once())
        payload = run.call_args.args[0]
        self.assertEqual(payload["instruction"], "Find the bridges.")
        self.assertEqual(payload["provider"], "Copilot")
        self.assertEqual(run.call_args.args[1], "/vault")
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.DONE)
        self.assertEqual(self.step.output, "Three bridges.")
        self.assertEqual(self.step.runner, "test-host")

    def test_failed_step_is_recorded_as_failed(self):
        runner = runner_worker.InlineRunner(Path("/vault"))
        with mock.patch("integrations.gotham_runner.run_step", return_value=(False, "", "boom")):
            runner.run_once()
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.FAILED)
        self.assertEqual(self.step.error, "boom")

    def test_nothing_queued_returns_false_without_running(self):
        self.step.status = MissionStep.Status.DONE
        self.step.save()
        runner = runner_worker.InlineRunner(Path("/vault"))
        with mock.patch("integrations.gotham_runner.run_step") as run:
            self.assertFalse(runner.run_once())
        run.assert_not_called()

    def test_start_and_stop_the_thread(self):
        runner = runner_worker.InlineRunner(Path("/vault"), poll=0.05)
        with mock.patch.object(runner_worker.missions, "claim_step", return_value=None):
            runner.start()
            runner.stop()
        self.assertFalse(runner._thread.is_alive())

    @mock.patch("city.runner_worker.shutil.which", return_value=None)
    def test_off_without_copilot_cli(self, _which):
        self.assertIsNone(runner_worker.start_inline_runner())

    @mock.patch("city.runner_worker.shutil.which", return_value="/usr/bin/copilot")
    @mock.patch.dict("os.environ", {"GOTHAM_INLINE_RUNNER": "0"})
    def test_switched_off_by_environment(self, _which):
        self.assertIsNone(runner_worker.start_inline_runner())

    @mock.patch("city.runner_worker.shutil.which", return_value="/usr/bin/copilot")
    def test_starts_when_copilot_present(self, _which):
        with mock.patch.object(runner_worker.InlineRunner, "start") as start:
            runner = runner_worker.start_inline_runner()
        start.assert_called_once()
        self.assertIsNotNone(runner)

    @mock.patch("city.runner_worker.shutil.which", return_value="/usr/bin/copilot")
    def test_inline_runner_uses_given_vault(self, _which):
        with mock.patch.object(runner_worker.InlineRunner, "start"):
            runner = runner_worker.start_inline_runner(Path("/tmp/some-vault"))
        self.assertEqual(runner.vault, Path("/tmp/some-vault"))
