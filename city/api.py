"""REST/JSON API for agents and the city snapshot.

Endpoints (all under /api/):
  GET  /api/graph/                       city snapshot
  GET  /api/agents/                      list agents
  POST /api/agents/                      register {name, role?, color?}
  POST /api/agents/<slug>/report/        report {action, path?, status?, message?, payload?}
  GET  /api/agents/<slug>/events/?limit= recent activity

Auth: local use needs no token. Set AGENTOS_API_TOKEN to require
"Authorization: Bearer <token>" on every request.
"""
from __future__ import annotations

import hmac
import json
from datetime import datetime, time, timedelta

from django.conf import settings
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from . import services
from .models import Agent, AgentEvent


def _unauthorised(request: HttpRequest) -> JsonResponse | None:
    token = getattr(settings, "AGENTOS_API_TOKEN", "")
    if not token:
        return None
    header = request.headers.get("Authorization", "")
    if not hmac.compare_digest(header, f"Bearer {token}"):
        return JsonResponse({"error": "Missing or invalid bearer token."}, status=401)
    return None


def _body(request: HttpRequest) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body)
    except ValueError as exc:
        raise services.TelemetryError("Body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise services.TelemetryError("Body must be a JSON object.")
    return data


def _not_json(request: HttpRequest) -> JsonResponse | None:
    """POSTs that change files must say they are JSON. A plain cross-site form or no-cors fetch
    cannot set this header without a CORS preflight, which Gotham never allows."""
    if request.content_type != "application/json":
        return JsonResponse({"error": "Send the body as application/json."}, status=415)
    return None


def _error(message: str, status: int) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _agent_json(agent: Agent) -> dict:
    return services.agent_payload(agent)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def agents(request: HttpRequest) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    if request.method == "GET":
        items = Agent.objects.select_related("current_node").order_by("name")
        return JsonResponse({"agents": [_agent_json(a) for a in items]})
    try:
        data = _body(request)
        agent, created = services.register_agent(
            name=str(data.get("name", "")),
            role=str(data.get("role", "") or ""),
            color=data.get("color") or None,
            provider=str(data.get("provider", "") or ""),
        )
    except services.TelemetryError as exc:
        return _error(str(exc), 400)
    return JsonResponse({"agent": _agent_json(agent), "created": created}, status=201 if created else 200)


@csrf_exempt
@require_http_methods(["POST"])
def agent_report(request: HttpRequest, slug: str) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    agent = get_object_or_404(Agent.objects.select_related("current_node"), slug=slug)
    try:
        data = _body(request)
        event = services.report(
            agent,
            action=str(data.get("action", "")),
            path=data.get("path") or None,
            status=data.get("status") or None,
            message=str(data.get("message", "") or ""),
            payload=data.get("payload") if isinstance(data.get("payload"), dict) else None,
        )
    except services.NodeNotFound as exc:
        return _error(str(exc), 404)
    except services.TelemetryError as exc:
        return _error(str(exc), 400)
    agent.refresh_from_db()
    return JsonResponse({"agent": _agent_json(agent), "event_id": event.id, "kind": event.kind})


@require_GET
def agent_events(request: HttpRequest, slug: str) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    agent = get_object_or_404(Agent, slug=slug)
    try:
        limit = min(max(int(request.GET.get("limit", 50)), 1), 500)
    except ValueError:
        return _error("limit must be an integer.", 400)
    items = AgentEvent.objects.filter(agent=agent).select_related("node")[:limit]
    return JsonResponse({
        "agent": agent.slug,
        "events": [
            {
                "kind": e.kind,
                "path": e.node.path if e.node else None,
                "message": e.message,
                "payload": e.payload,
                "created_at": e.created_at.isoformat(),
            }
            for e in items
        ],
    })


@require_GET
def graph(request: HttpRequest) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    return JsonResponse(services.graph_snapshot())


@require_GET
def activity(request: HttpRequest) -> JsonResponse:
    """Agent activity per day for the HUD's dot grid.

    GET /api/activity/?days=14&limit=16 returns, for the last `days` days (today included):
      days:      ISO dates, oldest first
      totals:    events per day
      districts: {slug: events per day}
      files:     the `limit` busiest files, each with events per day
    """
    denied = _unauthorised(request)
    if denied:
        return denied
    try:
        days = min(max(int(request.GET.get("days", 14)), 1), 60)
        limit = min(max(int(request.GET.get("limit", 16)), 1), 100)
    except ValueError:
        return _error("days and limit must be integers.", 400)

    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    since = timezone.make_aware(datetime.combine(start, time.min))
    day_list = [start + timedelta(days=i) for i in range(days)]
    index = {d: i for i, d in enumerate(day_list)}

    rows = (
        AgentEvent.objects.filter(created_at__gte=since)
        .annotate(day=TruncDate("created_at"))
        .values("day", "node__path", "node__title", "node__district__slug")
        .annotate(n=Count("id"))
    )
    totals = [0] * days
    districts: dict[str, list[int]] = {}
    files: dict[str, dict] = {}
    for row in rows:
        i = index.get(row["day"])
        if i is None:
            continue
        totals[i] += row["n"]
        slug = row["node__district__slug"]
        if slug:
            districts.setdefault(slug, [0] * days)[i] += row["n"]
        path = row["node__path"]
        if path:
            entry = files.setdefault(path, {
                "path": path, "title": row["node__title"], "district": slug, "counts": [0] * days,
            })
            entry["counts"][i] += row["n"]

    busiest = sorted(files.values(), key=lambda f: (-sum(f["counts"]), f["path"]))[:limit]
    return JsonResponse({
        "days": [d.isoformat() for d in day_list],
        "totals": totals,
        "districts": districts,
        "files": busiest,
    })


@require_GET
def health(request: HttpRequest) -> JsonResponse:
    """Liveness check for Docker. No token needed and no data returned."""
    return JsonResponse({"ok": True})
