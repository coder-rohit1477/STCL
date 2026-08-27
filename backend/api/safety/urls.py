"""SOS URLs."""

from django.urls import path

from safety.views import (
    AdminOpenSOSView,
    EmergencyContactDetailView,
    EmergencyContactListCreateView,
    RaiseSOSView,
    SOSAcknowledgeView,
    SOSDetailView,
    SOSListView,
    SOSResolveView,
)

urlpatterns = [
    # Emergency contacts (student)
    path(
        "sos/contacts/",
        EmergencyContactListCreateView.as_view(),
        name="sos-contacts",
    ),
    path(
        "sos/contacts/<uuid:public_id>/",
        EmergencyContactDetailView.as_view(),
        name="sos-contact-detail",
    ),
    # Alerts — the trigger path is first so it cannot be shadowed.
    path("sos/", SOSListView.as_view(), name="sos-list"),
    path("sos/trigger/", RaiseSOSView.as_view(), name="sos-trigger"),
    # Admin queue
    path("admin/sos/", AdminOpenSOSView.as_view(), name="admin-sos-open"),
    # Per-alert actions
    path("sos/<uuid:public_id>/", SOSDetailView.as_view(), name="sos-detail"),
    path(
        "sos/<uuid:public_id>/acknowledge/",
        SOSAcknowledgeView.as_view(),
        name="sos-acknowledge",
    ),
    path(
        "sos/<uuid:public_id>/resolve/",
        SOSResolveView.as_view(),
        name="sos-resolve",
    ),
]
