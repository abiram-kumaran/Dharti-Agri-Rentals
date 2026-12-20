from apps.notifications.api.views import (
    MechanicNotificationAckView,
    MechanicNotificationsView,
    OutboxListView,
    OutboxMarkSentView,
    OutboxRetryView,
)
from django.urls import path

urlpatterns = [
    path("outbox", OutboxListView.as_view(), name="outbox"),
    path("outbox/<int:pk>/mark-sent", OutboxMarkSentView.as_view(), name="outbox-mark-sent"),
    path("outbox/<int:pk>/retry", OutboxRetryView.as_view(), name="outbox-retry"),
    path("notifications/me", MechanicNotificationsView.as_view(), name="mechanic-notifications"),
    path(
        "notifications/me/<int:pk>/ack",
        MechanicNotificationAckView.as_view(),
        name="mechanic-notification-ack",
    ),
]
