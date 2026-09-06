"""The shared commute: pickup groups, cab rosters, and the monthly fee.

`rides` owns a single trip and its six-state lifecycle. This app owns the two
things that outlive any one trip:

* **who rides in which cab** — a geographic pickup group, the cab assigned to
  it, and the ordered stops the driver works through each morning
* **what a student owes for the month** — a calendar-month statement, the
  attendance facts that adjust it, and the payments settling it

Nothing here touches the ride state machine. A statement is not a `Ride`, and
recomputing a cluster never moves a trip.

Why a separate app rather than more models in `rides`: a roster and a billing
period are not trips, and keeping them apart means this phase's migrations
cannot disturb the ride tables that four screens already depend on.

Payments
--------
`FeePayment` deliberately does **not** reuse `payments.Payment`. That model's
`payment_settles_exactly_one` constraint says a payment settles a ride *or* a
subscription, and widening it would put a check that 512 lines of tests depend
on at risk for no gain. `FeePayment` is its own table with its own rows, but it
reuses the shared contract's payment states and transitions, so there is one
definition of what PAID means and no client had to be regenerated.
"""

from __future__ import annotations

from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from accounts.models import DriverProfile, StudentProfile, User
from core import domain
from core.exceptions import InvalidStateTransition
from core.models import TimeStampedModel
from fleet.models import Vehicle

#: Coordinates match the precision every other STCL table stores them at.
COORDINATE = {"max_digits": 9, "decimal_places": 6}

#: Distances are reported in kilometres to 2 dp, the precision `core.geo`
#: quantises to. Wide enough for a route total, not just one leg.
DISTANCE = {"max_digits": 6, "decimal_places": 2}


class PickupCluster(TimeStampedModel):
    """A group of students near enough to each other to share one cab.

    A cluster is a **capacity-feasible pickup group**, not a map of a locality:
    it is bounded both by how far apart its members may be and by how many seats
    a cab has, so "Vaishali Nagar" may be one cluster or several. That is why a
    cluster carries at most one active cab (see `CabAssignment`).

    `radius_km` and `diameter_km` are **snapshots** of what the algorithm found
    when it ran, kept so the admin explainer can show why a group was formed
    without recomputing it. `config_snapshot` records the thresholds in force at
    that moment, so a stale cluster can never be silently read against today's
    configuration.
    """

    name = models.CharField(
        max_length=100,
        help_text="Human label, e.g. 'Vaishali Nagar'. Not unique — two groups "
        "may sit in the same locality once capacity splits them.",
    )
    centre_latitude = models.DecimalField(**COORDINATE)
    centre_longitude = models.DecimalField(**COORDINATE)
    radius_km = models.DecimalField(
        **DISTANCE,
        default=0,
        help_text="Furthest member from the centre when the cluster was computed.",
    )
    diameter_km = models.DecimalField(
        **DISTANCE,
        default=0,
        help_text="Largest distance between any two members — the invariant the "
        "clustering threshold is applied to.",
    )
    algorithm_version = models.CharField(max_length=20, default="v1")
    config_snapshot = models.JSONField(
        default=dict,
        blank=True,
        help_text="Thresholds in force when this cluster was computed.",
    )
    computed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_pickup_cluster"

    def __str__(self) -> str:
        return f"{self.name} ({self.diameter_km} km across)"

    @property
    def centre(self) -> tuple:
        """`(latitude, longitude)`, in the shape `core.geo` takes."""
        return (self.centre_latitude, self.centre_longitude)


class ClusteringRun(TimeStampedModel):
    """An audit record of one pickup-grouping computation.

    It exists for three reasons, and would be hard to justify for any one of
    them alone:

    * **Idempotency.** `result_fingerprint` is a hash of the complete decision a
      run reached. Comparing it against the previous run is what lets a
      recompute be a genuine no-op when nothing has changed.
    * **Explainability.** `unassigned` carries a reason and its context for every
      student who did not get a seat, which is the one thing a cluster row
      cannot record — an unassigned student belongs to no cluster.
    * **Audit.** A recompute rebuilds the cluster tables from scratch, so
      `assignment_summary` is the only surviving account of what a previous run
      decided.

    A row is written on every invocation, including one that changed nothing;
    `changed` says which it was.
    """

    computed_at = models.DateTimeField(db_index=True)
    algorithm_version = models.CharField(max_length=20)
    config_snapshot = models.JSONField(
        default=dict, blank=True, help_text="Thresholds and campus point in force for this run."
    )
    result_fingerprint = models.CharField(
        max_length=64,
        db_index=True,
        help_text=(
            "SHA-256 of the complete decision payload. Two runs share a "
            "fingerprint if and only if writing them would produce identical rows."
        ),
    )
    changed = models.BooleanField(
        default=False, help_text="False when the fingerprint matched and no rows were rewritten."
    )

    students_considered = models.PositiveIntegerField(default=0)
    students_assigned = models.PositiveIntegerField(default=0)
    students_unassigned = models.PositiveIntegerField(default=0)
    clusters_created = models.PositiveIntegerField(default=0)
    cabs_allocated = models.PositiveIntegerField(default=0)

    unassigned = models.JSONField(
        default=list,
        blank=True,
        help_text="[{university_id, reason, context}] — every student without a seat, and why.",
    )
    assignment_summary = models.JSONField(
        default=list,
        blank=True,
        help_text="Readable roster of what this run decided, in natural keys.",
    )
    triggered_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="clustering_runs",
        help_text="Who ran it. Null for a command run without an actor.",
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_clustering_run"

    def __str__(self) -> str:
        state = "changed" if self.changed else "unchanged"
        return f"Run {self.computed_at:%Y-%m-%d %H:%M} [{state}]"

    @property
    def students_total(self) -> int:
        return self.students_assigned + self.students_unassigned


class CabAssignment(TimeStampedModel):
    """The cab and driver serving one pickup cluster.

    Capacity is **not** copied here. It is read live from
    `vehicle.seat_capacity`, so there is one source of truth for how many seats
    a cab has. The trade-off is deliberate: if a driver later re-registers a
    smaller vehicle, an existing roster becomes over capacity rather than
    quietly staying valid against a stale number — and that is a real
    operational problem an admin should see. `is_over_capacity` surfaces it.
    """

    cluster = models.ForeignKey(
        PickupCluster, on_delete=models.CASCADE, related_name="cab_assignments"
    )
    vehicle = models.ForeignKey(
        Vehicle, on_delete=models.PROTECT, related_name="cab_assignments"
    )
    driver = models.ForeignKey(
        DriverProfile, on_delete=models.PROTECT, related_name="cab_assignments"
    )
    label = models.CharField(
        max_length=40, blank=True, help_text="Operational name, e.g. 'Cab 01'."
    )
    effective_from = models.DateField(default=timezone.localdate)
    is_active = models.BooleanField(default=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_cab_assignment"
        constraints = [
            # Partial uniqueness: a superseded assignment stays on the record,
            # but only one may be live at a time. PostgreSQL only, which is the
            # project's only database.
            models.UniqueConstraint(
                fields=["cluster"],
                condition=models.Q(is_active=True),
                name="one_active_cab_per_cluster",
            ),
            models.UniqueConstraint(
                fields=["vehicle"],
                condition=models.Q(is_active=True),
                name="one_active_assignment_per_vehicle",
            ),
            models.UniqueConstraint(
                fields=["driver"],
                condition=models.Q(is_active=True),
                name="one_active_assignment_per_driver",
            ),
        ]
        indexes = [
            models.Index(fields=["is_active"], name="cab_assignment_active_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.label or 'Cab'} {self.vehicle.registration_number} -> {self.cluster.name}"

    @property
    def seat_capacity(self) -> int:
        """Seats on the assigned vehicle. The one source of truth."""
        return self.vehicle.seat_capacity

    @property
    def occupied_seats(self) -> int:
        return self.student_assignments.filter(is_active=True).count()

    @property
    def available_seats(self) -> int:
        return max(0, self.seat_capacity - self.occupied_seats)

    @property
    def is_over_capacity(self) -> bool:
        """True when the roster no longer fits the vehicle it is assigned to."""
        return self.occupied_seats > self.seat_capacity

    @property
    def occupancy_label(self) -> str:
        """"7 / 10" — the figure the driver and admin dashboards show."""
        return f"{self.occupied_seats} / {self.seat_capacity}"


class StudentAssignment(TimeStampedModel):
    """One student's seat on a cab, and their place in the pickup order.

    The pickup address is not copied here: it is read from the student's
    profile, so a student who moves does not leave a stale address on a roster.
    """

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="commute_assignments"
    )
    cab_assignment = models.ForeignKey(
        CabAssignment, on_delete=models.CASCADE, related_name="student_assignments"
    )
    pickup_sequence = models.PositiveSmallIntegerField(
        help_text="1-based stop number along the route."
    )
    distance_from_centre_km = models.DecimalField(**DISTANCE, default=0)
    leg_distance_km = models.DecimalField(
        **DISTANCE, default=0, help_text="Distance from the previous stop. 0 for the first."
    )
    is_active = models.BooleanField(default=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_student_assignment"
        constraints = [
            models.UniqueConstraint(
                fields=["student"],
                condition=models.Q(is_active=True),
                name="one_active_commute_per_student",
            ),
            models.UniqueConstraint(
                fields=["cab_assignment", "pickup_sequence"],
                condition=models.Q(is_active=True),
                name="unique_pickup_sequence_per_cab",
            ),
            models.CheckConstraint(
                condition=models.Q(pickup_sequence__gte=1),
                name="pickup_sequence_is_one_based",
            ),
        ]
        indexes = [
            models.Index(
                fields=["cab_assignment", "pickup_sequence"], name="pickup_route_order_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"#{self.pickup_sequence} {self.student.university_id}"


class CollegeHoliday(TimeStampedModel):
    """A period the college is shut, which no student commutes through.

    College-wide by construction: this is the input to a fee rule that must give
    every student the same answer, so it is never derived from one student's
    attendance. A blank `college_name` means it applies to every college.

    Overlapping holidays are **not** rejected by a database constraint. Two
    ranges that overlap must not have their shared days counted twice, and the
    place to guarantee that is the fee engine, which unions the ranges into a
    set of dates before counting. Expressing it here instead would need a
    PostgreSQL exclusion constraint and the `btree_gist` extension, for a rule
    that still has to be tested in the engine anyway.
    """

    name = models.CharField(max_length=120)
    college_name = models.CharField(
        max_length=150, blank=True, help_text="Blank means every college."
    )
    start_date = models.DateField(db_index=True)
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_college_holiday"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="college_holiday_dates_ordered",
            ),
        ]
        indexes = [
            models.Index(fields=["start_date", "end_date"], name="college_holiday_span_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.start_date}..{self.end_date})"


class StudentAbsence(TimeStampedModel):
    """A period one student did not use the commute.

    Whether an absence reduces the fee depends on how many **scheduled commute
    days** it covers in an unbroken run, not on how many calendar days it spans
    — a rule the fee engine owns. This model records only the fact.

    As with `CollegeHoliday`, overlapping ranges are unioned by the engine
    rather than rejected here.
    """

    student = models.ForeignKey(
        StudentProfile, on_delete=models.CASCADE, related_name="absences"
    )
    start_date = models.DateField()
    end_date = models.DateField()
    reason = models.CharField(max_length=200, blank=True)
    recorded_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="absences_recorded",
        help_text="Who logged it. Nulled rather than cascaded when that account goes.",
    )

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_student_absence"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="student_absence_dates_ordered",
            ),
        ]
        indexes = [
            models.Index(fields=["student", "start_date"], name="absence_student_start_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.student.university_id} away {self.start_date}..{self.end_date}"


class MonthlyFeeStatement(TimeStampedModel):
    """What one student owes for one calendar month, and why.

    This is **not** `payments.Subscription`. A subscription prices a route over
    a rolling window from its distance; a statement prices a calendar month from
    a base fee and the month's attendance facts. They answer different questions
    and neither replaces the other.

    A statement is a record of a decision, not a live calculation: `breakdown`
    holds every rule the engine evaluated and what it found, so the student
    portal and the admin register render the same numbers without either of them
    recomputing anything.

    Payment status is **derived** from related `FeePayment` rows rather than
    stored, so there is no second copy of the truth to fall out of step.
    """

    REDUCTION_NONE = ""
    REDUCTION_EXTENDED_ABSENCE = "EXTENDED_ABSENCE"
    REDUCTION_COLLEGE_HOLIDAY = "COLLEGE_HOLIDAY"
    REDUCTION_REASON_CHOICES = [
        (REDUCTION_NONE, "No reduction"),
        (REDUCTION_EXTENDED_ABSENCE, "Extended student absence"),
        (REDUCTION_COLLEGE_HOLIDAY, "College holiday"),
    ]

    student = models.ForeignKey(
        StudentProfile,
        on_delete=models.PROTECT,
        related_name="fee_statements",
        help_text="PROTECTed: a settled statement is a financial record.",
    )
    period_year = models.PositiveSmallIntegerField()
    period_month = models.PositiveSmallIntegerField(help_text="1-12.")
    base_fee = models.DecimalField(max_digits=8, decimal_places=2)
    reduction_rate = models.DecimalField(
        max_digits=4,
        decimal_places=3,
        default=0,
        help_text="0.000 or 0.500. The single largest rate that applied — never a sum.",
    )
    reduction_reason = models.CharField(
        max_length=40, choices=REDUCTION_REASON_CHOICES, blank=True, default=REDUCTION_NONE
    )
    payable_amount = models.DecimalField(max_digits=8, decimal_places=2)
    breakdown = models.JSONField(
        default=dict,
        blank=True,
        help_text="Every rule the engine evaluated, whether it fired, and on what input.",
    )
    engine_version = models.CharField(max_length=20, default="v1")
    computed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_monthly_fee_statement"
        constraints = [
            models.UniqueConstraint(
                fields=["student", "period_year", "period_month"],
                name="one_statement_per_student_per_month",
            ),
            models.CheckConstraint(
                condition=models.Q(period_month__gte=1, period_month__lte=12),
                name="statement_month_in_range",
            ),
            models.CheckConstraint(
                condition=models.Q(reduction_rate__gte=0, reduction_rate__lte=1),
                name="statement_reduction_rate_in_range",
            ),
            models.CheckConstraint(
                condition=models.Q(base_fee__gt=0), name="statement_base_fee_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(payable_amount__gte=0),
                name="statement_payable_not_negative",
            ),
        ]
        indexes = [
            models.Index(
                fields=["student", "-period_year", "-period_month"],
                name="statement_student_period_idx",
            ),
            models.Index(
                fields=["period_year", "period_month"], name="statement_period_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.student.university_id} {self.period_year}-{self.period_month:02d}"

    @property
    def period_label(self) -> str:
        return f"{self.period_year}-{self.period_month:02d}"

    @property
    def is_reduced(self) -> bool:
        return self.reduction_rate > 0

    @property
    def is_paid(self) -> bool:
        """Derived from the payments, so it can never disagree with them."""
        return self.payments.filter(state=domain.PAYMENT_PAID).exists()

    @property
    def is_locked(self) -> bool:
        """Whether recomputing may still change this statement.

        A statement with a settled payment is a financial record and is frozen:
        recomputation reports a discrepancy rather than quietly rewriting what
        somebody has already paid.

        A refund unlocks it again, because a refunded bill is one that is owed
        once more — and that follows from the definition rather than being a
        separate flag that could drift out of step with the payments.
        """
        return self.is_paid


class FeePayment(TimeStampedModel):
    """A transaction settling a monthly fee statement.

    Separate from `payments.Payment` by design — see this module's docstring.
    What it is *not* separate from is the shared contract: the states, the legal
    transitions and the methods all come from `packages/shared/domain.json`, so
    PAID means the same thing here as it does for a ride, and no client needed
    regenerating.

    There is no `student` column. The student is reached through
    `statement.student`, which removes a second copy of that relationship that
    could drift from the first. Filtering is `statement__student=...`.

    **No card data is stored**, matching `payments.Payment`: only the order id,
    payment id and signature needed to verify a result server-side.
    """

    statement = models.ForeignKey(
        MonthlyFeeStatement,
        on_delete=models.PROTECT,
        related_name="payments",
        help_text="PROTECTed: a payment is a financial record.",
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    method = models.CharField(
        max_length=16,
        choices=domain.PAYMENT_METHOD_CHOICES,
        default=domain.PAYMENT_METHOD_UPI,
    )
    state = models.CharField(
        max_length=16,
        choices=domain.PAYMENT_STATE_CHOICES,
        default=domain.PAYMENT_PENDING,
        db_index=True,
    )

    provider = models.CharField(
        max_length=20,
        default="SANDBOX",
        help_text="Which provider issued the order: RAZORPAY or SANDBOX.",
    )
    razorpay_order_id = models.CharField(max_length=64, blank=True, db_index=True)
    razorpay_payment_id = models.CharField(max_length=64, blank=True)
    razorpay_signature = models.CharField(max_length=255, blank=True)
    is_sandbox = models.BooleanField(default=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    class Meta(TimeStampedModel.Meta):
        db_table = "commute_fee_payment"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="fee_payment_amount_positive"
            ),
            # A statement can be settled once. Retries, abandonments and
            # rejections accumulate freely — only PAID is exclusive, so this is
            # a partial unique index rather than a plain one. Enforced by the
            # database rather than by a service check, because two concurrent
            # verifications are exactly the case a service check would miss.
            #
            # A refund moves the row out of PAID and frees the slot, which is
            # the behaviour a reopened bill needs.
            models.UniqueConstraint(
                fields=["statement"],
                condition=models.Q(state=domain.PAYMENT_PAID),
                name="one_paid_payment_per_statement",
            ),
        ]
        indexes = [
            models.Index(fields=["statement"], name="fee_payment_statement_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.currency} {self.amount} [{self.state}]"

    @property
    def is_paid(self) -> bool:
        return self.state == domain.PAYMENT_PAID

    @property
    def is_settled(self) -> bool:
        return self.state in domain.TERMINAL_PAYMENT_STATES

    @property
    def allowed_transitions(self) -> list[str]:
        return domain.allowed_payment_transitions(self.state)

    @property
    def reference(self) -> str:
        """A short human-quotable reference for a receipt."""
        return str(self.public_id).split("-")[0].upper()

    @property
    def amount_minor(self) -> int:
        """Amount in the smallest currency unit, which is what gateways expect."""
        return int(self.amount * 100)

    TRANSITION_FIELDS = (
        "state",
        "paid_at",
        "refunded_at",
        "failure_reason",
        "verified_at",
    )

    def transition_to(self, target: str, *, reason: str = "", save: bool = True) -> None:
        """Move the payment to `target`, refusing an illegal move.

        Guarded by the shared contract's payment transitions — the same function
        `payments.Payment` uses. Never touches the statement it settles; a
        caller does that explicitly, so a payment outcome cannot silently
        rewrite a fee.
        """
        if target not in dict(domain.PAYMENT_STATE_CHOICES):
            raise ValidationError(f"{target!r} is not a known payment state.")
        if not domain.can_transition_payment(self.state, target):
            raise InvalidStateTransition(self.state, target, self.allowed_transitions)

        now = timezone.now()
        self.state = target
        if target == domain.PAYMENT_PAID:
            self.paid_at = now
            self.verified_at = now
        elif target == domain.PAYMENT_FAILED:
            self.failure_reason = reason
        elif target == domain.PAYMENT_REFUNDED:
            self.refunded_at = now

        if save:
            self.save(update_fields=[*self.TRANSITION_FIELDS, "updated_at"])
