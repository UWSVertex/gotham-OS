"""Local model chat (Ollama) and VoiceStudio status for the HUD.

  GET  /api/llm/models/   installed Ollama models
  POST /api/llm/chat/     {model, messages: [{role, content}], persona?: bool}
                          streams NDJSON lines: {"delta": "..."} … {"done": true, …stats}
                          or {"error": "..."}
  GET  /api/voice/status/ whether VoiceStudio answers, and its voices

The views are async so a long reply streams without holding a worker thread.
"""
from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator

import httpx
from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

from .api import _error, _unauthorised
from .models import Agent, District, MemoryNode

logger = logging.getLogger(__name__)

TIMEOUT = httpx.Timeout(10.0, read=300.0)  # a cold model can take a while to load
MAX_MESSAGES = 40
MAX_CHARS = 8000

ALFRED_PROMPT = (
    "You are Alfred, the calm, loyal and dryly witty butler who runs the Batcomputer in Gotham OS. "
    "Gotham OS shows the user's memory files as buildings in a 3D map of Gotham City, and AI agents as "
    "beacons that move between them. Keep answers short (a few sentences) unless asked for more, and "
    "address the user as 'sir' only now and then. Use the city summary below when it is relevant. Never "
    "invent files, agents or events that are not in it."
)

CHAT_CREW_PROMPT = (
    "You lead a crew of agents who can read and search the user's vault. When the user asks you to have "
    "an agent do something, or asks for anything that needs files to be read, searched or checked, call the "
    "assign_to_crew tool with a clear description of the work; you then plan it and the user approves it "
    "before anyone starts. If you decide the crew should do it, you MUST call the tool in this reply; never only "
    "say that you will arrange it. Do not claim you cannot act. Answer ordinary questions yourself.\n\nYour crew:\n{crew}"
)

ASSIGN_TOOL = {
    "type": "function",
    "function": {
        "name": "assign_to_crew",
        "description": "Give the crew a mission: work that needs files in the vault to be read, searched or checked by an agent. "
                       "The user approves the plan before the crew starts.",
        "parameters": {
            "type": "object",
            "properties": {
                "request": {"type": "string", "description": "What the crew should do and report back, in plain words, including folders or files to look at."},
            },
            "required": ["request"],
        },
    },
}


def crew_text() -> str:
    """Crew agents Alfred can assign (defined in the vault and runnable)."""
    agents = Agent.objects.exclude(config_path="").filter(provider__iexact="copilot").order_by("name")
    return "\n".join(f"- {a.name}: {a.description or a.role}" for a in agents)


def _client(**kwargs) -> httpx.AsyncClient:
    """The HTTP client for Ollama and VoiceStudio. Tests replace this to avoid the network."""
    return httpx.AsyncClient(timeout=TIMEOUT, **kwargs)


def _ollama_url() -> str:
    return settings.OLLAMA_URL.rstrip("/")


def _line(obj: dict) -> bytes:
    return (json.dumps(obj) + "\n").encode("utf-8")


def city_summary() -> str:
    """A compact, factual summary of the city for the model's context."""
    lines = []
    for d in District.objects.all():
        count = MemoryNode.objects.filter(district=d).count()
        lines.append(f"- District {d.name}: {count} file(s)")
    agents = Agent.objects.select_related("current_node").order_by("name")
    for a in agents:
        where = a.current_node.path if a.current_node_id else "not on a file"
        lines.append(f"- Agent {a.name} ({a.role or 'agent'}): {a.status}, at {where}")
    recent = list(MemoryNode.objects.order_by("-updated_at")[:8])
    if recent:
        lines.append("- Most recently updated files: " + ", ".join(f"{n.path} ({n.title})" for n in recent))
    return "City summary:\n" + ("\n".join(lines) if lines else "- The city is empty.")


# ---------- models ----------------------------------------------------------

async def llm_models(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return _error("Method not allowed.", 405)
    denied = _unauthorised(request)
    if denied:
        return denied
    base = _ollama_url()
    try:
        async with _client() as client:
            response = await client.get(f"{base}/api/tags", timeout=5.0)
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return JsonResponse({
            "provider": "ollama", "url": base, "available": False, "models": [],
            "error": f"Cannot reach Ollama at {base} ({exc.__class__.__name__}).",
        })
    models = []
    for m in data.get("models", []):
        details = m.get("details") or {}
        models.append({
            "name": m.get("name"),
            "size": m.get("size"),
            "parameters": details.get("parameter_size"),
            "quantization": details.get("quantization_level"),
            "family": details.get("family"),
            "capabilities": m.get("capabilities") or [],
        })
    models.sort(key=lambda m: m["name"] or "")
    return JsonResponse({"provider": "ollama", "url": base, "available": True, "models": models})


# ---------- chat --------------------------------------------------------------

def _validate(body: dict) -> tuple[str, list[dict], bool]:
    model = body.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("Choose a model.")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("Send at least one message.")
    clean = []
    for m in messages[-MAX_MESSAGES:]:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("Each message needs a role (user or assistant) and text content.")
        clean.append({"role": m["role"], "content": m["content"][:MAX_CHARS]})
    if clean[-1]["role"] != "user":
        raise ValueError("The last message must be from the user.")
    return model.strip(), clean, body.get("persona", True) is not False


@csrf_exempt
async def llm_chat(request: HttpRequest):
    if request.method != "POST":
        return _error("Method not allowed.", 405)
    denied = _unauthorised(request)
    if denied:
        return denied
    try:
        body = json.loads(request.body or b"{}")
        if not isinstance(body, dict):
            raise ValueError("Body must be a JSON object.")
        model, messages, persona = _validate(body)
    except ValueError as exc:
        return _error(str(exc) if str(exc) else "Body must be valid JSON.", 400)

    crew = ""
    if persona:
        summary = await sync_to_async(city_summary)()
        crew = await sync_to_async(crew_text)()
        system = f"{ALFRED_PROMPT}\n\n{summary}"
        if crew:
            system += "\n\n" + CHAT_CREW_PROMPT.format(crew=crew)
        messages = [{"role": "system", "content": system}] + messages

    base = _ollama_url()
    # Ask thinking-capable models to answer directly, for a snappier chat.
    payload = {"model": model, "messages": messages, "stream": True, "think": False}
    if crew:
        payload["tools"] = [ASSIGN_TOOL]  # Alfred can hand work to the crew
        payload["options"] = {"temperature": 0.3}  # steadier choices about when to delegate

    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")

    async def stream() -> AsyncIterator[bytes]:
        try:
            async with _client() as client:
                for attempt in (1, 2):
                    async with client.stream("POST", f"{base}/api/chat", json=payload) as response:
                        if response.status_code >= 400:
                            text = (await response.aread()).decode("utf-8", errors="replace")
                            # Models without a thinking mode reject the "think" field: retry without it.
                            if attempt == 1 and "think" in payload and "think" in text.lower():
                                payload.pop("think")
                                continue
                            yield _line({"error": f"Ollama returned {response.status_code}: {_ollama_error(text)}"})
                            return
                        async for raw in response.aiter_lines():
                            if not raw.strip():
                                continue
                            try:
                                data = json.loads(raw)
                            except ValueError:
                                continue
                            if data.get("error"):
                                yield _line({"error": str(data["error"])})
                                return
                            message = data.get("message") or {}
                            for call in message.get("tool_calls") or []:
                                fn = (call or {}).get("function") or {}
                                if fn.get("name") == "assign_to_crew":
                                    args = fn.get("arguments") or {}
                                    if isinstance(args, str):
                                        try:
                                            args = json.loads(args)
                                        except ValueError:
                                            args = {}
                                    request_text = str(args.get("request") or "").strip() or last_user
                                    yield _line({"assign": request_text})
                            delta = message.get("content") or ""
                            if delta:
                                yield _line({"delta": delta})
                            if data.get("done"):
                                yield _line({
                                    "done": True,
                                    "model": data.get("model", model),
                                    "eval_count": data.get("eval_count"),
                                    "eval_duration": data.get("eval_duration"),
                                    "total_duration": data.get("total_duration"),
                                    "load_duration": data.get("load_duration"),
                                })
                                return
                        yield _line({"done": True, "model": model})
                        return
        except httpx.HTTPError as exc:
            yield _line({"error": f"Cannot reach Ollama at {base} ({exc.__class__.__name__})."})

    response = StreamingHttpResponse(stream(), content_type="application/x-ndjson")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"  # stop proxies from buffering the stream
    return response


def _ollama_error(text: str) -> str:
    try:
        return str(json.loads(text).get("error", text))[:300]
    except (ValueError, AttributeError):
        return text[:300]


# ---------- VoiceStudio -------------------------------------------------------

async def voice_status(request: HttpRequest) -> JsonResponse:
    if request.method != "GET":
        return _error("Method not allowed.", 405)
    denied = _unauthorised(request)
    if denied:
        return denied
    base = settings.VOICESTUDIO_URL.rstrip("/")
    headers = {"Authorization": f"Bearer {settings.VOICESTUDIO_API_KEY}"} if settings.VOICESTUDIO_API_KEY else {}
    try:
        async with _client() as client:
            # VoiceStudio's ElevenLabs-compatible API lists your voice profiles.
            response = await client.get(f"{base}/elevenlabs/v1/voices", headers=headers, timeout=3.0)
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        return JsonResponse({
            "available": False, "url": base, "voices": [],
            "error": f"VoiceStudio is not reachable at {base} ({exc.__class__.__name__}).",
        })
    voices = [{"id": v.get("voice_id"), "name": v.get("name")} for v in data.get("voices", []) if isinstance(v, dict)]
    return JsonResponse({"available": True, "url": base, "voices": voices})
