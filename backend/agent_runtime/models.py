"""Django ORM models for multi-turn consultation sessions and structured reports."""

from __future__ import annotations

from django.db import models

from agent_runtime.dependencies import ConsultationStage


class ChatSession(models.Model):
    """Persistent multi-turn Agent Runtime session with owner binding and fencing lock."""

    class Stage(models.TextChoices):
        OPENING = ConsultationStage.OPENING, "阶段 1：开场"
        DYNAMIC_INQUIRY = ConsultationStage.DYNAMIC_INQUIRY, "阶段 2：动态问诊"
        CONVERGENCE = ConsultationStage.CONVERGENCE, "阶段 3：收束判断"
        REPORT_GENERATED = ConsultationStage.REPORT_GENERATED, "阶段 4：已生成报告"
        STOPPED_BY_USER = ConsultationStage.STOPPED_BY_USER, "用户主动停止"
        EMERGENCY_INTERRUPTED = ConsultationStage.EMERGENCY_INTERRUPTED, "急危重安全中断"

    session_id = models.SlugField(max_length=100, unique=True)
    # Binds each session to an authenticated Django user ("user:<pk>") or browser session ("anon:<key>").
    owner_key = models.CharField(max_length=128, db_index=True, default="")
    skill_name = models.CharField(max_length=64, default="inquire-tree")
    stage = models.CharField(max_length=32, choices=Stage.choices, default=Stage.OPENING)

    # Full, unpruned Pydantic AI message history serialized via ModelMessagesTypeAdapter.
    # Model-context compaction never deletes entries stored here.
    messages_json = models.TextField(default="[]")

    loaded_references = models.JSONField(default=list, blank=True)
    citations = models.JSONField(default=list, blank=True)
    convergence_json = models.JSONField(null=True, blank=True)

    emergency_triggered = models.BooleanField(default=False)
    emergency_reason = models.CharField(max_length=500, blank=True)
    user_stopped = models.BooleanField(default=False)

    # Concurrency & fencing-token protection for same-session writes and artifact creation.
    version = models.PositiveIntegerField(default=0)
    is_processing = models.BooleanField(default=False)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    lock_token = models.CharField(max_length=64, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"{self.session_id} [{self.skill_name} / {self.stage}]"


class ConsultationArtifact(models.Model):
    """Validated Stage 4 structured TCM consultation report paired with Stage 3 convergence."""

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="artifacts",
    )
    convergence_mode = models.CharField(max_length=32)
    convergence_json = models.JSONField(default=dict, blank=True)
    report_json = models.JSONField()
    report_markdown = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Artifact #{self.pk} ({self.session.session_id} / {self.convergence_mode})"
