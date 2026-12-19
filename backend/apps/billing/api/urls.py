from apps.billing.api.views import (
    InvoiceDetailView,
    InvoiceListView,
    OperatorPayMarkPaidView,
    OperatorPayView,
    PaymentCreateView,
    ReceivablesView,
    SendReminderView,
)
from django.urls import path

urlpatterns = [
    path("invoices", InvoiceListView.as_view(), name="invoices"),
    path("invoices/<int:pk>", InvoiceDetailView.as_view(), name="invoice-detail"),
    path("invoices/<int:pk>/send-reminder", SendReminderView.as_view(), name="invoice-reminder"),
    path("payments", PaymentCreateView.as_view(), name="payments"),
    path("receivables", ReceivablesView.as_view(), name="receivables"),
    path("operators/<int:pk>/pay", OperatorPayView.as_view(), name="operator-pay"),
    path(
        "operators/<int:pk>/pay/mark-paid",
        OperatorPayMarkPaidView.as_view(),
        name="operator-pay-mark-paid",
    ),
]
