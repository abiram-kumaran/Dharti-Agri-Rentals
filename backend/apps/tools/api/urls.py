from apps.tools.api.views import (
    OverdueBoardView,
    ToolCheckoutCreateView,
    ToolCheckoutListView,
    ToolCheckoutReturnView,
    ToolListView,
)
from django.urls import path

urlpatterns = [
    path("tools", ToolListView.as_view(), name="tools"),
    path("tools/<int:pk>/checkout", ToolCheckoutCreateView.as_view(), name="tool-checkout"),
    path(
        "tool-checkouts",
        ToolCheckoutListView.as_view(),
        name="tool-checkouts",
    ),
    path(
        "tool-checkouts/overdue",
        OverdueBoardView.as_view(),
        name="tool-checkouts-overdue",
    ),
    path(
        "tool-checkouts/<int:pk>/return",
        ToolCheckoutReturnView.as_view(),
        name="tool-checkout-return",
    ),
]
