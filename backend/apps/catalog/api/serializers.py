"""Catalog serializers (shape validation layer)."""

from __future__ import annotations

from apps.catalog.models import (
    Machine,
    Operator,
    OperatorUnavailability,
    ServiceType,
)
from rest_framework import serializers


class ServiceTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServiceType
        fields = [
            "id",
            "code",
            "name",
            "name_hi",
            "pricing_unit",
            "base_rate",
            "needs_power_unit",
            "implement_type",
            "needs_operator",
            "est_acres_per_hour",
            "is_agricultural",
            "active",
        ]
        read_only_fields = fields


class MachineSerializer(serializers.ModelSerializer):
    home_village_name = serializers.CharField(
        source="home_village.name", read_only=True, default=None
    )

    class Meta:
        model = Machine
        fields = [
            "id",
            "asset_code",
            "kind",
            "machine_type",
            "status",
            "engine_hours",
            "service_interval_hours",
            "last_service_hours",
            "purchase_cost",
            "purchased_on",
            "home_village",
            "home_village_name",
            "created_at",
        ]
        read_only_fields = ["id", "home_village_name", "created_at"]


class MachineCreateSerializer(serializers.Serializer):
    asset_code = serializers.CharField(max_length=16)
    kind = serializers.ChoiceField(choices=Machine.Kind.choices)
    machine_type = serializers.ChoiceField(choices=Machine.MachineType.choices)
    status = serializers.ChoiceField(choices=Machine.Status.choices, required=False)
    engine_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    service_interval_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, allow_null=True, min_value=0
    )
    last_service_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    purchase_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, required=False, allow_null=True
    )
    purchased_on = serializers.DateField(required=False, allow_null=True)
    home_village_id = serializers.IntegerField(required=False, allow_null=True)


class MachineUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Machine.Status.choices, required=False)
    service_interval_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, allow_null=True
    )
    engine_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    last_service_hours = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    home_village_id = serializers.IntegerField(required=False, allow_null=True)


class OperatorSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.phone", read_only=True, default=None)
    home_village_name = serializers.CharField(
        source="home_village.name", read_only=True, default=None
    )

    class Meta:
        model = Operator
        fields = [
            "id",
            "name",
            "phone",
            "user",
            "hourly_wage",
            "home_village",
            "home_village_name",
            "is_active",
        ]
        read_only_fields = ["id", "phone", "home_village_name"]


class OperatorCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    user_id = serializers.IntegerField(required=False, allow_null=True)
    hourly_wage = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    home_village_id = serializers.IntegerField(required=False, allow_null=True)


class OperatorUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    hourly_wage = serializers.DecimalField(
        max_digits=10, decimal_places=2, required=False, min_value=0
    )
    home_village_id = serializers.IntegerField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)


class UnavailabilityCreateSerializer(serializers.Serializer):
    start = serializers.DateTimeField()
    end = serializers.DateTimeField()
    reason = serializers.CharField(max_length=200)


class UnavailabilitySerializer(serializers.ModelSerializer):
    start = serializers.SerializerMethodField()
    end = serializers.SerializerMethodField()

    class Meta:
        model = OperatorUnavailability
        fields = ["id", "operator", "start", "end", "reason", "created_at"]

    def get_start(self, obj) -> str | None:
        return obj.period.lower.isoformat() if obj.period.lower else None

    def get_end(self, obj) -> str | None:
        return obj.period.upper.isoformat() if obj.period.upper else None
