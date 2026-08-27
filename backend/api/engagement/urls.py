"""Notification URLs."""

from django.urls import path

from engagement.views import (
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
]
