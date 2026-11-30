"""Unified Account, separated LoginIdentity, and L2 AccountPreference models.

Design invariants:
- `Account` is the sole persistent user identity across HerbLens (`account_id` UUID).
- External credentials (`email`, `qq`) live exclusively in `LoginIdentity` — never as primary keys.
- At most one `email` and one `qq` identity per `Account`; each `(provider, identifier)` belongs
  to at most one `Account` globally (and is physically deleted upon full account deletion).
- Normal accounts are passwordless (`set_unusable_password()`).
- In PR #4A, `AccountPreference` implements ONLY L2 `user_instructions`; Memory and health
  consent toggles are deferred to PR #4B.
"""

from __future__ import annotations

import uuid
from typing import Any

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class AccountManager(BaseUserManager["Account"]):
    """Custom manager supporting passwordless user accounts and staff superusers."""

    def create_user(
        self,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "Account":
        account = self.model(**extra_fields)
        if password:
            account.set_password(password)
        else:
            account.set_unusable_password()
        account.save(using=self._db)
        return account

    def create_superuser(
        self,
        account_id: uuid.UUID | str | None = None,
        password: str | None = None,
        **extra_fields: Any,
    ) -> "Account":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("status", Account.Status.ACTIVE)
        if account_id is not None:
            extra_fields["account_id"] = uuid.UUID(str(account_id))
        if not password:
            raise ValueError("Superuser requires a password for Django Admin access.")
        return self.create_user(password=password, **extra_fields)


class Account(AbstractBaseUser, PermissionsMixin):
    """Internal long-lived user account decoupled from login credentials."""

    class Status(models.TextChoices):
        ACTIVE = "active", "正常启用"
        DELETION_PENDING = "deletion_pending", "待注销清理"
        DELETED = "deleted", "已注销擦除"

    account_id = models.UUIDField(
        default=uuid.uuid4,
        unique=True,
        editable=False,
        db_index=True,
    )
    display_name = models.CharField(max_length=80, blank=True)
    avatar_url = models.URLField(max_length=500, blank=True)
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = AccountManager()

    USERNAME_FIELD = "account_id"
    REQUIRED_FIELDS: list[str] = []

    class Meta:
        ordering = ["-created_at"]

    @property
    def is_usable_account(self) -> bool:
        return bool(self.is_active and self.status == self.Status.ACTIVE)

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self.display_name and self.status == self.Status.ACTIVE:
            short_hex = str(self.account_id).replace("-", "")[:6]
            self.display_name = f"本草用户_{short_hex}"
        if not self.password:
            self.set_unusable_password()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.display_name or 'Account'} ({self.account_id})"


class LoginIdentity(models.Model):
    """Verified external login credential bound to an Account (at most 1 email + 1 QQ)."""

    class Provider(models.TextChoices):
        EMAIL = "email", "邮箱验证码"
        QQ = "qq", "QQ OAuth"

    account = models.ForeignKey(
        Account,
        on_delete=models.CASCADE,
        related_name="identities",
    )
    provider = models.CharField(max_length=16, choices=Provider.choices)
    identifier = models.CharField(max_length=255)
    provider_extra_json = models.JSONField(default=dict, blank=True)
    verified_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["account_id", "provider"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "identifier"],
                name="uniq_login_identity_provider_identifier",
            ),
            models.UniqueConstraint(
                fields=["account", "provider"],
                name="uniq_account_single_provider_identity",
            ),
        ]

    @staticmethod
    def normalize_identifier(provider: str, identifier: str) -> str:
        clean = (identifier or "").strip()
        if provider == LoginIdentity.Provider.EMAIL:
            return clean.lower()
        return clean

    def clean(self) -> None:
        super().clean()
        self.identifier = self.normalize_identifier(self.provider, self.identifier)
        if not self.identifier:
            raise ValidationError("LoginIdentity identifier cannot be empty.")

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.provider}:{self.identifier} -> {self.account.account_id}"


class AccountPreference(models.Model):
    """Account-level L2 User Instructions (PR #4A scope; Memory/Health toggles deferred to PR #4B)."""

    MAX_INSTRUCTIONS_CHARS = 4000

    account = models.OneToOneField(
        Account,
        on_delete=models.CASCADE,
        related_name="preference",
        primary_key=True,
    )
    user_instructions = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self) -> None:
        super().clean()
        if len(self.user_instructions or "") > self.MAX_INSTRUCTIONS_CHARS:
            raise ValidationError(
                f"user_instructions cannot exceed {self.MAX_INSTRUCTIONS_CHARS} characters."
            )

    def __str__(self) -> str:
        return f"Preference({self.account.account_id})"
