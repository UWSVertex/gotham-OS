"""Mission endpoints for the HUD and for runners.

HUD
  POST /api/missions/                   {request, model}   Alfred plans (may take a few seconds)
                                        {request, agent, history?} a direct message to one crew agent
  GET  /api/missions/?limit=10          recent missions
  GET  /api/missions/<id>/              one mission with its steps
  POST /api/missions/<id>/approve/      queue the steps for the crew
  POST /api/missions/<id>/cancel/
Runners
  POST /api/missions/steps/claim/       {providers: ["Copilot"], runner: "desktop"} -> step or 204
  POST /api/missions/steps/<id>/result/ {ok, output, error}
"""
from __future__ import annotations

import json

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import missions
from .api import _error, _unauthorised
from .models import Agent, Mission, MissionStep


def _json(request: HttpRequest) -> dict:
    try:
        data = json.loads(request.body or b"{}")
    except ValueError as exc:
        raise ValueError("Body must be valid JSON.") from exc
    if not isinstance(data, dict):
        raise ValueError("Body must be a JSON object.")
    return data


@csrf_exempt
@require_http_methods(["GET", "POST"])
def mission_list(request: HttpRequest) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    if request.method == "GET":
        try:
            limit = min(max(int(request.GET.get("limit", 10)), 1), 50)
        except ValueError:
            return _error("limit must be an integer.", 400)
        items = Mission.objects.prefetch_related("steps__agent")[:limit]
        return JsonResponse({"missions": [missions.mission_payload(m) for m in items]})
    try:
        data = _json(request)
    except ValueError as exc:
        return _error(str(exc), 400)
    text = str(data.get("request", "")).strip()
    model = str(data.get("model", "")).strip()
    if not text:
        return _error("Tell Alfred what the mission is.", 400)
    if data.get("agent"):
        # A direct message to one crew agent.
        agent = Agent.objects.filter(slug=str(data["agent"])).first()
        if agent is None:
            return _error("Unknown agent.", 404)
        history = data.get("history") if isinstance(data.get("history"), list) else []
        try:
            mission = missions.direct_message(agent, text[:4000], history)
        except ValueError as exc:
            return _error(str(exc), 400)
        return JsonResponse({"mission": missions.mission_payload(mission)}, status=201)
    if not model:
        return _error("Choose a model for Alfred.", 400)
    mission = missions.plan_mission(text[:4000], model)
    return JsonResponse({"mission": missions.mission_payload(mission)}, status=201)


@require_GET
def mission_detail(request: HttpRequest, pk: int) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    return JsonResponse({"mission": missions.mission_payload(get_object_or_404(Mission, pk=pk))})


@csrf_exempt
@require_POST
def mission_approve(request: HttpRequest, pk: int) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    mission = get_object_or_404(Mission, pk=pk)
    try:
        missions.approve(mission)
    except ValueError as exc:
        return _error(str(exc), 409)
    return JsonResponse({"mission": missions.mission_payload(mission)})


@csrf_exempt
@require_POST
def mission_cancel(request: HttpRequest, pk: int) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    mission = missions.cancel(get_object_or_404(Mission, pk=pk))
    return JsonResponse({"mission": missions.mission_payload(mission)})


@csrf_exempt
@require_POST
def step_claim(request: HttpRequest) -> HttpResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    try:
        data = _json(request)
    except ValueError as exc:
        return _error(str(exc), 400)
    providers = data.get("providers") or []
    if not isinstance(providers, list) or not providers:
        return _error("Say which providers this runner can run, e.g. [\"Copilot\"].", 400)
    step = missions.claim_step([str(p) for p in providers], str(data.get("runner") or "runner"))
    if step is None:
        return HttpResponse(status=204)
    return JsonResponse({"step": missions.step_payload(step), "mission": {"id": step.mission_id, "request": step.mission.request}})


@csrf_exempt
@require_POST
def step_result(request: HttpRequest, pk: int) -> JsonResponse:
    denied = _unauthorised(request)
    if denied:
        return denied
    step = get_object_or_404(MissionStep.objects.select_related("mission", "agent"), pk=pk)
    if step.status != MissionStep.Status.RUNNING:
        return _error("This step is not running.", 409)
    try:
        data = _json(request)
    except ValueError as exc:
        return _error(str(exc), 400)
    from .vault import current_workspace_root

    result = missions.finish_step(
        step, ok=bool(data.get("ok")), output=str(data.get("output") or ""), error=str(data.get("error") or ""),
        vault=current_workspace_root(),
    )
    mission = result if isinstance(result, Mission) else result.mission
    mission.refresh_from_db()
    return JsonResponse({"mission": missions.mission_payload(mission)})


@csrf_exempt
@require_POST
def step_access(request: HttpRequest, pk: int) -> JsonResponse:
    """Your answer when a step asks for a folder outside the vault: allow the folders, or deny."""
    denied = _unauthorised(request)
    if denied:
        return denied
    step = get_object_or_404(MissionStep.objects.select_related("mission", "agent"), pk=pk)
    try:
        data = _json(request)
    except ValueError as exc:
        return _error(str(exc), 400)
    try:
        if data.get("allow"):
            folders = data.get("folders") or []
            if not isinstance(folders, list) or not all(isinstance(f, str) for f in folders):
                return _error("folders must be a list of folder paths.", 400)
            missions.grant_access(step, folders)
            mission = step.mission
        else:
            mission = missions.deny_access(step)
    except ValueError as exc:
        return _error(str(exc), 409)
    mission.refresh_from_db()
    return JsonResponse({"mission": missions.mission_payload(mission)})
