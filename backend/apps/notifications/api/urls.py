from apps.notifications.api.views import OutboxListView, OutboxMarkSentView, OutboxRetryView
from django.urls import path

urlpatterns = [
    path("outbox", OutboxListView.as_view(), name="outbox"),
    path("outbox/<int:pk>/mark-sent", OutboxMarkSentView.as_view(), name="outbox-mark-sent"),
    path("outbox/<int:pk>/retry", OutboxRetryView.as_view(), name="outbox-retry"),
]
