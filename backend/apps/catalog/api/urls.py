from apps.catalog.api.views import (
    MachineDetailView,
    MachineListCreateView,
    OperatorDetailView,
    OperatorListCreateView,
    OperatorUnavailabilityView,
    ServiceTypeListView,
)
from django.urls import path

urlpatterns = [
    path("service-types", ServiceTypeListView.as_view(), name="service-types"),
    path("machines", MachineListCreateView.as_view(), name="machines"),
    path("machines/<int:pk>", MachineDetailView.as_view(), name="machine-detail"),
    path("operators", OperatorListCreateView.as_view(), name="operators"),
    path("operators/<int:pk>", OperatorDetailView.as_view(), name="operator-detail"),
    path(
        "operators/<int:pk>/unavailability",
        OperatorUnavailabilityView.as_view(),
        name="operator-unavailability",
    ),
]
