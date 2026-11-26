"""Broadcast city events to WebSocket clients through the Channels layer.

Events are sent to the group "city" as {"type": "city.event", "event": <name>,
"payload": {...}}. The Step 3 consumer maps "city.event" to a handler method.
If no channel layer is configured, broadcasting is a silent no-op, so the
watcher keeps working in scripts and tests.
"""
import logging
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)

CITY_GROUP = "city"

FILE_UPDATED = "file.updated"
FILE_DELETED = "file.deleted"
GRAPH_SYNC = "graph.sync"


def broadcast(event: str, payload: dict[str, Any]) -> None:
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(
            CITY_GROUP,
            {"type": "city.event", "event": event, "payload": payload},
        )
    except Exception:  # a broken socket layer must never stop the sync
        logger.exception("Failed to broadcast %s", event)
