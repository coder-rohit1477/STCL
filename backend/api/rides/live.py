"""Live tracking: who may watch a ride, what they see, and telling watchers
that it changed.

One module serves both ways of watching: `GET /rides/<id>/track/` (polling)
and the `/rides/<id>/track/live/` WebSocket (push). Both call `authorize`
and `snapshot` here, so the access rule and the payload cannot drift apart.

Push carries no data of its own. A write announces only "ride X changed";
every subscriber then rebuilds its snapshot from the database, through the
same access check. Persisted pings stay the single source of truth, and a
guardian whose live-location permission is revoked mid-ride stops receiving
locations at the next change rather than at the next reconnect.
"""

from __future__ import annotations

from rest_framework.exceptions import NotFound, PermissionDenied

from accounts import services as accounts_services
from core import domain
from rides import maps, services, tracking
from rides.broadcast import CHANGED, group_for  # noqa: F401 — re-exported for the consumer
from rides.models import Ride
from rides.serializers import LocationPingSerializer, RideTrackSerializer

# ----------------------------------------------------------------- access


def authorize(user, ride: Ride) -> None:
    """Allow the ride's student, its driver, or an authorised guardian with
    live-location permission. Raise otherwise.

    Someone with no relation to the ride gets NotFound, not PermissionDenied,
    so the answer does not reveal that the ride exists. A guardian who is
    linked but may not see live location gets PermissionDenied: they know the
    ride exists, and are told why they cannot watch it.
    """
    if user.is_student:
        student = getattr(user, "student_profile", None)
        if student is None or ride.student_id != student.pk:
            raise NotFound("No such ride.")
    elif user.is_guardian:
        link = accounts_services.link_between(user, ride.student_id)
        if link is None:
            raise NotFound("No such ride.")
        if not link.can_view_live_location:
            raise PermissionDenied("You are not permitted to see this student's live location.")
    elif user.is_driver:
        driver = getattr(user, "driver_profile", None)
        if driver is None or ride.driver_id != driver.pk:
            raise NotFound("No such ride.")
    else:
        raise NotFound("No such ride.")


# --------------------------------------------------------------- snapshot


def snapshot(ride: Ride) -> dict:
    """Current state plus the driver's location, as `RideTrackSerializer` data."""
    latest = services.latest_location(ride)
    trail = services.location_trail(ride)
    leg = tracking.leg_for_state(ride.state)
    steps = services.simulated_steps_on_current_leg(ride)

    remaining = None
    if latest is not None and leg is not None:
        _, leg_end = tracking.leg_endpoints(ride)
        remaining = tracking.distance_km((latest.latitude, latest.longitude), leg_end)

    payload = {
        "ride_id": ride.public_id,
        "state": ride.state,
        "state_label": dict(domain.RIDE_STATE_CHOICES).get(ride.state, ride.state),
        "has_arrived": ride.has_arrived,
        "is_trackable": ride.is_trackable,
        "leg": leg,
        "leg_progress": tracking.leg_progress(ride, steps),
        "latest": LocationPingSerializer(latest).data if latest else None,
        "trail": LocationPingSerializer(trail, many=True).data,
        "distance_remaining_km": remaining,
        # Phase 4: drawable geometry and an estimate, from the same pings.
        "eta_minutes": maps.eta_minutes(remaining),
        "eta_basis": "ESTIMATE_FIXED_SPEED",
        "route_distance_km": maps.route_distance_km(ride),
        "map": maps.build_map(ride, latest, trail),
        "updated_at": ride.updated_at,
    }
    return RideTrackSerializer(payload).data


def load_ride(public_id) -> Ride:
    ride = Ride.objects.select_related("student", "driver").filter(public_id=public_id).first()
    if ride is None:
        raise NotFound("No such ride.")
    return ride
