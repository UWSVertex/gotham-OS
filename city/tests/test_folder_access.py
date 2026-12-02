import json
import tempfile
from pathlib import Path

from django.test import TestCase

from city import events, missions
from city.models import Agent, MemoryNode, Mission, MissionStep
from integrations import gotham_runner as runner

REFUSAL = "I couldn't read the file. Access to {path} needs approval, and no interactive user was available."


class FolderAccessTests(TestCase):
    def setUp(self):
        self._orig = events.broadcast
        self.sent = []
        events.broadcast = lambda e, p: self.sent.append((e, p))
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.vault = base / "vault"
        self.vault.mkdir()
        self.outside = base / "madrugadao"
        self.outside.mkdir()
        self.outside_file = self.outside / "README.md"
        self.outside_file.write_text("# Car Sales\n")
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/batgirl/batgirl.agent.md", title="batgirl")
        self.batgirl = Agent.objects.create(
            name="Batgirl · Copilot", slug="copilot-batgirl", provider="Copilot",
            config_path=node.path, current_node=node,
        )
        self.mission = Mission.objects.create(request="Read madrugadao", kind=Mission.Kind.DIRECT, status=Mission.Status.RUNNING)
        self.step = MissionStep.objects.create(
            mission=self.mission, order=1, agent=self.batgirl, instruction="Read the README",
            status=MissionStep.Status.RUNNING,
        )

    def tearDown(self):
        events.broadcast = self._orig
        self.tmp.cleanup()

    def refusal(self):
        return REFUSAL.format(path=self.outside_file)

    def test_refusal_names_the_folder_outside_the_vault(self):
        self.assertEqual(missions.access_requests(self.refusal(), self.vault), [str(self.outside)])

    def test_batgirls_live_wording_is_recognised(self):
        text = (
            f"Sorry, Bruce, I couldn't read it. `{self.outside_file}` is outside the Gotham vault. "
            "Both attempts were refused because they needed interactive approval."
        )
        self.assertEqual(missions.access_requests(text, self.vault), [str(self.outside)])

    def test_plain_output_asks_for_nothing(self):
        self.assertEqual(missions.access_requests(f"The title is Car Sales, see {self.outside_file}", self.vault), [])

    def test_folders_inside_the_vault_are_not_offered(self):
        inside = self.vault / "note.md"
        inside.write_text("x")
        text = REFUSAL.format(path=inside)
        self.assertEqual(missions.access_requests(text, self.vault), [])

    def test_missing_paths_are_not_offered(self):
        self.assertEqual(missions.access_requests(REFUSAL.format(path="/no/such/place/x.md"), self.vault), [])

    def test_refused_step_waits_for_approval(self):
        result = missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        self.step.refresh_from_db()
        self.mission.refresh_from_db()
        self.assertEqual(result.status, MissionStep.Status.BLOCKED)
        self.assertEqual(self.step.status, MissionStep.Status.BLOCKED)
        self.assertEqual(self.step.requested_folders, [str(self.outside)])
        self.assertEqual(self.mission.status, Mission.Status.RUNNING)  # the mission stays open

    def test_allow_queues_the_step_again_with_that_folder(self):
        missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        self.step.refresh_from_db()
        missions.grant_access(self.step, [str(self.outside)])
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.QUEUED)
        self.assertEqual(self.step.granted_folders, [str(self.outside)])
        claimed = missions.claim_step(["copilot"], "test-runner")
        self.assertEqual(claimed.id, self.step.id)
        cmd = runner.build_command(missions.step_payload(claimed))
        self.assertIn("--add-dir", cmd)
        self.assertEqual(cmd[cmd.index("--add-dir") + 1], str(self.outside))

    def test_cannot_allow_a_folder_the_agent_did_not_ask_for(self):
        missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        self.step.refresh_from_db()
        with self.assertRaises(ValueError):
            missions.grant_access(self.step, ["/etc"])
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.BLOCKED)

    def test_deny_fails_the_step_and_finishes_the_mission(self):
        missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        self.step.refresh_from_db()
        missions.deny_access(self.step)
        self.step.refresh_from_db()
        self.mission.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.FAILED)
        self.assertIn("was not allowed", self.step.error)
        self.assertEqual(self.mission.status, Mission.Status.FAILED)

    def test_still_refused_after_approval_does_not_ask_again(self):
        self.step.granted_folders = [str(self.outside)]
        self.step.save(update_fields=["granted_folders"])
        result = missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.FAILED)
        self.assertNotEqual(getattr(result, "status", None), MissionStep.Status.BLOCKED)

    def test_access_endpoint_allows_and_denies(self):
        missions.finish_step(self.step, True, self.refusal(), "", self.vault)
        response = self.client.post(
            f"/api/missions/steps/{self.step.id}/access/",
            data=json.dumps({"allow": True, "folders": [str(self.outside)]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.step.refresh_from_db()
        self.assertEqual(self.step.status, MissionStep.Status.QUEUED)

    def test_access_endpoint_rejects_answers_when_not_blocked(self):
        response = self.client.post(
            f"/api/missions/steps/{self.step.id}/access/",
            data=json.dumps({"allow": False}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 409)
