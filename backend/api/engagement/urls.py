"""Notification URLs."""

from django.urls import path

from engagement.views import (
    ComplaintDetailView,
    ComplaintListCreateView,
    DeviceTokenView,
    MarkAllReadView,
    MarkReadView,
    NotificationListView,
    UnreadCountView,
)

urlpatterns = [
    path("notifications/", NotificationListView.as_view(), name="notification-list"),
    path(
        "notifications/unread-count/",
        UnreadCountView.as_view(),
        name="notification-unread-count",
    ),
    path(
        "notifications/read-all/",
        MarkAllReadView.as_view(),
        name="notification-read-all",
    ),
    path("notifications/devices/", DeviceTokenView.as_view(), name="notification-devices"),
    path(
        "notifications/<uuid:public_id>/read/",
        MarkReadView.as_view(),
        name="notification-read",
    ),
    # Complaints (every role files their own; an admin sees them all)
    path("complaints/", ComplaintListCreateView.as_view(), name="complaint-list-create"),
    path(
        "complaints/<uuid:public_id>/",
        ComplaintDetailView.as_view(),
        name="complaint-detail",
    ),
]
