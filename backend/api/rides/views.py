"""Ride endpoints for the Phase 1 booking flow.

Authorization is enforced here and in `rides.services`, never in the client:
a student cannot accept a ride, a driver cannot book one, and neither can read a
ride they are not party to.
"""

from __future__ import annotations

from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.generics import ListAPIView
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts import services as accounts_services
from core import domain
from core.permissions import IsDriver, IsGuardian, IsStudent, IsVerifiedDriver
from engagement import ratings
from engagement.models import Rating
from engagement.rating_serializers import (
    RatingSerializer,
    RatingSubmitSerializer,
    StudentRatingSubmitSerializer,
)
from rides import maps, services, tracking
from rides.models import Ride
from rides.serializers import (
    CancelRideSerializer,
    DriverAvailabilitySerializer,
    DriverAvailabilityStateSerializer,
    DriverTripHistorySerializer,
    FareQuoteRequestSerializer,
    FareQuoteSerializer,
    LocationInputSerializer,
    LocationPingSerializer,
    RideCreateSerializer,
    RideRequestSerializer,
    RideSerializer,
    RideTrackSerializer,
    StudentRideHistorySerializer,
    quote_payload,
)


def _student_profile(request):
    profile = getattr(request.user, "student_profile", None)
    if profile is None:
        raise PermissionDenied("No student profile is attached to this account.")
    return profile


def _driver_profile(request):
    profile = getattr(request.user, "driver_profile", None)
    if profile is None:
        raise PermissionDenied("No driver profile is attached to this account.")
    return profile


def _guardian_link_for_ride(request, ride):
    """The caller's authorised guardian link to this ride's student, or None.

    Read-only access only. Guardians are excluded from every mutating endpoint by
    permission class (`IsStudent`, `IsDriver`, `IsVerifiedDriver`), so there is
    no path from here to a state change.
    """
    return accounts_services.link_between(request.user, ride.student_id)


# --------------------------------------------------------------- student


class FareQuoteView(APIView):
    """Preview the fixed fare for a trip before booking it."""

    permission_classes = [IsStudent]

    @extend_schema(
        request=FareQuoteRequestSerializer,
        responses={200: FareQuoteSerializer},
        summary="Quote the fare for a trip",
    )
    def post(self, request):
        serializer = FareQuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = quote_payload(
            serializer.validated_data["pickup_latitude"],
            serializer.validated_data["pickup_longitude"],
            serializer.validated_data["dropoff_latitude"],
            serializer.validated_data["dropoff_longitude"],
        )
        return Response(FareQuoteSerializer(payload).data)


class StudentRideListCreateView(APIView):
    """Create a ride, or list the calling student's ride history."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: StudentRideHistorySerializer(many=True)},
        summary="List my rides (newest first)",
    )
    def get(self, request):
        mine = Rating.objects.filter(ride=OuterRef("pk"), rated_by=request.user)
        rides = (
            Ride.objects.filter(student=_student_profile(request))
            .select_related("driver", "driver__user", "vehicle", "cancelled_by")
            .annotate(my_rating_score=Subquery(mine.values("score")[:1]))
            .order_by("-created_at")
        )
        return Response(StudentRideHistorySerializer(rides, many=True).data)

    @extend_schema(
        request=RideCreateSerializer,
        responses={201: RideSerializer},
        summary="Book a ride (NOW or SCHEDULED)",
    )
    def post(self, request):
        serializer = RideCreateSerializer(
            data=request.data, context={"student": _student_profile(request)}
        )
        serializer.is_valid(raise_exception=True)
        ride = serializer.save()
        return Response(
            RideSerializer(ride).data,
            status=status.HTTP_201_CREATED,
        )


class StudentActiveRideView(APIView):
    """The student's current in-flight ride, if any."""

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: RideSerializer},
        summary="My active ride",
    )
    def get(self, request):
        ride = (
            Ride.objects.filter(student=_student_profile(request))
            .exclude(state__in=domain.TERMINAL_RIDE_STATES)
            .select_related("driver", "driver__user", "vehicle")
            .order_by("-created_at")
            .first()
        )
        if ride is None:
            return Response({"detail": "No active ride."}, status=status.HTTP_404_NOT_FOUND)
        return Response(RideSerializer(ride).data)


# ---------------------------------------------------------------- driver


class DriverAvailabilityView(APIView):
    """Read or set the calling driver's ONLINE / OFFLINE availability."""

    permission_classes = [IsDriver]

    @staticmethod
    def _state(profile) -> dict:
        return {
            "availability": "ONLINE" if profile.is_online else "OFFLINE",
            "is_online": profile.is_online,
            "is_verified": profile.is_verified,
            "verification_state": profile.verification_state,
            "can_accept_rides": profile.can_accept_rides,
        }

    @extend_schema(
        responses={200: DriverAvailabilityStateSerializer},
        summary="My availability",
    )
    def get(self, request):
        profile = _driver_profile(request)
        return Response(DriverAvailabilityStateSerializer(self._state(profile)).data)

    @extend_schema(
        request=DriverAvailabilitySerializer,
        responses={200: DriverAvailabilityStateSerializer},
        summary="Go online or offline",
    )
    def post(self, request):
        serializer = DriverAvailabilitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = _driver_profile(request)
        going_online = serializer.validated_data["availability"] == "ONLINE"

        # An unverified driver must not be able to enter the dispatch pool.
        if going_online and not profile.is_verified:
            raise PermissionDenied(
                "Your documents are still pending admin verification, so you cannot go online yet."
            )

        profile.is_online = going_online
        profile.save(update_fields=["is_online", "updated_at"])
        return Response(DriverAvailabilityStateSerializer(self._state(profile)).data)


class DriverAvailableRidesView(ListAPIView):
    """Open ride requests a verified, online driver may accept."""

    permission_classes = [IsVerifiedDriver]
    serializer_class = RideRequestSerializer
    pagination_class = None

    @extend_schema(summary="List open ride requests")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        profile = _driver_profile(self.request)
        if not profile.is_online:
            # Not an error — an offline driver simply has no queue.
            return Ride.objects.none()
        return services.available_rides_for(profile)


class DriverActiveRidesView(ListAPIView):
    """Rides assigned to the calling driver that are still in flight."""

    permission_classes = [IsDriver]
    serializer_class = RideRequestSerializer
    pagination_class = None

    @extend_schema(summary="List my active rides")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        return services.active_rides_for(_driver_profile(self.request))


class DriverTripHistoryView(APIView):
    """The calling driver's finished trips, newest first, with their own
    rating of each student. Where a driver goes back to rate a passenger
    they did not rate on the finished-trip screen."""

    permission_classes = [IsDriver]

    @extend_schema(
        responses={200: DriverTripHistorySerializer(many=True)},
        summary="List my past trips (newest first, last 100)",
    )
    def get(self, request):
        trips = services.trip_history_for(_driver_profile(request), rater=request.user)
        return Response(DriverTripHistorySerializer(trips, many=True).data)


class DriverAcceptRideView(APIView):
    """Accept an open ride request: REQUESTED -> ACCEPTED."""

    permission_classes = [IsVerifiedDriver]

    @extend_schema(
        request=None,
        responses={200: RideRequestSerializer},
        summary="Accept a ride request",
    )
    def post(self, request, public_id):
        driver = _driver_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        accepted = services.accept_ride(ride_id=ride.pk, driver=driver)
        return Response(RideRequestSerializer(accepted).data)


# ------------------------------------------------------- shared detail view


class RideDetailView(APIView):
    """Retrieve one ride, scoped to the caller's relationship with it.

    * the owning **student** sees the full ride, including driver and vehicle
    * the assigned **driver** sees their copy
    * any **verified, online driver** may inspect a still-open request before
      deciding to accept it
    * an authorised **guardian** of the ride's student sees the student's view,
      read-only

    Anyone else gets 404 rather than 403 — a caller who is not party to a ride
    should not be able to confirm that it exists.
    """

    permission_classes = [IsStudent | IsDriver | IsGuardian]

    def get(self, request, public_id):
        ride = get_object_or_404(
            Ride.objects.select_related(
                "student", "student__user", "driver", "driver__user", "vehicle"
            ),
            public_id=public_id,
        )
        user = request.user

        if user.is_student:
            student = getattr(user, "student_profile", None)
            if student is None or ride.student_id != student.pk:
                raise NotFound("No such ride.")
            return Response(RideSerializer(ride).data)

        if user.is_guardian:
            if _guardian_link_for_ride(request, ride) is None:
                raise NotFound("No such ride.")
            # The student's shape: a guardian needs the driver and vehicle.
            return Response(RideSerializer(ride).data)

        driver = getattr(user, "driver_profile", None)
        if driver is None:
            raise NotFound("No such ride.")

        is_assigned = ride.driver_id == driver.pk
        is_open_request = ride.driver_id is None and ride.state == domain.RIDE_REQUESTED

        if is_assigned:
            return Response(RideRequestSerializer(ride).data)
        if is_open_request and driver.can_accept_rides:
            return Response(RideRequestSerializer(ride).data)
        raise NotFound("No such ride.")


class RideRatingView(APIView):
    """The student's rating of the driver who completed their ride.

    Lives here, beside `RideDetailView`, because the rule that matters most is a
    *ride* rule that already exists in this module: **this ride is the caller's,
    or it is a 404**. Re-implementing that in the engagement app would make a
    second copy of a security check, and a second copy is the one that drifts.

    The rules themselves are not here. `engagement.ratings` decides who may
    rate, when, and what it does to the driver's standing; this view resolves
    the ride, confirms ownership and delegates.

    `GET` returns **only the caller's own rating**. `Rating` is bidirectional —
    a driver rates the student too — so a query by ride alone would let a
    student read the driver's opinion of them.

    Rating a ride never moves it. No transition is called from here.
    """

    permission_classes = [IsStudent]

    @extend_schema(
        responses={200: RatingSerializer},
        summary="My rating of this ride, if I have left one",
    )
    def get(self, request, public_id):
        student = _student_profile(request)
        ride = ratings.rateable_ride(student=student, public_id=public_id)
        rating = ratings.rating_by(ride=ride, rater=request.user)
        return Response({"rating": RatingSerializer(rating).data if rating else None})

    @extend_schema(
        request=RatingSubmitSerializer,
        responses={201: RatingSerializer},
        summary="Rate the driver who completed this ride",
    )
    def post(self, request, public_id):
        student = _student_profile(request)
        payload = RatingSubmitSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data

        rating = ratings.submit_rating(
            student=student,
            rater=request.user,
            public_id=public_id,
            score=data["score"],
            comment=data.get("comment", ""),
            punctuality=data.get("punctuality"),
            behaviour=data.get("behaviour"),
            safety=data.get("safety"),
            driving_quality=data.get("driving_quality"),
        )
        return Response(RatingSerializer(rating).data, status=status.HTTP_201_CREATED)


class DriverRideRatingView(APIView):
    """The driver's rating of the student they carried.

    The mirror of `RideRatingView`: the ride is the caller's (they drove it)
    or it is a 404, `GET` returns only the caller's own rating, and the rules
    live in `engagement.ratings`. `IsDriver`, not `IsVerifiedDriver`: a driver
    whose verification lapses after the ride may still say how it went.
    """

    permission_classes = [IsDriver]

    @extend_schema(
        responses={200: RatingSerializer},
        summary="My rating of the student on this ride, if I have left one",
    )
    def get(self, request, public_id):
        driver = _driver_profile(request)
        ride = ratings.driven_ride(driver=driver, public_id=public_id)
        rating = ratings.rating_by(ride=ride, rater=request.user)
        return Response({"rating": RatingSerializer(rating).data if rating else None})

    @extend_schema(
        request=StudentRatingSubmitSerializer,
        responses={201: RatingSerializer},
        summary="Rate the student carried on this ride",
    )
    def post(self, request, public_id):
        driver = _driver_profile(request)
        payload = StudentRatingSubmitSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        rating = ratings.submit_student_rating(
            driver=driver,
            rater=request.user,
            public_id=public_id,
            score=data["score"],
            comment=data.get("comment", ""),
            punctuality=data.get("punctuality"),
            behaviour=data.get("behaviour"),
        )
        return Response(RatingSerializer(rating).data, status=status.HTTP_201_CREATED)


# ------------------------------------------------- Phase 2: ride lifecycle


class _DriverRideActionView(APIView):
    """Base for the driver's lifecycle actions on a ride assigned to them.

    Subclasses name a `service` callable. Ownership, state validity and
    concurrency are all enforced inside that service under a row lock, so this
    layer only resolves the ride and shapes the response.
    """

    permission_classes = [IsVerifiedDriver]
    service = None
    summary = ""

    @extend_schema(request=None, responses={200: RideRequestSerializer})
    def post(self, request, public_id):
        driver = _driver_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        updated = type(self).service(ride_id=ride.pk, driver=driver)
        return Response(RideRequestSerializer(updated).data)


class DriverMarkArrivingView(_DriverRideActionView):
    """ACCEPTED -> DRIVER_ARRIVING. The driver has set off."""

    service = staticmethod(services.mark_arriving)


class DriverMarkArrivedView(_DriverRideActionView):
    """Stamp `arrived_at`. State stays DRIVER_ARRIVING — see services.mark_arrived."""

    service = staticmethod(services.mark_arrived)


class DriverStartTripView(_DriverRideActionView):
    """DRIVER_ARRIVING -> IN_PROGRESS. The student is on board."""

    service = staticmethod(services.start_trip)


class DriverCompleteTripView(_DriverRideActionView):
    """IN_PROGRESS -> COMPLETED. The destination has been reached."""

    service = staticmethod(services.complete_trip)


class CancelRideView(APIView):
    """Cancel a ride, as either its student or its assigned driver.

    One endpoint for both roles: the rules differ (a driver cannot cancel an
    unassigned request, and nobody can cancel a trip already under way) and
    `services.cancel_ride` applies the right set for the caller.
    """

    permission_classes = [IsStudent | IsDriver]

    @extend_schema(
        request=CancelRideSerializer,
        responses={200: RideSerializer},
        summary="Cancel a ride",
    )
    def post(self, request, public_id):
        serializer = CancelRideSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ride = get_object_or_404(Ride, public_id=public_id)
        cancelled = services.cancel_ride(
            ride_id=ride.pk,
            actor=request.user,
            reason=serializer.validated_data["reason"],
        )
        # Each side reads the shape it is entitled to.
        if request.user.is_student:
            return Response(RideSerializer(cancelled).data)
        return Response(RideRequestSerializer(cancelled).data)


# ----------------------------------------------------- Phase 2: tracking


class DriverLocationView(APIView):
    """A driver device reporting its position for the assigned ride."""

    permission_classes = [IsVerifiedDriver]

    @extend_schema(
        request=LocationInputSerializer,
        responses={201: LocationPingSerializer},
        summary="Report driver location",
    )
    def post(self, request, public_id):
        serializer = LocationInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        driver = _driver_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)

        ping = services.record_location(
            ride_id=ride.pk,
            driver=driver,
            latitude=serializer.validated_data["latitude"],
            longitude=serializer.validated_data["longitude"],
            is_simulated=False,
        )
        return Response(LocationPingSerializer(ping).data, status=status.HTTP_201_CREATED)


class DriverSimulateLocationView(APIView):
    """Advance the controlled simulated location feed by one step.

    Exists so the prototype can demonstrate live tracking without a physical
    device driving around Jaipur. The point is computed server-side from the
    ride's route and persisted as a normal ping — the student app cannot tell a
    simulated sample from a real one, and no progression is invented on any
    client.
    """

    permission_classes = [IsVerifiedDriver]

    @extend_schema(
        request=None,
        responses={201: LocationPingSerializer},
        summary="Advance the simulated driver location",
    )
    def post(self, request, public_id):
        driver = _driver_profile(request)
        ride = get_object_or_404(Ride, public_id=public_id)
        ping = services.simulate_next_location(ride_id=ride.pk, driver=driver)
        return Response(LocationPingSerializer(ping).data, status=status.HTTP_201_CREATED)


class RideTrackView(APIView):
    """Live tracking for one ride: current state plus the driver's location.

    Polled by the student app while a ride is under way, and readable by the
    assigned driver. An authorised guardian may also read it, but only if the
    student left `can_view_live_location` on — revoking that permission takes
    live location away without breaking the rest of their access.

    This is the single source of truth for "where is my driver" — the answer
    always comes from persisted pings.
    """

    permission_classes = [IsStudent | IsDriver | IsGuardian]

    @extend_schema(responses={200: RideTrackSerializer}, summary="Track a ride")
    def get(self, request, public_id):
        ride = get_object_or_404(
            Ride.objects.select_related("student", "driver"), public_id=public_id
        )
        user = request.user

        if user.is_student:
            student = getattr(user, "student_profile", None)
            if student is None or ride.student_id != student.pk:
                raise NotFound("No such ride.")
        elif user.is_guardian:
            link = _guardian_link_for_ride(request, ride)
            if link is None:
                raise NotFound("No such ride.")
            if not link.can_view_live_location:
                raise PermissionDenied("You are not permitted to see this student's live location.")
        else:
            driver = getattr(user, "driver_profile", None)
            if driver is None or ride.driver_id != driver.pk:
                raise NotFound("No such ride.")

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
        return Response(RideTrackSerializer(payload).data)


# --------------------------------------------- Phase 3: guardian ride access


class GuardianActiveRidesView(ListAPIView):
    """In-flight rides of every student who authorised this guardian.

    Read-only by construction: this view has no POST, and every mutating ride
    endpoint requires `IsStudent`, `IsDriver` or `IsVerifiedDriver`, none of
    which a guardian can satisfy.
    """

    permission_classes = [IsGuardian]
    serializer_class = RideSerializer
    pagination_class = None

    @extend_schema(summary="Active rides of my students")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        student_ids = [
            link.student_id for link in accounts_services.students_for(self.request.user)
        ]
        if not student_ids:
            return Ride.objects.none()
        return (
            Ride.objects.filter(student_id__in=student_ids)
            .exclude(state__in=domain.TERMINAL_RIDE_STATES)
            .select_related("student", "student__user", "driver", "driver__user", "vehicle")
            .order_by("-created_at")
        )


class GuardianRideHistoryView(ListAPIView):
    """Recent rides of one student this guardian follows."""

    permission_classes = [IsGuardian]
    serializer_class = RideSerializer
    pagination_class = None

    @extend_schema(summary="A student's recent rides")
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        student_public_id = self.kwargs["student_public_id"]
        link = next(
            (
                candidate
                for candidate in accounts_services.students_for(self.request.user)
                if str(candidate.student.public_id) == str(student_public_id)
            ),
            None,
        )
        if link is None:
            raise NotFound("No such student.")
        return (
            Ride.objects.filter(student_id=link.student_id)
            .select_related("driver", "driver__user", "vehicle")
            .order_by("-created_at")[:25]
        )
