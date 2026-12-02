"""Missions: Alfred (the local model) plans work for the crew and reports back.

Flow
  1. plan_mission()   You ask Alfred. He answers directly, or proposes steps for crew agents.
  2. approve()        You approve; steps are queued.
  3. claim_step()     A runner on a machine with the agent's CLI takes the next step.
  4. record_result()  The runner sends the agent's report back.
  5. summarise()      When every step has finished, Alfred writes one report for you.

The crew is every agent defined in the vault (Gotham/Agents/<Provider>/…) whose provider a
runner can execute. Today that is Copilot.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import httpx
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import events
from .llm import ALFRED_PROMPT, city_summary
from .models import Agent, Mission, MissionStep
from .services import agent_payload, register_agent, report

logger = logging.getLogger(__name__)

RUNNABLE_PROVIDERS = {"copilot"}
MAX_STEPS = 4
HTTP_TIMEOUT = httpx.Timeout(10.0, read=180.0)

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"agent": {"type": "string"}, "instruction": {"type": "string"}},
                "required": ["agent", "instruction"],
            },
        },
    },
    "required": ["reply", "steps"],
}

PLANNER_RULES = """You are now planning a mission. Decide whether to delegate.

Your crew (agent id: description, tools):
{crew}

Rules:
- Delegate only when the request needs someone to read, search or work on files. Otherwise answer it yourself with no steps.
- Use only agent ids from the crew list. Use at most {max_steps} steps; one step is often enough.
- Each instruction must stand on its own: say exactly what to look at (folder or file paths in the vault) and what to report back. Agents cannot see this conversation.
- Respect each agent's tools: a read-only agent cannot change files.
- "reply" is what you say to the user now, in your own voice: a one or two sentence summary of the plan, or the full answer when there are no steps.

Answer only with JSON: {{"reply": "...", "steps": [{{"agent": "<agent id>", "instruction": "..."}}]}}"""

SUMMARY_RULES = """Your crew has finished the mission. Write the report for the user in your own voice.
Lead with the answer. Combine the agents' findings, say who found what, and keep it short and concrete.
Pass on each agent's recommendations faithfully: do not replace them with your own. If you add a suggestion, label it as yours.
What an agent says it did not check is a limit of the survey, not a failure. Only call a step failed if it is marked FAILED.
Do not invent findings that are not in the reports."""


def _http() -> httpx.Client:
    """HTTP client for Ollama. Tests replace this."""
    return httpx.Client(timeout=HTTP_TIMEOUT)


# ---------- crew ----------------------------------------------------------------

def cli_id(agent: Agent) -> str:
    """The id the agent's CLI knows it by: its definition file name without `.agent.md`."""
    name = Path(agent.config_path).name
    return name[: -len(".agent.md")] if name.endswith(".agent.md") else agent.slug


def crew() -> list[Agent]:
    return [
        a for a in Agent.objects.exclude(config_path="").order_by("name")
        if a.provider.lower() in RUNNABLE_PROVIDERS
    ]


def _crew_text(agents: list[Agent]) -> str:
    if not agents:
        return "- (no crew agents are available)"
    return "\n".join(
        f"- {a.slug}: {a.description or a.role or 'no description'} (tools: {', '.join(a.tools) or 'all'})"
        for a in agents
    )


# ---------- Alfred himself --------------------------------------------------------

def _alfred() -> Agent:
    agent, _ = register_agent("Alfred", role="Butler · orchestrator", color="#ffd60a", provider="Local")
    return agent


def _alfred_status(status: str, message: str) -> None:
    try:
        report(_alfred(), "status", status=status, message=message)
    except Exception:  # Alfred's beacon is decoration; never fail a mission over it
        logger.exception("Could not update Alfred's status")


# ---------- payloads and broadcasting -------------------------------------------------

def step_payload(step: MissionStep) -> dict:
    return {
        "id": step.id,
        "order": step.order,
        "agent": step.agent.slug if step.agent_id else None,
        "agent_name": step.agent.name if step.agent_id else "unknown agent",
        "cli_id": cli_id(step.agent) if step.agent_id else None,
        "mode": step.mission.kind,
        "provider": step.agent.provider if step.agent_id else "",
        "instruction": step.instruction,
        "status": step.status,
        "output": step.output,
        "error": step.error,
        "runner": step.runner,
        "requested_folders": step.requested_folders,
        "granted_folders": step.granted_folders,
        "started_at": step.started_at.isoformat() if step.started_at else None,
        "finished_at": step.finished_at.isoformat() if step.finished_at else None,
    }


def mission_payload(mission: Mission) -> dict:
    return {
        "id": mission.id,
        "request": mission.request,
        "kind": mission.kind,
        "model": mission.model,
        "status": mission.status,
        "reply": mission.reply,
        "summary": mission.summary,
        "error": mission.error,
        "created_at": mission.created_at.isoformat(),
        "steps": [step_payload(s) for s in mission.steps.select_related("agent")],
    }


def _broadcast(mission: Mission) -> None:
    events.broadcast("mission.updated", mission_payload(mission))


# ---------- Ollama ------------------------------------------------------------------

def _chat(model: str, messages: list[dict], fmt: dict | None = None) -> str:
    payload = {"model": model, "messages": messages, "stream": False, "think": False}
    if fmt:
        payload["format"] = fmt
    url = f"{settings.OLLAMA_URL.rstrip('/')}/api/chat"
    with _http() as client:
        response = client.post(url, json=payload)
        if response.status_code == 400 and "think" in response.text.lower():
            payload.pop("think")
            response = client.post(url, json=payload)
        response.raise_for_status()
        return (response.json().get("message") or {}).get("content", "")


# ---------- 1. plan -----------------------------------------------------------------

def plan_mission(request_text: str, model: str) -> Mission:
    mission = Mission.objects.create(request=request_text.strip(), model=model)
    _broadcast(mission)
    _alfred_status("executing", "planning a mission")
    agents = crew()
    by_slug = {a.slug: a for a in agents}
    system = f"{ALFRED_PROMPT}\n\n{city_summary()}\n\n" + PLANNER_RULES.format(crew=_crew_text(agents), max_steps=MAX_STEPS)
    try:
        raw = _chat(model, [{"role": "system", "content": system}, {"role": "user", "content": mission.request}], PLAN_SCHEMA)
        plan = json.loads(raw)
        if not isinstance(plan, dict):
            raise ValueError("plan is not an object")
    except (httpx.HTTPError, ValueError) as exc:
        mission.status = Mission.Status.FAILED
        mission.error = f"Alfred could not plan this mission: {exc}"
        mission.save()
        _alfred_status("error", "planning failed")
        _broadcast(mission)
        return mission

    steps = []
    for raw_step in (plan.get("steps") or [])[:MAX_STEPS]:
        if not isinstance(raw_step, dict):
            continue
        agent = by_slug.get(str(raw_step.get("agent", "")).strip())
        instruction = str(raw_step.get("instruction", "")).strip()
        if agent and instruction:
            steps.append((agent, instruction))

    with transaction.atomic():
        mission.reply = str(plan.get("reply") or "").strip()
        for order, (agent, instruction) in enumerate(steps, start=1):
            MissionStep.objects.create(mission=mission, order=order, agent=agent, instruction=instruction)
        mission.status = Mission.Status.AWAITING if steps else Mission.Status.DONE
        if not steps:
            mission.summary = mission.reply  # Alfred answered himself
        mission.save()
    _alfred_status("idle", "plan ready" if steps else "answered")
    _broadcast(mission)
    return mission


# ---------- direct messages: talk to one crew agent ------------------------------------------

MAX_HISTORY_CHARS = 6000


def direct_message(agent: Agent, text: str, history: list[dict] | None = None) -> Mission:
    """A message from you to one crew agent. Sending it is the approval: the step is queued
    at once and the agent's answer becomes the mission's summary (Alfred is not involved)."""
    if agent.provider.lower() not in RUNNABLE_PROVIDERS or not agent.config_path:
        raise ValueError(f"{agent.name} cannot be messaged yet: only crew agents defined in the vault can.")
    turns = []
    for turn in (history or [])[-8:]:
        if isinstance(turn, dict) and turn.get("role") in ("user", "assistant") and isinstance(turn.get("content"), str):
            who = "User" if turn["role"] == "user" else agent.name.split(" · ")[0]
            turns.append(f"{who}: {turn['content'].strip()}")
    transcript = "\n\n".join(turns)[-MAX_HISTORY_CHARS:]
    # Say who is speaking inside the message itself, so the agent never mistakes the user for Alfred.
    header = ("You are talking directly with the user (the person who owns this vault), not with Alfred and not "
              "as part of a mission. Reply to the user conversationally, in your own voice.")
    body = f"Conversation so far:\n{transcript}\n\nNew message from the user:\n{text}" if transcript else f"Message from the user:\n{text}"
    instruction = f"{header}\n\n{body}"
    with transaction.atomic():
        mission = Mission.objects.create(request=text, kind=Mission.Kind.DIRECT, status=Mission.Status.RUNNING)
        MissionStep.objects.create(mission=mission, order=1, agent=agent, instruction=instruction,
                                   status=MissionStep.Status.QUEUED)
    _broadcast(mission)
    return mission


# ---------- 2. approve / cancel ---------------------------------------------------------

def approve(mission: Mission) -> Mission:
    if mission.status != Mission.Status.AWAITING:
        raise ValueError(f"This mission is {mission.get_status_display().lower()}, not waiting for approval.")
    with transaction.atomic():
        mission.steps.filter(status=MissionStep.Status.PENDING).update(status=MissionStep.Status.QUEUED)
        mission.status = Mission.Status.RUNNING
        mission.save(update_fields=["status", "updated_at"])
    _broadcast(mission)
    return mission


def cancel(mission: Mission) -> Mission:
    if mission.status in (Mission.Status.DONE, Mission.Status.FAILED, Mission.Status.CANCELLED):
        return mission
    with transaction.atomic():
        mission.steps.filter(
            status__in=[MissionStep.Status.PENDING, MissionStep.Status.QUEUED, MissionStep.Status.BLOCKED]
        ).update(status=MissionStep.Status.CANCELLED)
        mission.status = Mission.Status.CANCELLED
        mission.save(update_fields=["status", "updated_at"])
    _broadcast(mission)
    return mission


# ---------- 3. runners claim steps ---------------------------------------------------------

def claim_step(providers: list[str], runner: str) -> MissionStep | None:
    """Give the runner the next queued step it can run. Steps of one mission run one at a time."""
    wanted = {p.lower() for p in providers}
    queued = (
        MissionStep.objects.select_related("agent", "mission")
        .filter(status=MissionStep.Status.QUEUED, mission__status=Mission.Status.RUNNING)
        .order_by("mission__created_at", "order")
    )
    for step in queued:
        if not step.agent_id or step.agent.provider.lower() not in wanted:
            continue
        if step.mission.steps.filter(status=MissionStep.Status.RUNNING).exists():
            continue
        # Claim atomically: only one runner wins this update.
        won = MissionStep.objects.filter(pk=step.pk, status=MissionStep.Status.QUEUED).update(
            status=MissionStep.Status.RUNNING, runner=runner[:120], started_at=timezone.now()
        )
        if won:
            step.refresh_from_db()
            _broadcast(step.mission)
            return step
    return None


# ---------- 4. results, 5. summary ---------------------------------------------------------

def record_result(step: MissionStep, ok: bool, output: str, error: str = "") -> Mission:
    step.status = MissionStep.Status.DONE if ok else MissionStep.Status.FAILED
    step.output = output[:20000]
    step.error = error[:4000]
    step.finished_at = timezone.now()
    step.save(update_fields=["status", "output", "error", "finished_at"])
    mission = step.mission
    _broadcast(mission)
    open_steps = mission.steps.filter(
        status__in=[MissionStep.Status.QUEUED, MissionStep.Status.RUNNING, MissionStep.Status.BLOCKED]
    ).exists()
    if not open_steps and mission.status == Mission.Status.RUNNING:
        if mission.kind == Mission.Kind.DIRECT:
            # A direct message: the agent's answer goes straight back to you.
            mission.summary = step.output if ok else ""
            mission.error = "" if ok else f"{step.agent.name if step.agent_id else 'The agent'} could not answer: {step.error}"
            mission.status = Mission.Status.DONE if ok else Mission.Status.FAILED
            mission.save()
            _broadcast(mission)
        else:
            summarise(mission)
    return mission


# ---------- folder access: an agent asks for a folder outside the vault -------------------

ACCESS_RE = re.compile(
    r"needs? (?:interactive )?approval|needed (?:interactive )?approval|interactive approval"
    r"|outside (?:the|this|your) (?:working directory|vault|Gotham vault|folder)"
    r"|permission denied|access denied|not allowed to (?:read|access|open)|was refused|were refused|refused",
    re.IGNORECASE,
)
PATH_RE = re.compile(r"(?<![\w.~-])(/[^\s`'\"<>()\[\]{},;]+)")
MAX_REQUESTS = 3


def access_requests(text: str, vault: str | Path) -> list[str]:
    """Folders outside the vault that an agent says it was refused, found in its output.

    Only when the output reads like a refusal. A folder is offered only if it exists, lies
    outside the vault, and is neither the home folder nor the root of the disk.
    """
    if not text or not ACCESS_RE.search(text):
        return []
    vault_root = Path(vault).resolve()
    home = Path.home().resolve()
    found: list[str] = []
    for match in PATH_RE.finditer(text):
        try:
            path = Path(match.group(1).rstrip(".:")).resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if not path.exists():
            continue
        folder = path if path.is_dir() else path.parent
        if folder in (Path("/"), home) or folder.is_relative_to(vault_root):
            continue
        if str(folder) not in found:
            found.append(str(folder))
        if len(found) >= MAX_REQUESTS:
            break
    return found


def finish_step(step: MissionStep, ok: bool, output: str, error: str, vault: str | Path) -> MissionStep | Mission:
    """Record a runner's result. If the agent was refused a folder, the step waits for your OK."""
    requested = access_requests(f"{output}\n{error}", vault)
    if not requested:
        return record_result(step, ok, output, error)
    new = [f for f in requested if f not in step.granted_folders]
    if not new:
        # Already approved, and still refused: do not ask again.
        return record_result(step, False, output, f"Access to {', '.join(requested)} was approved, but the agent was still refused.")
    step.status = MissionStep.Status.BLOCKED
    step.output = output[:20000]
    step.error = ""
    step.requested_folders = requested
    step.save(update_fields=["status", "output", "error", "requested_folders"])
    _broadcast(step.mission)
    return step


def grant_access(step: MissionStep, folders: list[str]) -> MissionStep:
    """Approve folders the agent asked for. The step runs again, with those folders added."""
    if step.status != MissionStep.Status.BLOCKED:
        raise ValueError("This step is not waiting for folder access.")
    wanted = [f for f in folders if f in step.requested_folders]
    if not wanted:
        raise ValueError("Choose a folder the agent asked for.")
    with transaction.atomic():
        step.granted_folders = sorted(set(step.granted_folders) | set(wanted))
        step.status = MissionStep.Status.QUEUED
        step.error = ""
        step.save(update_fields=["status", "granted_folders", "error"])
    _broadcast(step.mission)
    return step


def deny_access(step: MissionStep) -> Mission:
    """Refuse the folder access: the step fails and the mission carries on without it."""
    if step.status != MissionStep.Status.BLOCKED:
        raise ValueError("This step is not waiting for folder access.")
    return record_result(step, False, step.output, f"Access to {', '.join(step.requested_folders)} was not allowed.")


def summarise(mission: Mission) -> Mission:
    mission.status = Mission.Status.REPORTING
    mission.save(update_fields=["status", "updated_at"])
    _broadcast(mission)
    _alfred_status("executing", "writing the mission report")
    reports = []
    for step in mission.steps.select_related("agent"):
        who = step.agent.name if step.agent_id else "unknown agent"
        if step.status == MissionStep.Status.DONE:
            reports.append(f"### {who} — task: {step.instruction}\n{step.output or '(no output)'}")
        elif step.status == MissionStep.Status.FAILED:
            reports.append(f"### {who} — task: {step.instruction}\nFAILED: {step.error or 'no details'}")
    messages = [
        {"role": "system", "content": f"{ALFRED_PROMPT}\n\n{SUMMARY_RULES}"},
        {"role": "user", "content": f"Original request: {mission.request}\n\nAgent reports:\n\n" + "\n\n".join(reports)},
    ]
    try:
        mission.summary = _chat(mission.model, messages).strip() or "The crew returned no findings."
        any_ok = mission.steps.filter(status=MissionStep.Status.DONE).exists()
        mission.status = Mission.Status.DONE if any_ok else Mission.Status.FAILED
        _alfred_status("idle", "mission report delivered")
    except httpx.HTTPError as exc:
        mission.status = Mission.Status.FAILED
        mission.error = f"Alfred could not write the report: {exc}. The agents' raw reports are in the steps."
        _alfred_status("error", "report failed")
    mission.save()
    _broadcast(mission)
    return mission


def alfred_payload() -> dict:
    return agent_payload(_alfred())
