"""Notification outbox: rendered Hindi text stored for audit; worker sends after commit.

Pluggable sender (ConsoleSender default). No runtime external network calls.
"""

from __future__ import annotations

from django.db import models
from django.db.models import Q
from django.utils import timezone


class Outbox(models.Model):
    class Channel(models.TextChoices):
        WHATSAPP = "WHATSAPP", "WhatsApp"
        SMS = "SMS", "SMS"

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        SENT = "SENT", "Sent"
        FAILED = "FAILED", "Failed"
        DEAD = "DEAD", "Dead (max attempts)"

    message_id = models.BigAutoField(primary_key=True)
    farmer = models.ForeignKey(
        "farmers.Farmer",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="outbox_messages",
    )
    phone = models.CharField(max_length=10)
    template_code = models.CharField(max_length=40)
    payload = models.JSONField(default=dict)
    rendered_text = models.TextField()
    channel = models.CharField(max_length=10, choices=Channel.choices, default=Channel.WHATSAPP)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    dedupe_key = models.CharField(max_length=128, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications_outbox"
        constraints = [
            models.CheckConstraint(
                condition=Q(phone__regex=r"^[6-9][0-9]{9}$"), name="outbox_phone_format"
            ),
        ]
        indexes = [
            # Worker claims PENDING rows by next_attempt_at (FOR UPDATE SKIP LOCKED).
            models.Index(
                fields=["next_attempt_at"], condition=Q(status="PENDING"), name="outbox_pending_idx"
            ),
            models.Index(fields=["status", "-created_at"], name="outbox_status_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"Outbox#{self.pk} {self.template_code} -> {self.status}"


class NotificationReceipt(models.Model):
    """Per-user acknowledgement state so reading/acking is independent across logins."""

    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="notification_receipts",
    )
    outbox = models.ForeignKey(
        Outbox,
        on_delete=models.CASCADE,
        related_name="receipts",
    )
    acknowledged_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notifications_receipt"
        constraints = [
            models.UniqueConstraint(
                fields=["user", "outbox"],
                name="notif_receipt_user_outbox_unique",
            )
        ]
        indexes = [
            models.Index(fields=["user", "outbox"], name="notif_receipt_user_outbox_idx"),
        ]

    def __str__(self) -> str:
        return f"Receipt(user={self.user_id}, outbox={self.outbox_id})"
