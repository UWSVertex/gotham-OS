from django.contrib import admin
from django.urls import path

from city import api, files_api, llm, missions_api, vault_api, views

urlpatterns = [
    path("", views.home, name="home"),
    path("admin/", admin.site.urls),
    path("api/graph/", api.graph, name="api-graph"),
    path("api/files/", files_api.file_view, name="api-files"),
    path("api/vault/", vault_api.vault_view, name="api-vault"),
    path("api/vault/browse/", vault_api.vault_browse, name="api-vault-browse"),
    path("api/activity/", api.activity, name="api-activity"),
    path("api/health/", api.health, name="api-health"),
    path("api/llm/models/", llm.llm_models, name="api-llm-models"),
    path("api/llm/chat/", llm.llm_chat, name="api-llm-chat"),
    path("api/voice/status/", llm.voice_status, name="api-voice-status"),
    path("api/missions/", missions_api.mission_list, name="api-missions"),
    path("api/missions/<int:pk>/", missions_api.mission_detail, name="api-mission"),
    path("api/missions/<int:pk>/approve/", missions_api.mission_approve, name="api-mission-approve"),
    path("api/missions/<int:pk>/cancel/", missions_api.mission_cancel, name="api-mission-cancel"),
    path("api/missions/steps/claim/", missions_api.step_claim, name="api-step-claim"),
    path("api/missions/steps/<int:pk>/result/", missions_api.step_result, name="api-step-result"),
    path("api/missions/steps/<int:pk>/access/", missions_api.step_access, name="api-step-access"),
    path("api/agents/", api.agents, name="api-agents"),
    path("api/agents/<slug:slug>/report/", api.agent_report, name="api-agent-report"),
    path("api/agents/<slug:slug>/events/", api.agent_events, name="api-agent-events"),
]
