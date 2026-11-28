import json
from unittest import mock

import httpx
from django.test import TestCase

from city import events, missions
from city.models import Agent, MemoryNode, Mission, MissionStep


def ollama(replies):
    """Fake Ollama: each /api/chat call returns the next reply (a dict becomes JSON content)."""
    calls = []

    def handler(request):
        calls.append(json.loads(request.content))
        reply = replies[min(len(calls) - 1, len(replies) - 1)]
        content = json.dumps(reply) if isinstance(reply, dict) else reply
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}, "done": True})

    patcher = mock.patch.object(missions, "_http", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return patcher, calls


class MissionTests(TestCase):
    def setUp(self):
        self._orig = events.broadcast
        self.sent = []
        events.broadcast = lambda e, p: self.sent.append((e, p))
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/nightwing/nightwing.agent.md", title="nightwing")
        self.nightwing = Agent.objects.create(
            name="Nightwing · Copilot", slug="copilot-nightwing", provider="Copilot",
            description="Read-only research specialist.", tools=["read", "search"],
            config_path=node.path, current_node=node,
        )

    def tearDown(self):
        events.broadcast = self._orig

    def plan(self, reply):
        patcher, calls = ollama([reply])
        with patcher:
            mission = missions.plan_mission("Survey the docs folder", "gemma4:12b")
        return mission, calls

    def test_plan_with_a_crew_step_waits_for_approval(self):
        mission, calls = self.plan({"reply": "Nightwing will survey it.", "steps": [
            {"agent": "copilot-nightwing", "instruction": "Survey 04 Programming Documentation."},
            {"agent": "copilot-ghost", "instruction": "Unknown agents are dropped."},
        ]})
        self.assertEqual(mission.status, Mission.Status.AWAITING)
        self.assertEqual(list(mission.steps.values_list("agent__slug", "status")), [("copilot-nightwing", "pending")])
        system = calls[0]["messages"][0]["content"]
        self.assertIn("copilot-nightwing: Read-only research specialist.", system)
        self.assertIn("format", calls[0])
        self.assertIn("mission.updated", [e for e, _ in self.sent])
        self.assertTrue(Agent.objects.filter(slug="local-alfred").exists())  # Alfred has a beacon

    def test_no_steps_means_alfred_answers_himself(self):
        mission, _ = self.plan({"reply": "Four districts, sir.", "steps": []})
        self.assertEqual(mission.status, Mission.Status.DONE)
        self.assertEqual(mission.summary, "Four districts, sir.")

    def test_bad_plan_fails_cleanly(self):
        mission, _ = self.plan("not json at all")
        self.assertEqual(mission.status, Mission.Status.FAILED)
        self.assertIn("could not plan", mission.error)

    def test_approve_claim_result_and_report(self):
        mission, _ = self.plan({"reply": "Plan.", "steps": [{"agent": "copilot-nightwing", "instruction": "Survey."}]})
        self.assertIsNone(missions.claim_step(["Copilot"], "desktop"))  # nothing before approval
        missions.approve(mission)
        self.assertIsNone(missions.claim_step(["Claude"], "desktop"))   # wrong provider
        step = missions.claim_step(["Copilot"], "desktop")
        self.assertEqual((step.status, step.runner), ("running", "desktop"))
        self.assertIsNone(missions.claim_step(["Copilot"], "laptop"))   # one step at a time
        self.assertEqual(missions.step_payload(step)["cli_id"], "nightwing")

        patcher, calls = ollama(["Sir, Nightwing found three gaps."])
        with patcher:
            missions.record_result(step, ok=True, output="Gaps: Channels, Uvicorn, Gemma.")
        mission.refresh_from_db()
        self.assertEqual(mission.status, Mission.Status.DONE)
        self.assertEqual(mission.summary, "Sir, Nightwing found three gaps.")
        self.assertIn("Gaps: Channels", calls[0]["messages"][1]["content"])

    def test_failed_step_still_gets_a_report(self):
        mission, _ = self.plan({"reply": "Plan.", "steps": [{"agent": "copilot-nightwing", "instruction": "Survey."}]})
        missions.approve(mission)
        step = missions.claim_step(["Copilot"], "desktop")
        patcher, _ = ollama(["Nightwing could not finish, sir."])
        with patcher:
            missions.record_result(step, ok=False, output="", error="copilot not found")
        mission.refresh_from_db()
        self.assertEqual(mission.status, Mission.Status.FAILED)
        self.assertIn("could not finish", mission.summary)

    def test_cancel_stops_queued_steps(self):
        mission, _ = self.plan({"reply": "Plan.", "steps": [{"agent": "copilot-nightwing", "instruction": "Survey."}]})
        missions.cancel(mission)
        self.assertEqual(mission.steps.get().status, MissionStep.Status.CANCELLED)
        with self.assertRaises(ValueError):
            missions.approve(mission)


class MissionApiTests(TestCase):
    def setUp(self):
        self._orig = events.broadcast
        events.broadcast = lambda *a, **k: None
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/nightwing/nightwing.agent.md", title="nightwing")
        Agent.objects.create(name="Nightwing · Copilot", slug="copilot-nightwing", provider="Copilot", config_path=node.path)

    def tearDown(self):
        events.broadcast = self._orig

    def post(self, url, body=None):
        return self.client.post(url, data=json.dumps(body or {}), content_type="application/json")

    def test_full_flow_over_http(self):
        patcher, _ = ollama([{"reply": "On it.", "steps": [{"agent": "copilot-nightwing", "instruction": "Survey."}]}, "Report, sir."])
        with patcher:
            m = self.post("/api/missions/", {"request": "Survey docs", "model": "gemma4:12b"}).json()["mission"]
            self.assertEqual(m["status"], "awaiting_approval")
            self.assertEqual(self.post(f"/api/missions/{m['id']}/approve/").status_code, 200)
            self.assertEqual(self.post(f"/api/missions/{m['id']}/approve/").status_code, 409)
            claim = self.post("/api/missions/steps/claim/", {"providers": ["Copilot"], "runner": "desktop"}).json()
            self.assertEqual(claim["step"]["cli_id"], "nightwing")
            self.assertEqual(self.post("/api/missions/steps/claim/", {"providers": ["Copilot"]}).status_code, 204)
            done = self.post(f"/api/missions/steps/{claim['step']['id']}/result/", {"ok": True, "output": "Found it."}).json()
        self.assertEqual(done["mission"]["status"], "done")
        self.assertEqual(done["mission"]["summary"], "Report, sir.")
        self.assertEqual(len(self.client.get("/api/missions/").json()["missions"]), 1)

    def test_validation(self):
        self.assertEqual(self.post("/api/missions/", {"model": "m"}).status_code, 400)
        self.assertEqual(self.post("/api/missions/", {"request": "x"}).status_code, 400)
        self.assertEqual(self.post("/api/missions/steps/claim/", {}).status_code, 400)
        self.assertEqual(self.post("/api/missions/steps/999/result/", {"ok": True}).status_code, 404)


class DirectMessageTests(TestCase):
    def setUp(self):
        self._orig = events.broadcast
        events.broadcast = lambda *a, **k: None
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/nightwing/nightwing.agent.md", title="nightwing")
        self.agent = Agent.objects.create(name="Nightwing · Copilot", slug="copilot-nightwing", provider="Copilot", config_path=node.path)

    def tearDown(self):
        events.broadcast = self._orig

    def test_direct_message_is_queued_and_the_answer_comes_back(self):
        r = self.client.post("/api/missions/", data=json.dumps({
            "agent": "copilot-nightwing", "request": "What is in 05 Business?",
            "history": [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hey there!"}],
        }), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        m = r.json()["mission"]
        self.assertEqual((m["kind"], m["status"], m["steps"][0]["status"]), ("direct", "running", "queued"))
        step = missions.claim_step(["Copilot"], "desktop")
        self.assertEqual(missions.step_payload(step)["mode"], "direct")
        self.assertIn("Nightwing: Hey there!", step.instruction)   # the conversation so far is included
        self.assertIn("talking directly with the user", step.instruction)
        self.assertIn("not with Alfred", step.instruction)
        self.assertIn("What is in 05 Business?", step.instruction)
        missions.record_result(step, ok=True, output="Two notes, both near-empty.")
        mission = Mission.objects.get(pk=m["id"])
        self.assertEqual((mission.status, mission.summary), ("done", "Two notes, both near-empty."))

    def test_failed_direct_message(self):
        mission = missions.direct_message(self.agent, "Hello")
        step = missions.claim_step(["Copilot"], "desktop")
        missions.record_result(step, ok=False, output="", error="auth required")
        mission.refresh_from_db()
        self.assertEqual(mission.status, "failed")
        self.assertIn("auth required", mission.error)

    def test_only_crew_agents_can_be_messaged(self):
        other = Agent.objects.create(name="Script", slug="script")
        with self.assertRaises(ValueError):
            missions.direct_message(other, "Hello")
        r = self.client.post("/api/missions/", data=json.dumps({"agent": "nobody", "request": "Hi"}), content_type="application/json")
        self.assertEqual(r.status_code, 404)
