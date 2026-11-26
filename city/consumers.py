"""WebSocket consumer that streams city events to the 3D client.

On connect the client gets one "graph.sync" snapshot, then every event
broadcast to the "city" group. Client messages are not needed for the city
view; {"type": "ping"} is answered with {"event": "pong"} to check liveness.
"""
import hmac
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.conf import settings

from . import events, services


class CityConsumer(AsyncJsonWebsocketConsumer):
    group_name = events.CITY_GROUP

    def _token_ok(self) -> bool:
        """When AGENTOS_API_TOKEN is set, the client must pass it as ?token=..."""
        expected = getattr(settings, "AGENTOS_API_TOKEN", "")
        if not expected:
            return True
        query = parse_qs(self.scope.get("query_string", b"").decode("latin-1"))
        given = (query.get("token") or [""])[0]
        return hmac.compare_digest(given, expected)

    async def connect(self):
        if not self._token_ok():
            await self.close(code=4401)  # rejected before the socket is accepted
            return
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        snapshot = await database_sync_to_async(services.graph_snapshot)()
        await self.send_json({"event": events.GRAPH_SYNC, "payload": snapshot})

    async def disconnect(self, code):
        if self.channel_layer is not None:
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if isinstance(content, dict) and content.get("type") == "ping":
            await self.send_json({"event": "pong"})

    async def city_event(self, message):
        """Handler for group messages sent by events.broadcast()."""
        await self.send_json({"event": message["event"], "payload": message["payload"]})
