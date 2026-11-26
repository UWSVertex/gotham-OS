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
    "invent files, agents or events that are not in it. You cannot take actions on the map or run tools "
    "yet; if asked to, say so plainly."
)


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

    if persona:
        summary = await sync_to_async(city_summary)()
        messages = [{"role": "system", "content": f"{ALFRED_PROMPT}\n\n{summary}"}] + messages

    base = _ollama_url()
    # Ask thinking-capable models to answer directly, for a snappier chat.
    payload = {"model": model, "messages": messages, "stream": True, "think": False}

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
                            delta = (data.get("message") or {}).get("content") or ""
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
