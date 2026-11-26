from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.test import TransactionTestCase

from agentos.asgi import application
from city.models import Agent, MemoryNode
from city.services import register_agent, report


ORIGIN = [(b"origin", b"http://127.0.0.1:8000")]


class CityConsumerTests(TransactionTestCase):
    async def test_connect_sends_snapshot_then_live_move(self):
        await database_sync_to_async(MemoryNode.objects.create)(path="a.md", title="a")
        await database_sync_to_async(register_agent)("Alfred")

        comm = WebsocketCommunicator(application, "/ws/city/", headers=ORIGIN)
        connected, _ = await comm.connect()
        self.assertTrue(connected)

        snapshot = await comm.receive_json_from(timeout=2)
        self.assertEqual(snapshot["event"], "graph.sync")
        self.assertEqual([n["path"] for n in snapshot["payload"]["nodes"]], ["a.md"])
        self.assertEqual(snapshot["payload"]["agents"][0]["agent"], "alfred")

        # A report made elsewhere should reach the open socket as a live event.
        agent = await database_sync_to_async(Agent.objects.get)(slug="alfred")
        await database_sync_to_async(report)(agent, "move", path="a.md")

        received = []
        for _ in range(4):
            msg = await comm.receive_json_from(timeout=2)
            received.append(msg["event"])
            if msg["event"] == "agent.moved":
                self.assertEqual(msg["payload"]["to"], "a.md")
                break
        self.assertIn("agent.moved", received)

        await comm.disconnect()

    async def test_ping_pong(self):
        comm = WebsocketCommunicator(application, "/ws/city/", headers=ORIGIN)
        await comm.connect()
        await comm.receive_json_from(timeout=2)  # snapshot
        await comm.send_json_to({"type": "ping"})
        self.assertEqual(await comm.receive_json_from(timeout=2), {"event": "pong"})
        await comm.disconnect()

    async def test_wrong_origin_is_rejected(self):
        comm = WebsocketCommunicator(application, "/ws/city/", headers=[(b"origin", b"http://evil.example")])
        connected, _ = await comm.connect()
        self.assertFalse(connected)

    async def test_token_required_when_configured(self):
        with self.settings(AGENTOS_API_TOKEN="s3cret"):
            denied = WebsocketCommunicator(application, "/ws/city/", headers=ORIGIN)
            connected, _ = await denied.connect()
            self.assertFalse(connected)

            wrong = WebsocketCommunicator(application, "/ws/city/?token=nope", headers=ORIGIN)
            connected, _ = await wrong.connect()
            self.assertFalse(connected)

            allowed = WebsocketCommunicator(application, "/ws/city/?token=s3cret", headers=ORIGIN)
            connected, _ = await allowed.connect()
            self.assertTrue(connected)
            self.assertEqual((await allowed.receive_json_from(timeout=2))["event"], "graph.sync")
            await allowed.disconnect()
