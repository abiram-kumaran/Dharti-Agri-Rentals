"""Request validation serializers for reporting query strings."""

from __future__ import annotations

from rest_framework import serializers


class ReportQuerySerializer(serializers.Serializer):
    range = serializers.ChoiceField(choices=["today", "week", "season"], required=False)
    format = serializers.ChoiceField(choices=["csv"], required=False, default="csv")
    metric = serializers.CharField(required=False)
    kind = serializers.CharField(required=False)
