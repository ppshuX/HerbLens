"""Django ORM models for Account-owned ChatSessions, Atomic ChatContext, Artifacts, and ObserverJobs."""

from __future__ import annotations

from django.conf import settings
from django.db import models

from agent_runtime.dependencies import ConsultationStage


class ChatSession(models.Model):
    """Persistent multi-turn chat session owned by an Account with fencing-token concurrency guard.

    Lifecycle rules:
    - Starts in ordinary chat (`active_skill=""`, `stage="idle"`).
    - May activate a professional Skill (e.g., `active_skill="inquire-tree"`) across multiple
      independent consultations (`active_consultation_seq` increments on each new consultation).
    - When a consultation completes, stops, or triggers an emergency interrupt, `active_skill`
      returns to `""` so ordinary chat remains usable and future consultations run fresh safety checks.
    """

    class Stage(models.TextChoices):
        IDLE = ConsultationStage.IDLE, "普通对话态"
        OPENING = ConsultationStage.OPENING, "阶段 1：开场"
        DYNAMIC_INQUIRY = ConsultationStage.DYNAMIC_INQUIRY, "阶段 2：动态问诊"
        CONVERGENCE = ConsultationStage.CONVERGENCE, "阶段 3：收束判断"
        REPORT_GENERATED = ConsultationStage.REPORT_GENERATED, "阶段 4：已生成报告"
        STOPPED_BY_USER = ConsultationStage.STOPPED_BY_USER, "当次问诊主动停止"
        EMERGENCY_INTERRUPTED = ConsultationStage.EMERGENCY_INTERRUPTED, "当次问诊急危重中断"

    session_id = models.SlugField(max_length=100, unique=True)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="chat_sessions",
    )
    title = models.CharField(max_length=160, blank=True)

    # Empty string means ordinary chat (`GeneralAgent`); non-empty means active Skill execution.
    active_skill = models.CharField(max_length=64, blank=True, default="")
    pending_skill_offer = models.CharField(max_length=64, blank=True, default="")
    stage = models.CharField(max_length=32, choices=Stage.choices, default=Stage.IDLE)
    active_consultation_seq = models.PositiveIntegerField(default=0)
    last_consultation_end_msg_idx = models.PositiveIntegerField(default=0)
    stopped_consultation_end_msg_idx = models.PositiveIntegerField(default=0)

    # Full, unpruned Pydantic AI message history serialized via ModelMessagesTypeAdapter.
    messages_json = models.TextField(default="[]")
    requires_local_model = models.BooleanField(default=False)

    # Consultation-scoped working state (reset at the start of each new consultation).
    loaded_references = models.JSONField(default=list, blank=True)
    citations = models.JSONField(default=list, blank=True)
    convergence_json = models.JSONField(null=True, blank=True)
    last_emergency_reason = models.CharField(max_length=500, blank=True)

    turn_count = models.PositiveIntegerField(default=0)
    last_observed_turn_seq = models.PositiveIntegerField(default=0)

    # Concurrency & fencing-token protection for same-session writes.
    version = models.PositiveIntegerField(default=0)
    is_processing = models.BooleanField(default=False)
    processing_started_at = models.DateTimeField(null=True, blank=True)
    lock_token = models.CharField(max_length=64, blank=True, default="")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        mode = self.active_skill or "general"
        return f"{self.session_id} [{mode} / {self.stage}]"


class ChatTurn(models.Model):
    """Immutable per-turn dialogue record with stable turn_id for provenance and FIFO ordering."""

    turn_id = models.SlugField(max_length=64, unique=True)
    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="turns",
    )
    seq = models.PositiveIntegerField()
    mode = models.CharField(max_length=40, default="general_chat")
    consultation_seq = models.PositiveIntegerField(default=0)
    user_text = models.TextField()
    # Reserved multimodal attachment metadata descriptor (no vision model invoked in PR #4A).
    attachments_meta_json = models.JSONField(default=list, blank=True)
    assistant_text = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["session_id", "seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "seq"],
                name="uniq_chat_turn_session_seq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.session.session_id}#T{self.seq} ({self.turn_id})"


class ChatContextItem(models.Model):
    """Atomic per-session context item maintained asynchronously by Observer Graph."""

    class ItemType(models.TextChoices):
        FACT = "fact", "已知事实"
        USER_PREFERENCE = "user_preference", "本聊偏好"
        FORMAL_DECISION = "formal_decision", "正式决定"
        PENDING_DISCUSSION = "pending_discussion", "待讨论事项"
        GOAL = "goal", "当前目标"
        PROGRESS = "progress", "当前进度"
        TODO = "todo", "待办事项"
        OPEN_ISSUE = "open_issue", "尚未解决的问题"

    class Status(models.TextChoices):
        ACTIVE = "active", "生效中"
        SUPERSEDED = "superseded", "已被替代"
        ARCHIVED = "archived", "已归档"
        DELETED = "deleted", "已删除"

    item_id = models.SlugField(max_length=64, unique=True)
    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="context_items",
    )
    item_type = models.CharField(max_length=32, choices=ItemType.choices)
    content = models.TextField()
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    superseded_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="supersedes",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["session_id", "id"]

    def __str__(self) -> str:
        return f"{self.item_id} [{self.item_type}/{self.status}]: {self.content[:40]}"


class ContextSourceLink(models.Model):
    """Provenance edge linking an atomic ChatContextItem back to supporting ChatTurn(s)."""

    context_item = models.ForeignKey(
        ChatContextItem,
        on_delete=models.CASCADE,
        related_name="source_links",
    )
    turn = models.ForeignKey(
        ChatTurn,
        on_delete=models.CASCADE,
        related_name="derived_context_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["context_item_id", "turn_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["context_item", "turn"],
                name="uniq_context_item_turn_source",
            )
        ]


class ConsultationArtifact(models.Model):
    """Validated Stage 4 TCM consultation report bound to Account and consultation_seq."""

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="artifacts",
    )
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="consultation_artifacts",
    )
    consultation_seq = models.PositiveIntegerField(default=1)
    convergence_mode = models.CharField(max_length=32)
    convergence_json = models.JSONField(default=dict, blank=True)
    report_json = models.JSONField()
    report_markdown = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self) -> str:
        return f"Artifact #{self.pk} ({self.session.session_id}#C{self.consultation_seq})"


class ObserverJob(models.Model):
    """Durable SQLite task entry processed asynchronously in per-session FIFO order."""

    class Status(models.TextChoices):
        PENDING = "pending", "待处理"
        RUNNING = "running", "处理中"
        SUCCEEDED = "succeeded", "已更新"
        NO_OP = "no_op", "无需更新"
        FAILED = "failed", "已失败"

    job_id = models.SlugField(max_length=64, unique=True)
    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name="observer_jobs",
    )
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="observer_jobs",
    )
    target_turn = models.ForeignKey(
        ChatTurn,
        on_delete=models.CASCADE,
        related_name="observer_jobs",
    )
    turn_seq = models.PositiveIntegerField(db_index=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    worker_token = models.CharField(max_length=64, blank=True, default="")
    claimed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    max_attempts = models.PositiveIntegerField(default=3)
    proposals_json = models.JSONField(default=list, blank=True)
    last_error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["session_id", "turn_seq"]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "turn_seq"],
                name="uniq_observer_job_session_turn_seq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.job_id} [{self.session.session_id}#T{self.turn_seq} {self.status}]"
