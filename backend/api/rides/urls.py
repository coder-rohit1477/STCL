"""Ride URLs.

Student paths live under /rides/, driver paths under /driver/, so the role a
call belongs to is obvious from the URL.
"""

from django.urls import path

from rides.views import (
    DriverAcceptRideView,
    DriverActiveRidesView,
    DriverAvailabilityView,
    DriverAvailableRidesView,
    FareQuoteView,
    RideDetailView,
    StudentActiveRideView,
    StudentRideListCreateView,
)

urlpatterns = [
    # Student
    path("rides/", StudentRideListCreateView.as_view(), name="ride-list-create"),
    path("rides/quote/", FareQuoteView.as_view(), name="ride-quote"),
    path("rides/active/", StudentActiveRideView.as_view(), name="ride-active"),
    # Driver
    path(
        "driver/availability/",
        DriverAvailabilityView.as_view(),
        name="driver-availability",
    ),
    path(
        "driver/requests/",
        DriverAvailableRidesView.as_view(),
        name="driver-requests",
    ),
    path(
        "driver/rides/active/",
        DriverActiveRidesView.as_view(),
        name="driver-active-rides",
    ),
    path(
        "driver/requests/<uuid:public_id>/accept/",
        DriverAcceptRideView.as_view(),
        name="driver-accept-ride",
    ),
    # Shared — must come after the more specific /rides/ paths above.
    path("rides/<uuid:public_id>/", RideDetailView.as_view(), name="ride-detail"),
]
