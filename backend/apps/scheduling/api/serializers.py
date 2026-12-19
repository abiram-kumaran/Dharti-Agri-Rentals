"""Scheduling serializers (request shape + response presentation)."""

from __future__ import annotations

from apps.scheduling.models import Assignment, Booking, IntakeRequest, PriorityOverride
from rest_framework import serializers


class IntakeCreateSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(choices=IntakeRequest.Channel.choices)
    phone = serializers.RegexField(
        regex=r"^[0-9]{10}$",
        error_messages={"invalid": "Enter a 10-digit phone number."},
    )
    note = serializers.CharField(required=False, allow_blank=True, default="")
    received_at = serializers.DateTimeField(required=False, allow_null=True)
    audio_ref = serializers.FileField(required=False, allow_null=True)


class IntakeSerializer(serializers.ModelSerializer):
    booking_id = serializers.IntegerField(source="booking.token_no", read_only=True, default=None)
    status_label = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = IntakeRequest
        fields = [
            "id",
            "channel",
            "phone",
            "note",
            "audio_ref",
            "received_at",
            "status",
            "status_label",
            "booking_id",
            "handled_by",
            "created_at",
        ]
        read_only_fields = fields


class NewFieldSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=64)
    value = serializers.DecimalField(max_digits=10, decimal_places=4)
    unit = serializers.CharField(max_length=10)
    village_id = serializers.IntegerField(required=False, allow_null=True)
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)


class BookingCreateSerializer(serializers.Serializer):
    farmer_id = serializers.IntegerField(required=False, allow_null=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True, max_length=80)
    village_id = serializers.IntegerField(required=False, allow_null=True)
    field_id = serializers.IntegerField(required=False, allow_null=True)
    new_field = NewFieldSerializer(required=False)
    service_type = serializers.CharField()
    crop = serializers.CharField(required=False, allow_null=True)
    window_start = serializers.DateTimeField()
    window_end = serializers.DateTimeField()
    source = serializers.ChoiceField(choices=Booking.Source.choices, required=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    est_hours = serializers.DecimalField(
        max_digits=6, decimal_places=2, required=False, allow_null=True, min_value=0
    )
    priority_tier = serializers.IntegerField(required=False, default=2, min_value=1, max_value=3)
    intake_id = serializers.IntegerField(required=False, allow_null=True)
    backdate_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class BookingUpdateSerializer(serializers.Serializer):
    version = serializers.IntegerField()
    window_start = serializers.DateTimeField(required=False)
    window_end = serializers.DateTimeField(required=False)
    crop = serializers.CharField(required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True)


class BookingCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class PrioritySerializer(serializers.Serializer):
    to_tier = serializers.IntegerField(min_value=1, max_value=3)
    reason = serializers.CharField()


class GroupBookingSerializer(serializers.Serializer):
    group_id = serializers.IntegerField()
    service_type = serializers.CharField()
    crop = serializers.CharField(required=False, allow_null=True)
    window_start = serializers.DateTimeField()
    window_end = serializers.DateTimeField()
    source = serializers.ChoiceField(choices=Booking.Source.choices, required=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    fields = serializers.ListField(child=serializers.DictField(), required=False)
    backdate_reason = serializers.CharField(required=False, allow_blank=True, allow_null=True)


class AssignmentCreateSerializer(serializers.Serializer):
    booking_id = serializers.IntegerField()
    machine_id = serializers.IntegerField()
    implement_id = serializers.IntegerField(required=False, allow_null=True)
    operator_id = serializers.IntegerField(required=False, allow_null=True)
    work_start = serializers.DateTimeField()
    work_end = serializers.DateTimeField()


class AssignmentCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class WeatherHoldSerializer(serializers.Serializer):
    date_from = serializers.CharField()
    date_to = serializers.CharField()
    village_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, allow_empty=True
    )
    reason = serializers.CharField()


class RerunSerializer(serializers.Serializer):
    service_type = serializers.CharField(required=False, allow_null=True)
    from_date = serializers.CharField(required=False, allow_null=True)


def booking_summary(booking: Booking) -> dict:
    return {
        "id": booking.pk,
        "token_no": booking.token_no,
        "farmer": {
            "id": booking.farmer_id,
            "name": booking.farmer.name,
            "phone": booking.farmer.phone,
            "village": booking.farmer.village.name if booking.farmer.village_id else None,
        },
        "field": {
            "id": booking.field_id,
            "label": booking.field.label,
            "village": booking.field.village.name if booking.field.village_id else None,
            "area_acres": str(booking.field.area_acres),
            "entered_value": str(booking.field.entered_value)
            if booking.field.entered_value is not None
            else None,
            "entered_unit": booking.field.entered_unit,
            "factor_used": str(booking.field.factor_used)
            if booking.field.factor_used is not None
            else None,
        },
        "service_type": {
            "id": booking.service_type_id,
            "code": booking.service_type.code,
            "name": booking.service_type.name,
            "name_hi": booking.service_type.name_hi,
            "pricing_unit": booking.service_type.pricing_unit,
            "base_rate": str(booking.service_type.base_rate),
        },
        "group_id": booking.group_id,
        "parent_id": booking.parent_id,
        "crop": booking.crop,
        "window_start": booking.window_start.isoformat(),
        "window_end": booking.window_end.isoformat(),
        "est_acres": str(booking.est_acres) if booking.est_acres is not None else None,
        "est_hours": str(booking.est_hours) if booking.est_hours is not None else None,
        "source": booking.source,
        "priority_tier": booking.priority_tier,
        "status": booking.status,
        "queue_ts": booking.queue_ts.isoformat(),
        "estimated_start": booking.estimated_start.isoformat() if booking.estimated_start else None,
        "notes": booking.notes,
        "version": booking.version,
        "created_at": booking.created_at.isoformat(),
    }


def _assignment_data(assignment: Assignment) -> dict:
    return {
        "id": assignment.pk,
        "booking_id": assignment.booking_id,
        "token_no": assignment.booking.token_no,
        "status": assignment.status,
        "machine": (
            {"id": assignment.machine.pk, "asset_code": assignment.machine.asset_code}
            if assignment.machine
            else None
        ),
        "implement": (
            {"id": assignment.implement.pk, "asset_code": assignment.implement.asset_code}
            if assignment.implement
            else None
        ),
        "operator": (
            {"id": assignment.operator.pk, "name": assignment.operator.name}
            if assignment.operator
            else None
        ),
        "work_start": assignment.work_period.lower.isoformat(),
        "work_end": assignment.work_period.upper.isoformat(),
        "blocked_start": assignment.blocked_period.lower.isoformat(),
        "blocked_end": assignment.blocked_period.upper.isoformat(),
        "cancel_reason": assignment.cancel_reason,
    }


def assignment_payload(assignment: Assignment | None) -> dict | None:
    if assignment is None:
        return None
    return _assignment_data(assignment)


def booking_result_payload(result: dict) -> dict:
    return {
        "booking": booking_summary(result["booking"]),
        "status": result["status"],
        "assignment": assignment_payload(result.get("assignment")),
        "queue_position": result.get("queue_position"),
        "estimated_start": result.get("estimated_start"),
        "message_preview": result.get("message_preview"),
    }


def priority_override_payload(override: PriorityOverride) -> dict:
    return {
        "id": override.pk,
        "booking_id": override.booking_id,
        "token_no": override.booking.token_no,
        "from_tier": override.from_tier,
        "to_tier": override.to_tier,
        "reason": override.reason,
        "approved_by": override.approved_by.name if override.approved_by else None,
        "at": override.at.isoformat(),
    }
