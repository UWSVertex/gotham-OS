from django.contrib import admin

from .models import Agent, AgentEvent, District, MemoryLink, MemoryNode


@admin.register(District)
class DistrictAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "kind", "anchor_x", "anchor_z", "radius")
    list_filter = ("kind",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(MemoryNode)
class MemoryNodeAdmin(admin.ModelAdmin):
    list_display = ("path", "district", "kind", "size_bytes", "height", "access_count")
    list_filter = ("kind", "district")
    search_fields = ("path", "title")
    readonly_fields = ("content_hash", "created_at", "updated_at")


@admin.register(MemoryLink)
class MemoryLinkAdmin(admin.ModelAdmin):
    list_display = ("source", "target_ref", "target", "kind", "pulse_count")
    list_filter = ("kind",)
    search_fields = ("target_ref", "source__path")


@admin.register(Agent)
class AgentAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "status", "current_node", "last_seen_at")
    list_filter = ("status",)
    search_fields = ("name", "slug", "role")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(AgentEvent)
class AgentEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "agent", "kind", "node")
    list_filter = ("kind", "agent")
    search_fields = ("message",)
    readonly_fields = ("created_at",)
