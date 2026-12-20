"""Accounts: staff/operator/mechanic/owner users, audit log, and AppSetting config."""

from __future__ import annotations

from typing import Any

from apps.common.validators import validate_phone
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class Role(models.TextChoices):
    OWNER = "OWNER", "Owner"
    MANAGER = "MANAGER", "Manager"
    OPERATOR = "OPERATOR", "Operator"
    MECHANIC = "MECHANIC", "Mechanic"
    FARMER = "FARMER", "Farmer"


class EmploymentStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    SUSPENDED = "SUSPENDED", "Suspended"
    TERMINATED = "TERMINATED", "Terminated"


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, phone: str, name: str, password: str | None = None, **extra: Any) -> User:
        if not phone:
            raise ValueError("Phone number is required")
        extra.setdefault("role", Role.OPERATOR)
        user = self.model(phone=phone, name=(name or "").strip(), **extra)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self, phone: str, name: str, password: str | None = None, **extra: Any
    ) -> User:
        extra.setdefault("role", Role.OWNER)
        extra["is_staff"] = True
        extra["is_superuser"] = True
        extra["is_active"] = True
        return self.create_user(phone, name, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user: 10-digit mobile number is the login identifier (USERNAME_FIELD)."""

    phone = models.CharField(max_length=10, unique=True, validators=[validate_phone])
    name = models.CharField(max_length=80)
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.OPERATOR)
    is_active = models.BooleanField(default=True)
    employment_status = models.CharField(
        max_length=16,
        choices=EmploymentStatus.choices,
        default=EmploymentStatus.ACTIVE,
    )
    status_reason = models.TextField(blank=True, default="")
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["name"]

    class Meta:
        db_table = "accounts_user"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(phone__regex=r"^[6-9][0-9]{9}$"),
                name="user_phone_format",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=["OWNER", "MANAGER", "OPERATOR", "MECHANIC", "FARMER"]),
                name="user_role_valid",
            ),
            # char_length(name) >= 2 expressed as a regex (Postgres `.` excludes newline).
            models.CheckConstraint(
                condition=models.Q(name__regex=r"^(.|\n){2,}$"),
                name="user_name_min_length",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.role})"

    @property
    def is_owner(self) -> bool:
        return self.role == Role.OWNER

    @property
    def is_manager(self) -> bool:
        return self.role == Role.MANAGER

    @property
    def is_operator(self) -> bool:
        return self.role == Role.OPERATOR


class AuditLog(models.Model):
    """Append-only record of privileged mutations (who changed what, before/after)."""

    actor = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="audit_logs"
    )
    entity = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=64)
    action = models.CharField(max_length=32)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    reason = models.TextField(blank=True, default="")
    request_id = models.UUIDField(null=True, blank=True)
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "accounts_auditlog"
        indexes = [
            models.Index(fields=["entity", "entity_id"], name="audit_entity_idx"),
            models.Index(fields=["at"], name="audit_at_idx"),
        ]
        ordering = ["-at", "-id"]

    def __str__(self) -> str:
        return (
            f"{self.at:%Y-%m-%d %H:%M} {self.actor_id} {self.action} {self.entity}:{self.entity_id}"
        )


class AppSetting(models.Model):
    """Configuration table — no magic numbers in code (hard rule 4)."""

    key = models.CharField(max_length=64, primary_key=True)
    value = models.JSONField()
    description = models.TextField(blank=True, default="")

    class Meta:
        db_table = "accounts_appsetting"

    def __str__(self) -> str:
        return self.key
