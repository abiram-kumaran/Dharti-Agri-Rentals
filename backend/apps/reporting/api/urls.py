from apps.reporting.api.views import (
    AlertsReportView,
    DashboardView,
    DuesReportView,
    ExportReportView,
    FuelAnomaliesReportView,
    MachinesReportView,
    OdooContactsExportView,
    OdooInvoicesExportView,
)
from django.urls import path

urlpatterns = [
    path("reports/dashboard", DashboardView.as_view(), name="report-dashboard"),
    path("reports/machines", MachinesReportView.as_view(), name="report-machines"),
    path("reports/dues", DuesReportView.as_view(), name="report-dues"),
    path("reports/export", ExportReportView.as_view(), name="report-export"),
    path("reports/fuel-anomalies", FuelAnomaliesReportView.as_view(), name="report-fuel-anomalies"),
    path("reports/alerts", AlertsReportView.as_view(), name="report-alerts"),
    path("export/odoo/contacts", OdooContactsExportView.as_view(), name="odoo-export-contacts"),
    path("export/odoo/invoices", OdooInvoicesExportView.as_view(), name="odoo-export-invoices"),
]
