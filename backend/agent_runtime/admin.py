"""Django Admin registration for ChatSession, ChatTurn, ChatContextItem, ConsultationArtifact, and ObserverJob."""

from django.contrib import admin

from agent_runtime.models import (
    ChatContextItem,
    ChatSession,
    ChatTurn,
    ConsultationArtifact,
    ContextSourceLink,
    ObserverJob,
)


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = (
        "session_id",
        "account",
        "active_skill",
        "stage",
        "turn_count",
        "last_observed_turn_seq",
        "is_processing",
        "version",
        "updated_at",
    )
    list_filter = ("active_skill", "stage", "is_processing")
    search_fields = ("session_id", "account__account_id")
    readonly_fields = ("lock_token", "version", "created_at", "updated_at")


@admin.register(ChatTurn)
class ChatTurnAdmin(admin.ModelAdmin):
    list_display = ("turn_id", "session", "seq", "mode", "consultation_seq", "created_at")
    list_filter = ("mode",)
    search_fields = ("turn_id", "session__session_id")
    readonly_fields = ("created_at",)


@admin.register(ChatContextItem)
class ChatContextItemAdmin(admin.ModelAdmin):
    list_display = ("item_id", "session", "item_type", "status", "updated_at")
    list_filter = ("item_type", "status")
    search_fields = ("item_id", "session__session_id", "content")
    readonly_fields = ("created_at", "updated_at")


@admin.register(ContextSourceLink)
class ContextSourceLinkAdmin(admin.ModelAdmin):
    list_display = ("id", "context_item", "turn", "created_at")
    readonly_fields = ("created_at",)


@admin.register(ConsultationArtifact)
class ConsultationArtifactAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "account", "consultation_seq", "convergence_mode", "created_at")
    list_filter = ("convergence_mode",)
    search_fields = ("session__session_id", "account__account_id")
    readonly_fields = ("created_at",)


@admin.register(ObserverJob)
class ObserverJobAdmin(admin.ModelAdmin):
    list_display = (
        "job_id",
        "session",
        "turn_seq",
        "status",
        "attempts",
        "max_attempts",
        "updated_at",
    )
    list_filter = ("status",)
    search_fields = ("job_id", "session__session_id")
    readonly_fields = ("worker_token", "created_at", "updated_at")
