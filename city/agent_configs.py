"""Agents defined as files in the vault show up in Gotham's roster.

Layout (any depth below the provider folder):

    Gotham/Agents/<Provider>/<name>/<name>.agent.md     e.g. Gotham/Agents/Copilot/nightwing/nightwing.agent.md

The file is a normal custom-agent definition (Copilot CLI uses this format): YAML frontmatter
with `name`, `description`, `tools` (and optionally `role`, `color`), then the agent's prompt.
Gotham registers one agent per file, named "<name> · <Provider>", idle and standing on its own
definition file until it starts reporting work. Running the agent is separate (Plan B hooks).
"""
from __future__ import annotations

import re

from . import events
from .models import Agent, MemoryNode
from .services import agent_payload, slug_for

AGENT_PATH_RE = re.compile(r"^gotham/agents/(?P<provider>[^/]+)/(?:.+/)?(?P<file>[^/]+)\.agent\.md$", re.IGNORECASE)
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
PROVIDER_COLORS = {"copilot": "#4ea4ff", "claude": "#d97757", "local": "#3dff94", "ollama": "#3dff94"}
DEFAULT_COLOR = "#ffd60a"


def is_agent_file(rel_path: str) -> bool:
    return bool(AGENT_PATH_RE.match(rel_path))


def _tools(frontmatter: dict) -> list[str]:
    value = frontmatter.get("tools")
    if isinstance(value, str):
        return [t.strip() for t in value.split(",") if t.strip()]
    if isinstance(value, list):
        return [str(t).strip() for t in value if str(t).strip()]
    return []


def _role(frontmatter: dict, description: str) -> str:
    role = frontmatter.get("role")
    if isinstance(role, str) and role.strip():
        return role.strip()[:120]
    # A short label for the roster: the first sentence, cut at a word boundary.
    first = re.split(r"(?<=[.!?])\s", description, maxsplit=1)[0] if description else ""
    if len(first) <= 70:
        return first
    return first[:70].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def sync_agent_for_node(node: MemoryNode) -> Agent | None:
    """Create or update the agent defined by this file. Returns None for other files."""
    match = AGENT_PATH_RE.match(node.path)
    if not match:
        return None
    fm = node.frontmatter or {}
    provider = match["provider"].strip()
    base = str(fm.get("name") or match["file"]).strip()[:40] or match["file"]
    slug = slug_for(f"{provider} {base}")
    display = f"{base} · {provider}"[:64]
    if Agent.objects.filter(name=display).exclude(slug=slug).exists():
        display = f"{display[:50]} ({slug[:10]})"
    description = str(fm.get("description") or "").strip()
    color = fm.get("color") if isinstance(fm.get("color"), str) and HEX_RE.match(fm["color"]) else \
        PROVIDER_COLORS.get(provider.lower(), DEFAULT_COLOR)
    fields = {
        "name": display,
        "role": _role(fm, description),
        "color": color,
        "provider": provider,
        "description": description,
        "tools": _tools(fm),
        "config_path": node.path,
    }

    agent = Agent.objects.filter(slug=slug).first()
    if agent is None:
        agent = Agent.objects.create(slug=slug, current_node=node, status=Agent.Status.IDLE, **fields)
        events.broadcast("agent.registered", agent_payload(agent))
        return agent

    changed = [k for k, v in fields.items() if getattr(agent, k) != v]
    for k in changed:
        setattr(agent, k, fields[k])
    if agent.current_node_id is None:
        agent.current_node = node  # back home when it is not working anywhere
        changed.append("current_node")
    if changed:
        agent.save(update_fields=changed)
        events.broadcast("agent.status", agent_payload(agent))
    return agent


def unlink_config(rel_path: str) -> None:
    """The definition file is gone: keep the agent and its history, forget the file."""
    if is_agent_file(rel_path):
        Agent.objects.filter(config_path=rel_path).update(config_path="")


def sync_all() -> int:
    """Register every agent file in the vault; unlink agents whose file disappeared."""
    count = 0
    paths = set()
    for node in MemoryNode.objects.filter(path__iregex=r"^gotham/agents/.+\.agent\.md$"):
        if sync_agent_for_node(node):
            count += 1
            paths.add(node.path)
    Agent.objects.exclude(config_path="").exclude(config_path__in=paths).update(config_path="")
    return count
