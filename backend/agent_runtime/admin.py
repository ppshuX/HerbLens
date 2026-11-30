"""Django Admin registration for consultation sessions and structured report artifacts."""

from django.contrib import admin

from agent_runtime.models import ChatSession, ConsultationArtifact


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = (
        "session_id",
        "owner_key",
        "skill_name",
        "stage",
        "emergency_triggered",
        "user_stopped",
        "is_processing",
        "version",
        "updated_at",
    )
    list_filter = ("skill_name", "stage", "emergency_triggered", "user_stopped")
    search_fields = ("session_id", "owner_key", "emergency_reason")
    readonly_fields = ("owner_key", "lock_token", "version", "created_at", "updated_at")


@admin.register(ConsultationArtifact)
class ConsultationArtifactAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "convergence_mode", "created_at")
    list_filter = ("convergence_mode",)
    search_fields = ("session__session_id",)
    readonly_fields = ("created_at",)
