from django.urls import path

from apps.planning.api.views import (
    BatchingSuggestionsView,
    CapacityPlanView,
    OperationWindowDetailView,
    OperationWindowListView,
    ReplanApplyView,
    ReplanProposalListView,
    ReplanProposeView,
)

urlpatterns = [
    path("planning/capacity", CapacityPlanView.as_view(), name="planning-capacity"),
    path("planning/batching", BatchingSuggestionsView.as_view(), name="planning-batching"),
    path(
        "planning/operation-windows",
        OperationWindowListView.as_view(),
        name="planning-operation-windows",
    ),
    path(
        "planning/operation-windows/<int:pk>",
        OperationWindowDetailView.as_view(),
        name="planning-operation-window-detail",
    ),
    path("planning/replan/propose", ReplanProposeView.as_view(), name="planning-replan-propose"),
    path(
        "planning/replan/proposals",
        ReplanProposalListView.as_view(),
        name="planning-replan-proposals",
    ),
    path(
        "planning/replan/proposals/<int:pk>/apply",
        ReplanApplyView.as_view(),
        name="planning-replan-apply",
    ),
]
