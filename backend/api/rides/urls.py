"""Ride URLs.

Student paths live under /rides/, driver paths under /driver/, so the role a
call belongs to is obvious from the URL.
"""

from django.urls import path

from rides.views import (
    CancelRideView,
    DriverAcceptRideView,
    DriverActiveRidesView,
    DriverAvailabilityView,
    DriverAvailableRidesView,
    DriverCompleteTripView,
    DriverLocationView,
    DriverMarkArrivedView,
    DriverMarkArrivingView,
    DriverRideRatingView,
    DriverSimulateLocationView,
    DriverStartTripView,
    DriverTripHistoryView,
    FareQuoteView,
    GuardianActiveRidesView,
    GuardianRideHistoryView,
    RideDetailView,
    RideRatingView,
    RideTrackView,
    StudentActiveRideView,
    StudentRideListCreateView,
)

urlpatterns = [
    # --- Student ---------------------------------------------------------
    path("rides/", StudentRideListCreateView.as_view(), name="ride-list-create"),
    path("rides/quote/", FareQuoteView.as_view(), name="ride-quote"),
    path("rides/active/", StudentActiveRideView.as_view(), name="ride-active"),
    # --- Driver: availability and dispatch -------------------------------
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
        "driver/rides/history/",
        DriverTripHistoryView.as_view(),
        name="driver-trip-history",
    ),
    path(
        "driver/requests/<uuid:public_id>/accept/",
        DriverAcceptRideView.as_view(),
        name="driver-accept-ride",
    ),
    # --- Driver: ride lifecycle ------------------------------------------
    path(
        "driver/rides/<uuid:public_id>/arriving/",
        DriverMarkArrivingView.as_view(),
        name="driver-mark-arriving",
    ),
    path(
        "driver/rides/<uuid:public_id>/arrived/",
        DriverMarkArrivedView.as_view(),
        name="driver-mark-arrived",
    ),
    path(
        "driver/rides/<uuid:public_id>/start/",
        DriverStartTripView.as_view(),
        name="driver-start-trip",
    ),
    path(
        "driver/rides/<uuid:public_id>/complete/",
        DriverCompleteTripView.as_view(),
        name="driver-complete-trip",
    ),
    path(
        "driver/rides/<uuid:public_id>/rating/",
        DriverRideRatingView.as_view(),
        name="driver-ride-rating",
    ),
    # --- Driver: location reporting --------------------------------------
    path(
        "driver/rides/<uuid:public_id>/location/",
        DriverLocationView.as_view(),
        name="driver-report-location",
    ),
    path(
        "driver/rides/<uuid:public_id>/location/simulate/",
        DriverSimulateLocationView.as_view(),
        name="driver-simulate-location",
    ),
    # --- Guardian (read-only) --------------------------------------------
    path(
        "guardian/rides/active/",
        GuardianActiveRidesView.as_view(),
        name="guardian-active-rides",
    ),
    path(
        "guardian/students/<uuid:student_public_id>/rides/",
        GuardianRideHistoryView.as_view(),
        name="guardian-student-rides",
    ),
    # --- Shared: must come after the more specific /rides/ paths above ---
    path("rides/<uuid:public_id>/cancel/", CancelRideView.as_view(), name="ride-cancel"),
    path("rides/<uuid:public_id>/track/", RideTrackView.as_view(), name="ride-track"),
    path("rides/<uuid:public_id>/rating/", RideRatingView.as_view(), name="ride-rating"),
    path("rides/<uuid:public_id>/", RideDetailView.as_view(), name="ride-detail"),
]
