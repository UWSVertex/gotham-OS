"""Agent telemetry logic. Shared by the REST API, the Python client and tests.

Every report is saved as an AgentEvent and then broadcast to WebSocket clients:
- agent.moved    when the agent stands on a new file (with x, z for the beacon)
- agent.status   when the agent's status changes
- agent.event    for every report (activity log in the HUD)
- link.pulsed   when a move follows an existing link between two files
- agent.registered when a new agent is created
"""
from __future__ import annotations

import re
from typing import Any

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from . import events
from .models import Agent, AgentEvent, District, MemoryLink, MemoryNode

ACTIONS = {"move", "read", "write", "execute", "error", "status", "note"}
ACTION_TO_KIND = {
    "move": AgentEvent.Kind.MOVED,
    "read": AgentEvent.Kind.READ,
    "write": AgentEvent.Kind.WRITE,
    "execute": AgentEvent.Kind.EXECUTE,
    "error": AgentEvent.Kind.ERROR,
    "status": AgentEvent.Kind.STATUS,
    "note": AgentEvent.Kind.NOTE,
}
ACTION_TO_STATUS = {
    "read": Agent.Status.READING,
    "write": Agent.Status.WRITING,
    "execute": Agent.Status.EXECUTING,
    "error": Agent.Status.ERROR,
}
ACCESS_ACTIONS = {"read", "write", "execute"}


class TelemetryError(ValueError):
    """Bad input from a client. The API turns this into HTTP 400."""


class NodeNotFound(LookupError):
    """The path does not match a tracked file. The API turns this into HTTP 404."""


def slug_for(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")[:64]
    if not slug:
        raise TelemetryError("Agent name must contain letters or digits.")
    return slug


def normalise_path(path: str) -> str:
    return path.strip().lstrip("/").replace("\\", "/")


# ----- agents ----------------------------------------------------------

def register_agent(
    name: str, role: str = "", color: str | None = None, provider: str = ""
) -> tuple[Agent, bool]:
    """Find or create an agent. With a provider, the agent is "<name> · <Provider>" with slug
    "<provider>-<name>", the same as agents defined in the vault (see agent_configs)."""
    name = name.strip()
    provider = provider.strip()
    if not name:
        raise TelemetryError("Agent name is required.")
    slug = slug_for(f"{provider} {name}" if provider else name)
    display = f"{name} · {provider}"[:64] if provider else name
    agent, created = Agent.objects.get_or_create(
        slug=slug,
        defaults={"name": display, "role": role, "provider": provider, **({"color": color} if color else {})},
    )
    if not created:
        changed = False
        if role and role != agent.role:
            agent.role, changed = role, True
        if color and color != agent.color:
            agent.color, changed = color, True
        if changed:
            agent.save(update_fields=["role", "color"])
    if created:
        events.broadcast("agent.registered", agent_payload(agent))
    return agent, created


def report(
    agent: Agent,
    action: str,
    path: str | None = None,
    status: str | None = None,
    message: str = "",
    payload: dict[str, Any] | None = None,
) -> AgentEvent:
    """Record one action by an agent and broadcast what changed."""
    if action not in ACTIONS:
        raise TelemetryError(f"Unknown action '{action}'. Use one of: {', '.join(sorted(ACTIONS))}.")
    if status is not None and status not in Agent.Status.values:
        raise TelemetryError(f"Unknown status '{status}'.")

    node: MemoryNode | None = None
    if path:
        node = MemoryNode.objects.filter(path=normalise_path(path)).select_related("district").first()
        if node is None:
            raise NodeNotFound(f"No tracked file at '{normalise_path(path)}'.")
    if action == "move" and node is None:
        raise TelemetryError("A move needs a 'path' to move onto.")

    previous_node = agent.current_node
    previous_status = agent.status
    now = timezone.now()

    # Reading, writing or running on a file also takes the agent there, so the beacon
    # follows the work without the client sending separate moves.
    moving = node is not None and (action == "move" or (action in ACCESS_ACTIONS and previous_node != node))

    with transaction.atomic():
        if moving:
            agent.current_node = node
        new_status = status or ACTION_TO_STATUS.get(action) or agent.status
        agent.status = new_status
        agent.last_seen_at = now
        agent.save(update_fields=["current_node", "status", "last_seen_at"])

        if node is not None and action in ACCESS_ACTIONS:
            MemoryNode.objects.filter(pk=node.pk).update(
                access_count=F("access_count") + 1, last_accessed_at=now
            )

        event = AgentEvent.objects.create(
            agent=agent,
            node=node,
            kind=ACTION_TO_KIND[action],
            message=message,
            payload={**(payload or {}), **({"from": previous_node.path} if previous_node and moving else {})},
        )

        pulsed_link = None
        if moving and previous_node is not None and previous_node != node:
            pulsed_link = _pulse_link(previous_node, node, now)

    # Broadcast after the database write has been committed.
    if moving:
        events.broadcast("agent.moved", {
            **agent_payload(agent),
            "from": previous_node.path if previous_node else None,
            "to": node.path,
            "x": node.x,
            "z": node.z,
            "height": node.height,
            "district": node.district.slug if node.district_id else None,
        })
    if new_status != previous_status:
        events.broadcast("agent.status", agent_payload(agent))
    events.broadcast("agent.event", {
        "agent": agent.slug,
        "kind": event.kind,
        "path": node.path if node else None,
        "message": message,
        "status": new_status,
        "created_at": event.created_at.isoformat(),
    })
    if pulsed_link is not None:
        events.broadcast("link.pulsed", {
            "source": pulsed_link.source.path,
            "target": pulsed_link.target.path,
            "kind": pulsed_link.kind,
            "pulse_count": pulsed_link.pulse_count,
            "agent": agent.slug,
        })
    return event


def _pulse_link(a: MemoryNode, b: MemoryNode, now) -> MemoryLink | None:
    """Pulse the link between two files, in either direction, if one exists."""
    link = (
        MemoryLink.objects.select_related("source", "target")
        .filter(Q(source=a, target=b) | Q(source=b, target=a))
        .order_by("id")
        .first()
    )
    if link is None:
        return None
    MemoryLink.objects.filter(pk=link.pk).update(
        pulse_count=F("pulse_count") + 1, last_pulsed_at=now
    )
    link.refresh_from_db()
    return link


# ----- payloads --------------------------------------------------------

def agent_payload(agent: Agent) -> dict[str, Any]:
    node = agent.current_node if agent.current_node_id else None
    return {
        "agent": agent.slug,
        "slug": agent.slug,
        "name": agent.name,
        "role": agent.role,
        "color": agent.color,
        "provider": agent.provider,
        "description": agent.description,
        "tools": agent.tools,
        "config_path": agent.config_path,
        "status": agent.status,
        "node": node.path if node else None,
        "x": node.x if node else None,
        "z": node.z if node else None,
        "last_seen_at": agent.last_seen_at.isoformat() if agent.last_seen_at else None,
    }


def graph_snapshot() -> dict[str, Any]:
    """Full city state, sent to a client when it connects."""
    districts = [
        {
            "slug": d.slug,
            "name": d.name,
            "color": d.color,
            "anchor_x": d.anchor_x,
            "anchor_z": d.anchor_z,
            "radius": d.radius,
        }
        for d in District.objects.all()
    ]
    nodes = [
        {
            **row,
            "last_accessed_at": row["last_accessed_at"].isoformat() if row["last_accessed_at"] else None,
            "last_modified_at": row["last_modified_at"].isoformat() if row["last_modified_at"] else None,
        }
        for row in MemoryNode.objects.values(
            "path", "title", "kind", "x", "z", "height", "tags", "access_count", "size_bytes",
            "last_accessed_at", "last_modified_at",
            district_slug=F("district__slug"),
        )
    ]
    links = list(
        MemoryLink.objects.values(
            "kind", "target_ref", "pulse_count",
            source_path=F("source__path"), target_path=F("target__path"),
        )
    )
    agents = [
        {**agent_payload(a)} for a in Agent.objects.select_related("current_node")
    ]
    return {"districts": districts, "nodes": nodes, "links": links, "agents": agents}
