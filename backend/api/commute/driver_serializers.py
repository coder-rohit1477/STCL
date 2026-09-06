"""What a driver is shown of their own cab, their students and their standing.

Plain `Serializer`s with named fields throughout — no `ModelSerializer`, no
`exclude`. An allow-list fails closed: a column added to `StudentProfile` or
`DriverProfile` later stays invisible until somebody deliberately exposes it.

Two exclusions are decisions rather than oversights.

**No student phone.** No requirement asks for it. The shipped
`rides.serializers.StudentSummarySerializer` — documented as "student details a
driver needs in order to complete a pickup" — already carries only a name and a
university id, which is the project's own answer to what a pickup requires. A
masked number would be worse than either extreme: undialable, so no use, while
still disclosing length and prefix. If driver-to-student contact is ever needed,
the right mechanism is a relay that never reveals the number.

**No student coordinates.** The brief asks that a driver see "pickup/drop
addresses"; it asks for location only "where technically supported", and there
is no GPS feed behind a commute route. A roster's pickup point *is* a student's
home, which makes it a more sensitive disclosure than a ride's one-off pickup
pin, so the address is where this stops.
"""

from __future__ import annotations

from rest_framework import serializers

from core import domain


class DriverSelfSerializer(serializers.Serializer):
    """The driver's own identity and standing to drive.

    The licence number is here because it is *theirs* — `DriverProfileSerializer`
    already returns it to them. What is absent is the material an admin reviews
    rather than the driver needs: the identity reference, the uploaded
    documents, the rejection reason, and who approved them.
    """

    full_name = serializers.CharField(source="user.full_name", read_only=True)
    licence_number = serializers.CharField(read_only=True)
    verification_state = serializers.CharField(read_only=True)
    verification_state_label = serializers.SerializerMethodField()
    is_online = serializers.BooleanField(read_only=True)

    def get_verification_state_label(self, driver) -> str:
        return dict(domain.VERIFICATION_STATE_CHOICES).get(
            driver.verification_state, driver.verification_state
        )


class DriverClusterSerializer(serializers.Serializer):
    """The pickup group this cab serves — named and measured, not mapped."""

    name = serializers.CharField(read_only=True)
    diameter_km = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)


class DriverCabSerializer(serializers.Serializer):
    """The cab, and how full it is as the roster records it.

    Occupancy is reported, never recalculated: how many students sit on a cab is
    an assignment decision that belongs to the service that made it.
    """

    label = serializers.CharField(read_only=True)
    registration_number = serializers.CharField(
        source="vehicle.registration_number", read_only=True
    )
    make = serializers.CharField(source="vehicle.make", read_only=True)
    model = serializers.CharField(source="vehicle.model", read_only=True)
    colour = serializers.CharField(source="vehicle.colour", read_only=True)
    occupied_seats = serializers.IntegerField(read_only=True)
    seat_capacity = serializers.IntegerField(read_only=True)
    cluster = serializers.SerializerMethodField()

    def get_cluster(self, cab) -> dict:
        return DriverClusterSerializer(cab.cluster).data


class DriverPerformanceSummarySerializer(serializers.Serializer):
    """The headline figures, for a dashboard tile.

    `average_rating` stays null for a driver nobody has rated. Unrated is not
    the same as badly rated, and a zero there would say the wrong thing.
    """

    average_rating = serializers.DecimalField(
        max_digits=3, decimal_places=2, read_only=True, allow_null=True
    )
    ratings_count = serializers.IntegerField(read_only=True)
    performance_points = serializers.IntegerField(read_only=True)
    completed_rides_count = serializers.IntegerField(read_only=True)


class DriverRosterEntrySerializer(serializers.Serializer):
    """One student on the driver's cab.

    Name and university id mirror what a driver already receives on a ride;
    the rest is what the run itself needs. Everything else about a student —
    phone, email, coordinates, fees, payments, absences, guardians, schedule,
    verification state — is absent by not being here at all.
    """

    full_name = serializers.CharField(source="student.user.full_name", read_only=True)
    university_id = serializers.CharField(source="student.university_id", read_only=True)
    pickup_sequence = serializers.IntegerField(read_only=True)
    pickup_address = serializers.CharField(source="student.home_address", read_only=True)
    distance_from_centre_km = serializers.DecimalField(
        max_digits=6, decimal_places=2, read_only=True
    )
    leg_distance_km = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)


class DriverRouteStopSerializer(serializers.Serializer):
    """One stop on the morning run.

    Narrower than the roster on purpose: the route answers "where do I go next",
    so it carries the name to ask for and the address to drive to. Identifying a
    student against a register is the roster's job, so the university id is not
    repeated here.
    """

    pickup_sequence = serializers.IntegerField(read_only=True)
    full_name = serializers.CharField(source="student.user.full_name", read_only=True)
    pickup_address = serializers.CharField(source="student.home_address", read_only=True)
    leg_distance_km = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)


class DriverFeedbackSerializer(serializers.Serializer):
    """A comment a student left, without who left it.

    A driver who can identify their critics gets fewer honest ones, so there is
    no rater field here and none in the queryset behind it.
    """

    comment = serializers.CharField(read_only=True)
    score = serializers.IntegerField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
