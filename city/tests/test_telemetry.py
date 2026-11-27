import json

from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.db import connection

from city import events
from city.client import AgentOSClient, AgentOSError
from city.models import Agent, AgentEvent, MemoryLink, MemoryNode
from city.services import register_agent, report


def make_node(path: str, **kw) -> MemoryNode:
    return MemoryNode.objects.create(path=path, title=path.rsplit("/", 1)[-1], **kw)


class BroadcastRecorder:
    """Captures events.broadcast calls instead of needing a WebSocket."""

    def __init__(self):
        self.sent: list[tuple[str, dict]] = []

    def __call__(self, event, payload):
        self.sent.append((event, payload))

    def names(self):
        return [name for name, _ in self.sent]


class TelemetryServiceTests(TestCase):
    def setUp(self):
        self.recorder = BroadcastRecorder()
        self._orig = events.broadcast
        import city.services as services_module
        self.services_module = services_module
        services_module.events.broadcast = self.recorder  # type: ignore[attr-defined]
        self.alfred, _ = register_agent("Alfred", role="Butler")
        self.a = make_node("notes/a.md", size_bytes=10)
        self.b = make_node("notes/b.md", size_bytes=10)
        MemoryLink.objects.create(source=self.a, target=self.b, target_ref="b")

    def tearDown(self):
        self.services_module.events.broadcast = self._orig  # type: ignore[attr-defined]

    def test_move_updates_agent_and_broadcasts_moved_and_pulse(self):
        self.recorder.sent.clear()
        report(self.alfred, "move", path="notes/a.md")
        report(self.alfred, "move", path="notes/b.md")
        self.alfred.refresh_from_db()
        self.assertEqual(self.alfred.current_node, self.b)
        self.assertIn("agent.moved", self.recorder.names())
        self.assertIn("link.pulsed", self.recorder.names())
        link = MemoryLink.objects.get()
        self.assertEqual(link.pulse_count, 1)
        self.assertIsNotNone(link.last_pulsed_at)

    def test_read_sets_status_and_access_count(self):
        report(self.alfred, "read", path="notes/a.md")
        self.alfred.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual(self.alfred.status, Agent.Status.READING)
        self.assertEqual(self.a.access_count, 1)
        self.assertIsNotNone(self.a.last_accessed_at)

    def test_error_sets_error_status_and_status_event_fires(self):
        self.recorder.sent.clear()
        report(self.alfred, "error", message="boom")
        self.assertIn("agent.status", self.recorder.names())
        self.alfred.refresh_from_db()
        self.assertEqual(self.alfred.status, Agent.Status.ERROR)

    def test_every_report_writes_an_event_row(self):
        report(self.alfred, "note", message="hello")
        self.assertEqual(AgentEvent.objects.filter(agent=self.alfred).count(), 1)

    def test_unknown_action_and_status_are_rejected(self):
        from city.services import TelemetryError
        with self.assertRaises(TelemetryError):
            report(self.alfred, "dance")
        with self.assertRaises(TelemetryError):
            report(self.alfred, "status", status="sleepy")

    def test_move_without_path_is_rejected(self):
        from city.services import TelemetryError
        with self.assertRaises(TelemetryError):
            report(self.alfred, "move")

    def test_report_stays_at_a_fixed_number_of_queries(self):
        """Guard against N+1 regressions in the hot path."""
        with CaptureQueriesContext(connection) as ctx:
            report(self.alfred, "read", path="notes/a.md")
        self.assertLessEqual(len(ctx.captured_queries), 10)


class ApiTests(TestCase):
    def setUp(self):
        self.recorder = BroadcastRecorder()
        import city.services as services_module
        self.services_module = services_module
        self._orig = events.broadcast
        services_module.events.broadcast = self.recorder  # type: ignore[attr-defined]
        make_node("notes/a.md", size_bytes=10)

    def tearDown(self):
        self.services_module.events.broadcast = self._orig  # type: ignore[attr-defined]

    def post(self, url, body):
        return self.client.post(url, data=json.dumps(body), content_type="application/json")

    def test_register_then_list(self):
        r = self.post("/api/agents/", {"name": "Nightwing", "role": "Scout"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["agent"]["slug"], "nightwing")
        again = self.post("/api/agents/", {"name": "Nightwing"})
        self.assertEqual(again.status_code, 200)
        listing = self.client.get("/api/agents/").json()
        self.assertEqual([a["slug"] for a in listing["agents"]], ["nightwing"])

    def test_register_requires_a_name(self):
        r = self.post("/api/agents/", {"name": "   "})
        self.assertEqual(r.status_code, 400)

    def test_report_flow_and_events_endpoint(self):
        self.post("/api/agents/", {"name": "Oracle"})
        r = self.post("/api/agents/oracle/report/", {"action": "read", "path": "notes/a.md", "message": "scan"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["kind"], "read")
        events_json = self.client.get("/api/agents/oracle/events/?limit=5").json()
        self.assertEqual(events_json["events"][0]["path"], "notes/a.md")

    def test_report_to_missing_file_is_404(self):
        self.post("/api/agents/", {"name": "Oracle"})
        r = self.post("/api/agents/oracle/report/", {"action": "read", "path": "nope.md"})
        self.assertEqual(r.status_code, 404)

    def test_bad_action_is_400_and_bad_json_is_400(self):
        self.post("/api/agents/", {"name": "Oracle"})
        self.assertEqual(self.post("/api/agents/oracle/report/", {"action": "fly"}).status_code, 400)
        bad = self.client.post("/api/agents/oracle/report/", data="{not json", content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    def test_unknown_agent_is_404(self):
        self.assertEqual(self.post("/api/agents/ghost/report/", {"action": "note"}).status_code, 404)

    def test_get_on_report_endpoint_is_405(self):
        self.post("/api/agents/", {"name": "Oracle"})
        self.assertEqual(self.client.get("/api/agents/oracle/report/").status_code, 405)

    def test_graph_snapshot_endpoint(self):
        data = self.client.get("/api/graph/").json()
        self.assertEqual([n["path"] for n in data["nodes"]], ["notes/a.md"])
        self.assertIn("districts", data)

    @override_settings(AGENTOS_API_TOKEN="s3cret")
    def test_token_is_enforced_when_configured(self):
        self.assertEqual(self.client.get("/api/graph/").status_code, 401)
        ok = self.client.get("/api/graph/", HTTP_AUTHORIZATION="Bearer s3cret")
        self.assertEqual(ok.status_code, 200)
        wrong = self.client.get("/api/graph/", HTTP_AUTHORIZATION="Bearer nope")
        self.assertEqual(wrong.status_code, 401)


class PythonClientTests(TestCase):
    def test_client_without_server_raises_agentos_error(self):
        client = AgentOSClient(agent="Ghost", base_url="http://127.0.0.1:9", timeout=0.5)
        with self.assertRaises(AgentOSError) as ctx:
            client.register()
        self.assertEqual(ctx.exception.status, 0)  # 0 = no HTTP response at all


class ActivityApiTests(TestCase):
    def setUp(self):
        import city.services as services_module
        self.services_module = services_module
        self._orig = events.broadcast
        services_module.events.broadcast = lambda *a, **k: None  # type: ignore[attr-defined]
        from city.districts import ensure_districts
        self.districts = ensure_districts()
        self.a = make_node("notes/a.md", district=self.districts["narrows"])
        self.b = make_node("system/b.md", district=self.districts["midtown"])
        agent, _ = register_agent("Oracle")
        report(agent, "read", path="notes/a.md")
        report(agent, "read", path="notes/a.md")
        report(agent, "write", path="system/b.md")
        report(agent, "note", message="no file")

    def tearDown(self):
        self.services_module.events.broadcast = self._orig  # type: ignore[attr-defined]

    def test_counts_by_day_district_and_file(self):
        data = self.client.get("/api/activity/", {"days": 7}).json()
        self.assertEqual(len(data["days"]), 7)
        self.assertEqual(data["totals"][-1], 4)          # today, including the note with no file
        self.assertEqual(data["districts"]["narrows"][-1], 2)
        self.assertEqual(data["districts"]["midtown"][-1], 1)
        self.assertEqual([f["path"] for f in data["files"]], ["notes/a.md", "system/b.md"])
        self.assertEqual(data["files"][0]["counts"][-1], 2)

    def test_limit_and_bad_input(self):
        data = self.client.get("/api/activity/", {"limit": 1}).json()
        self.assertEqual(len(data["files"]), 1)
        self.assertEqual(self.client.get("/api/activity/", {"days": "x"}).status_code, 400)



class ImplicitMoveAndProviderTests(TestCase):
    def setUp(self):
        import city.services as services_module
        self.services_module = services_module
        self._orig = events.broadcast
        self.recorder = BroadcastRecorder()
        services_module.events.broadcast = self.recorder  # type: ignore[attr-defined]
        self.a = make_node("notes/a.md")
        self.b = make_node("notes/b.md")
        MemoryLink.objects.create(source=self.a, target=self.b, target_ref="b")

    def tearDown(self):
        self.services_module.events.broadcast = self._orig  # type: ignore[attr-defined]

    def test_reading_a_file_moves_the_agent_and_pulses_the_link(self):
        agent, _ = register_agent("Scout")
        report(agent, "read", path="notes/a.md")
        report(agent, "write", path="notes/b.md")
        agent.refresh_from_db()
        self.assertEqual(agent.current_node, self.b)
        self.assertEqual(self.recorder.names().count("agent.moved"), 2)
        self.assertIn("link.pulsed", self.recorder.names())
        self.assertEqual(MemoryLink.objects.get().pulse_count, 1)

    def test_rereading_the_same_file_does_not_move_again(self):
        agent, _ = register_agent("Scout")
        report(agent, "read", path="notes/a.md")
        self.recorder.sent.clear()
        report(agent, "read", path="notes/a.md")
        self.assertNotIn("agent.moved", self.recorder.names())

    def test_register_with_provider_matches_vault_naming(self):
        agent, created = register_agent("Nightwing", provider="Copilot")
        self.assertTrue(created)
        self.assertEqual((agent.slug, agent.name, agent.provider), ("copilot-nightwing", "Nightwing · Copilot", "Copilot"))
        again, created = register_agent("Nightwing", provider="Copilot")
        self.assertFalse(created)
        self.assertEqual(again.pk, agent.pk)
        r = self.client.post("/api/agents/", data=json.dumps({"name": "Explore", "provider": "Claude"}), content_type="application/json")
        self.assertEqual(r.json()["agent"]["slug"], "claude-explore")
