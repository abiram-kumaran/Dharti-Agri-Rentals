"""Farmer / village / unit / group serializers (shape validation layer)."""

from __future__ import annotations

from apps.catalog.models import GroupRate
from apps.farmers.models import Farmer, FarmerGroup, Field, FromUnit, Village
from rest_framework import serializers

PHONE_ERROR = "Enter a valid 10-digit mobile number."


class VillageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Village
        fields = ["id", "name", "district", "lat", "lng", "bigha_acres"]


class VillageBighaSerializer(serializers.Serializer):
    bigha_acres = serializers.DecimalField(max_digits=8, decimal_places=4, allow_null=True)


class UnitConvertQuerySerializer(serializers.Serializer):
    district = serializers.CharField(required=False, allow_blank=True)
    village = serializers.IntegerField(required=False, allow_null=True)
    value = serializers.DecimalField(max_digits=10, decimal_places=4)
    unit = serializers.ChoiceField(choices=FromUnit.choices)


class FieldSerializer(serializers.ModelSerializer):
    village = VillageSerializer(read_only=True)

    class Meta:
        model = Field
        fields = [
            "id",
            "farmer",
            "village",
            "label",
            "area_acres",
            "entered_value",
            "entered_unit",
            "factor_used",
            "lat",
            "lng",
            "created_at",
        ]
        read_only_fields = fields


class FieldCreateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=64)
    value = serializers.DecimalField(max_digits=10, decimal_places=4)
    unit = serializers.ChoiceField(choices=FromUnit.choices)
    village_id = serializers.IntegerField(required=False, allow_null=True)
    lat = serializers.FloatField(required=False, allow_null=True)
    lng = serializers.FloatField(required=False, allow_null=True)


class FarmerSerializer(serializers.ModelSerializer):
    village = VillageSerializer(read_only=True)
    field_count = serializers.IntegerField(read_only=True, required=False)
    fields = FieldSerializer(many=True, read_only=True)

    class Meta:
        model = Farmer
        fields = [
            "id",
            "name",
            "phone",
            "village",
            "language",
            "created_at",
            "field_count",
            "fields",
        ]
        read_only_fields = fields


class FarmerListSerializer(serializers.ModelSerializer):
    village = VillageSerializer(read_only=True)
    field_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Farmer
        fields = ["id", "name", "phone", "village", "language", "created_at", "field_count"]
        read_only_fields = fields


class FarmerCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    phone = serializers.RegexField(
        regex=r"^[6-9][0-9]{9}$", error_messages={"invalid": PHONE_ERROR}
    )
    village_id = serializers.IntegerField()
    language = serializers.CharField(max_length=8, required=False, default="hi")


class FarmerUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    village_id = serializers.IntegerField(required=False)
    language = serializers.CharField(max_length=8, required=False)


class GroupRateSerializer(serializers.ModelSerializer):
    service_type = serializers.CharField(source="service_type.code", read_only=True)

    class Meta:
        model = GroupRate
        fields = ["id", "group", "service_type", "rate", "valid_from", "valid_to"]
        read_only_fields = fields


class GroupRateInputSerializer(serializers.Serializer):
    service_type = serializers.CharField()
    rate = serializers.DecimalField(max_digits=12, decimal_places=2)
    valid_from = serializers.DateField(required=False)
    valid_to = serializers.DateField(required=False, allow_null=True)


class GroupRatesPutSerializer(serializers.Serializer):
    rates = GroupRateInputSerializer(many=True)


class FarmerGroupSerializer(serializers.ModelSerializer):
    leader_name = serializers.CharField(source="leader.name", read_only=True, default=None)
    village_name = serializers.CharField(source="village.name", read_only=True, default=None)
    member_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = FarmerGroup
        fields = ["id", "name", "leader", "leader_name", "village", "village_name", "member_count"]
        read_only_fields = ["id", "leader_name", "village_name", "member_count"]


class GroupCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    leader_id = serializers.IntegerField(required=False, allow_null=True)
    village_id = serializers.IntegerField(required=False, allow_null=True)


class GroupMemberAddSerializer(serializers.Serializer):
    farmer_id = serializers.IntegerField()


class StatementEntrySerializer(serializers.Serializer):
    id = serializers.IntegerField()
    account = serializers.CharField()
    entry_type = serializers.CharField()
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    ref_type = serializers.CharField()
    ref_id = serializers.CharField()
    created_at = serializers.DateTimeField()
    created_by_name = serializers.SerializerMethodField()

    def get_created_by_name(self, obj) -> str | None:
        return obj.created_by.name if obj.created_by else None
