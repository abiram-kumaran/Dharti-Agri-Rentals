"""Billing API views: invoices, payments, receivables, reminders, operator pay."""

from __future__ import annotations

import re

from apps.billing import selectors, services
from apps.billing.api.serializers import (
    MarkOperatorPaidSerializer,
    PaymentCreateSerializer,
    SendReminderSerializer,
    invoice_payload,
    operator_pay_payload,
    payment_payload,
    receivables_payload,
    reminder_payload,
)
from apps.billing.models import Invoice
from apps.catalog.models import Operator
from apps.common.errors import Forbidden, NotFound, ValidationFailed
from apps.common.pagination import DefaultPagination
from apps.common.permissions import HasRole
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

Staff = [IsAuthenticated, HasRole("OWNER", "MANAGER")]
InvoiceRoles = [IsAuthenticated, HasRole("OWNER", "MANAGER", "FARMER")]
PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _role(user) -> str | None:
    return getattr(user, "role", None)


def _get_invoice_or_404(pk) -> Invoice:
    invoice = selectors.get_invoice(pk)
    if invoice is None:
        raise NotFound("Invoice not found.")
    return invoice


def _ensure_invoice_access(user, invoice: Invoice) -> None:
    if _role(user) in {"OWNER", "MANAGER"}:
        return
    if _role(user) == "FARMER" and invoice.farmer.user_id == user.pk:
        return
    raise Forbidden("You can only view your own invoices.")


def _operator_or_404(pk) -> Operator:
    operator = Operator.objects.select_related("user").filter(pk=pk).first()
    if operator is None:
        raise NotFound("Operator not found.")
    return operator


def _validate_period(period: str | None) -> str:
    from django.utils import timezone

    value = (period or "").strip() or timezone.localdate().strftime("%Y-%m")
    if not PERIOD_RE.match(value):
        raise ValidationFailed(fields={"period": ["Use YYYY-MM format."]})
    return value


class InvoiceListView(APIView):
    permission_classes = InvoiceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        params = request.query_params
        status = params.get("status")
        if status and status not in Invoice.Status.values:
            raise ValidationFailed(fields={"status": ["Invalid invoice status."]})
        farmer = None
        farmer_id = None
        if _role(request.user) == "FARMER":
            farmer = getattr(request.user, "farmer_profile", None)
            if farmer is None:
                return Response({"count": 0, "next": None, "previous": None, "results": []})
        elif params.get("farmer_id"):
            try:
                farmer_id = int(params["farmer_id"])
            except ValueError:
                raise ValidationFailed(fields={"farmer_id": ["Enter a whole number."]}) from None
        overdue = str(params.get("overdue", "")).lower() in {"true", "1", "yes"}
        qs = selectors.list_invoices(
            status=status, farmer=farmer, farmer_id=farmer_id, overdue=overdue
        )
        paginator = DefaultPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([invoice_payload(inv) for inv in page])


class InvoiceDetailView(APIView):
    permission_classes = InvoiceRoles

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        invoice = _get_invoice_or_404(pk)
        _ensure_invoice_access(request.user, invoice)
        return Response(invoice_payload(invoice))


class PaymentCreateView(APIView):
    permission_classes = Staff

    @extend_schema(request=PaymentCreateSerializer, responses={201: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        invoice_id = data.pop("invoice_id")
        payment = services.record_payment(invoice=invoice_id, actor=request.user, **data)
        invoice = selectors.get_invoice(payment.invoice_id)
        return Response(
            {
                "payment": payment_payload(payment),
                "invoice": invoice_payload(invoice, with_lines=False),
            },
            status=201,
        )


class ReceivablesView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request):
        group_by = request.query_params.get("group_by") or "village"
        if group_by not in {"village", "farmer"}:
            raise ValidationFailed(
                fields={"group_by": ["Use group_by=village or group_by=farmer."]}
            )
        return Response(receivables_payload(selectors.receivables(group_by=group_by)))


class SendReminderView(APIView):
    permission_classes = Staff

    @extend_schema(request=SendReminderSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        invoice = _get_invoice_or_404(pk)
        serializer = SendReminderSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        result = services.send_invoice_reminder(
            invoice, level=serializer.validated_data.get("level"), actor=request.user
        )
        inv = selectors.get_invoice(result["invoice"].pk)
        outbox = result["outbox"]
        return Response(
            {
                "invoice": invoice_payload(inv, with_lines=False),
                "reminder": reminder_payload(result["reminder"]),
                "outbox": {
                    "message_id": outbox.pk,
                    "phone": outbox.phone,
                    "template_code": outbox.template_code,
                    "rendered_text": outbox.rendered_text,
                    "status": outbox.status,
                },
                "created": result["created"],
            }
        )


class OperatorPayView(APIView):
    permission_classes = Staff

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request, pk):
        operator = _operator_or_404(pk)
        period = _validate_period(request.query_params.get("period"))
        summary = selectors.operator_pay(operator, period)
        payload = operator_pay_payload(summary)
        payload["periods"] = selectors.operator_pay_periods(operator)
        return Response(payload)


class OperatorPayMarkPaidView(APIView):
    permission_classes = [IsAuthenticated, HasRole("OWNER")]

    @extend_schema(request=MarkOperatorPaidSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request, pk):
        operator = _operator_or_404(pk)
        serializer = MarkOperatorPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        period = serializer.validated_data["period"]
        result = services.mark_operator_paid(operator, period, actor=request.user)
        summary = selectors.operator_pay(operator, period)
        payload = operator_pay_payload(summary)
        payload["periods"] = selectors.operator_pay_periods(operator)
        payload["paid"] = {
            "paid_count": result["paid_count"],
            "paid_on": result["paid_on"].isoformat(),
        }
        return Response(payload)
