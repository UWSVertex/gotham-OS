from django.contrib import admin
from django.urls import path

from city import api, files_api, llm, views

urlpatterns = [
    path("", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("api/graph/", api.graph, name="api-graph"),
    path("api/files/", files_api.file_view, name="api-files"),
    path("api/activity/", api.activity, name="api-activity"),
    path("api/health/", api.health, name="api-health"),
    path("api/llm/models/", llm.llm_models, name="api-llm-models"),
    path("api/llm/chat/", llm.llm_chat, name="api-llm-chat"),
    path("api/voice/status/", llm.voice_status, name="api-voice-status"),
    path("api/agents/", api.agents, name="api-agents"),
    path("api/agents/<slug:slug>/report/", api.agent_report, name="api-agent-report"),
    path("api/agents/<slug:slug>/events/", api.agent_events, name="api-agent-events"),
]
