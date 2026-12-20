from apps.operations.api.views import (
    AreaDisputesListView,
    AreaLedgerOverviewView,
    FuelLogListCreateView,
    JobConfirmView,
    JobDetailView,
    JobDisputeView,
    JobFinishView,
    JobFuelView,
    JobIdleView,
    JobListView,
    JobRequestOTPView,
    JobResolveView,
    JobStartView,
    OperatorMeAssignmentsView,
)
from django.urls import path

urlpatterns = [
    path("operators/me/assignments", OperatorMeAssignmentsView.as_view(), name="me-assignments"),
    path("jobs", JobListView.as_view(), name="jobs"),
    path("jobs/start", JobStartView.as_view(), name="job-start"),
    path("jobs/<int:pk>", JobDetailView.as_view(), name="job-detail"),
    path("jobs/<int:pk>/idle", JobIdleView.as_view(), name="job-idle"),
    path("jobs/<int:pk>/fuel", JobFuelView.as_view(), name="job-fuel"),
    path("jobs/<int:pk>/finish", JobFinishView.as_view(), name="job-finish"),
    path("jobs/<int:pk>/request-otp", JobRequestOTPView.as_view(), name="job-request-otp"),
    path("jobs/<int:pk>/confirm", JobConfirmView.as_view(), name="job-confirm"),
    path("jobs/<int:pk>/dispute", JobDisputeView.as_view(), name="job-dispute"),
    path("jobs/<int:pk>/resolve", JobResolveView.as_view(), name="job-resolve"),
    path("fuel-logs", FuelLogListCreateView.as_view(), name="fuel-logs"),
    path("area-ledger/disputes", AreaDisputesListView.as_view(), name="area-ledger-disputes"),
    path("area-ledger/overview", AreaLedgerOverviewView.as_view(), name="area-ledger-overview"),
]
