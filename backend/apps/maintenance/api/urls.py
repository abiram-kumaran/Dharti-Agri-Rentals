from apps.maintenance.api.views import (
    BreakdownDetailView,
    BreakdownListCreateView,
    LoanListView,
    MaintenanceDueView,
    PartDetailView,
    PartListCreateView,
    PartLowStockView,
    PartUseView,
    ServiceRecordListCreateView,
    SubsidyClaimListCreateView,
)
from django.urls import path

urlpatterns = [
    path("maintenance/due", MaintenanceDueView.as_view(), name="maintenance-due"),
    path(
        "maintenance/service-records",
        ServiceRecordListCreateView.as_view(),
        name="service-records",
    ),
    path("breakdowns", BreakdownListCreateView.as_view(), name="breakdowns"),
    path("breakdowns/<int:pk>", BreakdownDetailView.as_view(), name="breakdown-detail"),
    path("parts", PartListCreateView.as_view(), name="parts"),
    path("parts/low-stock", PartLowStockView.as_view(), name="parts-low-stock"),
    path("parts/<int:pk>", PartDetailView.as_view(), name="part-detail"),
    path("parts/<int:pk>/use", PartUseView.as_view(), name="part-use"),
    path("subsidy-claims", SubsidyClaimListCreateView.as_view(), name="subsidy-claims"),
    path("loans", LoanListView.as_view(), name="loans"),
]
