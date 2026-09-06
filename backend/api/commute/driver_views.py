"""The driver's read-only view of their own cab, roster, route and standing.

Four endpoints, all `GET`, all scoped to the caller. **None takes an
identifier**, in the path or in a query string — every one is a view of the
driver making the request, so there is no object reference to tamper with.

`IsVerifiedDriver` is deliberately *not* used here. An unverified driver still
needs to see their own profile and standing; verification gates *acting on
rides*, which is where that permission already sits.

Nothing here computes. Occupancy is reported as the roster records it, and the
route total comes from `commute.clustering.route_distance_km` over persisted leg
distances — `core/geo.py` remains the only place a distance is measured.
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from commute.driver_serializers import (
    DriverCabSerializer,
    DriverClusterSerializer,
    DriverFeedbackSerializer,
    DriverPerformanceSummarySerializer,
    DriverRosterEntrySerializer,
    DriverRouteStopSerializer,
    DriverSelfSerializer,
)
from commute.models import CabAssignment, StudentAssignment
from core.permissions import IsDriver
from engagement import ratings as rating_service


def _driver_profile(request):
    """The caller's driver profile.

    Mirrors `rides.views._driver_profile`: an account carrying the DRIVER role
    with no profile attached is a broken account, not a server error.
    """
    profile = getattr(request.user, "driver_profile", None)
    if profile is None:
        raise PermissionDenied("No driver profile is attached to this account.")
    return profile


def _active_cab(driver) -> CabAssignment | None:
    """The cab this driver currently runs, or None.

    Built from the driver, so no parameter a caller supplies could widen it to
    somebody else's cab.
    """
    return (
        CabAssignment.objects.filter(driver=driver, is_active=True)
        .select_related("cluster", "vehicle")
        .first()
    )


def _seats(cab: CabAssignment):
    """The students on a cab, in the order they are collected."""
    return (
        StudentAssignment.objects.filter(cab_assignment=cab, is_active=True)
        .select_related("student", "student__user")
        .order_by("pickup_sequence")
    )


class DriverDashboardView(APIView):
    """The driver's overview: who they are, what they drive, how they are doing.

    Returns `cab: null` with a **200** when the driver has no cab. Not being
    assigned yet is a state of the world, not a failed request.
    """

    permission_classes = [IsDriver]

    @extend_schema(summary="My cab, standing and status")
    def get(self, request):
        driver = _driver_profile(request)
        cab = _active_cab(driver)
        return Response(
            {
                "driver": DriverSelfSerializer(driver).data,
                "cab": DriverCabSerializer(cab).data if cab else None,
                "performance": DriverPerformanceSummarySerializer(driver).data,
            }
        )


class DriverRosterView(APIView):
    """The students on this driver's cab.

    Name, university id, and what the run needs. No phone, no coordinates, and
    nothing financial — see `driver_serializers` for why each is absent.
    """

    permission_classes = [IsDriver]

    @extend_schema(summary="The students on my cab")
    def get(self, request):
        driver = _driver_profile(request)
        cab = _active_cab(driver)
        if cab is None:
            return Response([])
        return Response(DriverRosterEntrySerializer(_seats(cab), many=True).data)


class DriverRouteView(APIView):
    """The morning run: which stops, in which order, and how far.

    `total_route_km` is summed from the leg distances Phase D persisted. No
    distance is measured here.
    """

    permission_classes = [IsDriver]

    @extend_schema(summary="My pickup route")
    def get(self, request):
        from commute import clustering

        driver = _driver_profile(request)
        cab = _active_cab(driver)
        if cab is None:
            return Response(
                {"cab": None, "cluster": None, "total_route_km": None, "stops": []}
            )

        seats = list(_seats(cab))
        total = clustering.route_distance_km(
            [_Leg(seat.leg_distance_km) for seat in seats]
        )
        return Response(
            {
                "cab": {
                    "label": cab.label,
                    "occupied_seats": cab.occupied_seats,
                    "seat_capacity": cab.seat_capacity,
                },
                "cluster": DriverClusterSerializer(cab.cluster).data,
                "total_route_km": str(total),
                "stops": DriverRouteStopSerializer(seats, many=True).data,
            }
        )


class _Leg:
    """Adapts a stored seat to what `clustering.route_distance_km` sums.

    The helper takes anything carrying `leg_distance_km`, so reusing it costs
    one adapter and keeps route arithmetic in the module that owns it rather
    than growing a second copy here.
    """

    __slots__ = ("leg_distance_km",)

    def __init__(self, leg_distance_km):
        self.leg_distance_km = leg_distance_km


class DriverPerformanceView(APIView):
    """Ratings, broken down, with feedback the driver cannot trace to a student.

    `average_rating` and each category stay null until somebody rates that
    aspect — unrated is not badly rated.
    """

    permission_classes = [IsDriver]

    @extend_schema(summary="My rating and performance")
    def get(self, request):
        driver = _driver_profile(request)
        return Response(
            {
                "average_rating": (
                    str(driver.average_rating) if driver.average_rating is not None else None
                ),
                "ratings_count": driver.ratings_count,
                "performance_points": driver.performance_points,
                "completed_rides_count": driver.completed_rides_count,
                "categories": {
                    "punctuality": _decimal(driver.punctuality_avg),
                    "behaviour": _decimal(driver.behaviour_avg),
                    "safety": _decimal(driver.safety_avg),
                    "driving_quality": _decimal(driver.driving_avg),
                },
                "score_distribution": rating_service.score_distribution(driver),
                "recent_comments": DriverFeedbackSerializer(
                    rating_service.recent_comments(driver), many=True
                ).data,
            }
        )


def _decimal(value) -> str | None:
    return str(value) if value is not None else None
