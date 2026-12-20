from __future__ import annotations

from apps.accounts.models import AuditLog, User
from rest_framework import serializers


class UserSerializer(serializers.ModelSerializer):
    operator_id = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "phone",
            "name",
            "role",
            "is_active",
            "employment_status",
            "status_reason",
            "operator_id",
            "created_at",
        ]
        read_only_fields = fields

    def get_operator_id(self, obj) -> int | None:
        profile = getattr(obj, "operator_profile", None)
        return profile.pk if profile is not None else None


class LoginSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=10)
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class AuditLogSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.name", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_name",
            "entity",
            "entity_id",
            "action",
            "before",
            "after",
            "reason",
            "request_id",
            "at",
        ]
        read_only_fields = fields
