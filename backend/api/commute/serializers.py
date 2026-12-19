"""What a student is shown of their own commute and fees.

Every serializer here is a plain `Serializer` with named fields. None is a
`ModelSerializer`, and none uses `exclude`. That is the security design, not a
style preference: a blacklist protects only the fields somebody remembered to
list, so a column added to `FeePayment` or a key added to the fee breakdown
would become student-visible by default. An allow-list fails closed — a new
field stays invisible until someone consciously exposes it.

Two projections carry that weight:

* `StudentFeeBreakdownSerializer` — the persisted Phase E calculation, shown
  through a fixed set of blocks. No value is recomputed; every one is copied
  from what the engine stored.
* `StudentFeePaymentSerializer` — a payment with its gateway identifiers,
  signature and verification metadata absent by construction.

Nothing here performs arithmetic. `MonthlyFeeStatement` is authoritative, and if
its stored figures were ever wrong, this code would faithfully show them wrong
rather than quietly correcting them into disagreement with the ledger.
"""

from __future__ import annotations

from rest_framework import serializers

from commute.models import MonthlyFeeStatement
from core import domain


def _block(breakdown: dict, name: str) -> dict:
    """One section of a persisted breakdown, or an empty section.

    A statement written by an older engine may not carry every block. Returning
    an empty mapping lets the projection render `null`s for a missing section
    rather than raising, which matters because a statement is a financial record
    that must stay readable after the engine moves on.
    """
    value = breakdown.get(name)
    return value if isinstance(value, dict) else {}


# --------------------------------------------------------------- the commute


class StudentDriverSerializer(serializers.Serializer):
    """The driver of the student's cab — contact details and standing, no more.

    A passenger needs to know who is collecting them and how to reach them.
    They do not need the driver's licence number, government identity
    reference, verification state, rejection reason or performance internals,
    and none of those fields exists on this serializer to be leaked.
    """

    full_name = serializers.CharField(source="user.full_name", read_only=True)
    phone = serializers.CharField(source="user.phone", read_only=True)
    average_rating = serializers.DecimalField(
        max_digits=3, decimal_places=2, allow_null=True, read_only=True
    )


class StudentVehicleSerializer(serializers.Serializer):
    """The cab itself — exactly what identifies it at the kerb.

    Deliberately the same four fields `rides.serializers.VehicleSummarySerializer`
    already gives this student on every accepted ride. A registration plate
    exists so a passenger can recognise the vehicle pulling up; withholding it
    here while the ride payload discloses it would be inconsistent without being
    more private. Verification state, document status and the cab flag are not
    a passenger's business and are absent.
    """

    registration_number = serializers.CharField(read_only=True)
    make = serializers.CharField(read_only=True)
    model = serializers.CharField(read_only=True)
    colour = serializers.CharField(read_only=True)


class StudentClusterSerializer(serializers.Serializer):
    """The pickup group, named and measured — but not mapped.

    `name` and `diameter_km` explain which group the student is in and how tight
    it is. The centre coordinates are omitted on the same reasoning that removed
    the student's own home coordinates: nothing student-facing needs a map pin.
    """

    name = serializers.CharField(read_only=True)
    diameter_km = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)


class StudentCabSerializer(serializers.Serializer):
    """How full the cab is — as a count, never as a roster.

    `occupied_seats` tells a student their cab is eight-tenths full. Who the
    other seven are is another seven students' business, and there is no field
    here through which they could be named.
    """

    label = serializers.CharField(read_only=True)
    occupied_seats = serializers.IntegerField(read_only=True)
    seat_capacity = serializers.IntegerField(read_only=True)


class StudentAssignmentSerializer(serializers.Serializer):
    """A student's seat: where they sit in the run, and who is driving."""

    pickup_sequence = serializers.IntegerField(read_only=True)
    distance_from_centre_km = serializers.DecimalField(
        max_digits=6, decimal_places=2, read_only=True
    )
    leg_distance_km = serializers.DecimalField(max_digits=6, decimal_places=2, read_only=True)
    cluster = serializers.SerializerMethodField()
    cab = serializers.SerializerMethodField()
    driver = serializers.SerializerMethodField()
    vehicle = serializers.SerializerMethodField()

    def get_cluster(self, assignment) -> dict:
        return StudentClusterSerializer(assignment.cab_assignment.cluster).data

    def get_cab(self, assignment) -> dict:
        return StudentCabSerializer(assignment.cab_assignment).data

    def get_driver(self, assignment) -> dict:
        return StudentDriverSerializer(assignment.cab_assignment.driver).data

    def get_vehicle(self, assignment) -> dict:
        return StudentVehicleSerializer(assignment.cab_assignment.vehicle).data


# ------------------------------------------------------------------ the fee


class StudentFeeBreakdownSerializer(serializers.Serializer):
    """The persisted Phase E calculation, through a fixed allow-list.

    This is a **projection, not a dump**. Every value is copied from the stored
    breakdown; not one is recalculated. What the allow-list buys is that a key
    added to the engine's output in some later phase — a debug trace, an
    intermediate, an internal identifier — cannot reach a student without
    somebody deliberately naming it here.

    `engine_version` is the one block-level key excluded today: it is versioning
    metadata with no meaning to the person paying the bill.

    Where a block is missing from an older statement its fields render as
    `null`. That is deliberate: an absent value is shown as absent rather than
    defaulted to a number that would misstate what was actually calculated.
    """

    period = serializers.SerializerMethodField()
    schedule = serializers.SerializerMethodField()
    college_holidays = serializers.SerializerMethodField()
    absences = serializers.SerializerMethodField()
    rules = serializers.SerializerMethodField()
    composition = serializers.SerializerMethodField()
    amounts = serializers.SerializerMethodField()

    def get_period(self, breakdown: dict) -> dict:
        block = _block(breakdown, "period")
        return {
            "year": block.get("year"),
            "month": block.get("month"),
            "days_in_month": block.get("days_in_month"),
            "first_day": block.get("first_day"),
            "last_day": block.get("last_day"),
        }

    def get_schedule(self, breakdown: dict) -> dict:
        block = _block(breakdown, "schedule")
        return {
            "commute_weekdays": block.get("commute_weekdays"),
            "source": block.get("source"),
            "scheduled_commute_days": block.get("scheduled_commute_days"),
        }

    def get_college_holidays(self, breakdown: dict) -> dict:
        block = _block(breakdown, "college_holidays")
        return {
            "calendar_days": block.get("calendar_days"),
            "threshold_days": block.get("threshold_days"),
            "ranges": [
                {
                    "name": entry.get("name"),
                    "start": entry.get("start"),
                    "end": entry.get("end"),
                }
                for entry in (block.get("ranges") or [])
                if isinstance(entry, dict)
            ],
        }

    def get_absences(self, breakdown: dict) -> dict:
        block = _block(breakdown, "absences")
        return {
            "missed_commute_days": block.get("missed_commute_days"),
            "longest_run_commute_days": block.get("longest_run_commute_days"),
            "threshold_commute_days": block.get("threshold_commute_days"),
            "runs": block.get("runs"),
            "ranges": [
                {"start": entry.get("start"), "end": entry.get("end")}
                for entry in (block.get("ranges") or [])
                if isinstance(entry, dict)
            ],
        }

    def get_rules(self, breakdown: dict) -> list[dict]:
        return [
            {
                "code": rule.get("code"),
                "fired": rule.get("fired"),
                "rate": rule.get("rate"),
                "because": rule.get("because"),
            }
            for rule in (breakdown.get("rules") or [])
            if isinstance(rule, dict)
        ]

    def get_composition(self, breakdown: dict) -> dict:
        block = _block(breakdown, "composition")
        return {
            "method": block.get("method"),
            "applied_rate": block.get("applied_rate"),
            "applied_reason": block.get("applied_reason"),
        }

    def get_amounts(self, breakdown: dict) -> dict:
        block = _block(breakdown, "amounts")
        return {
            "base_fee": block.get("base_fee"),
            "base_fee_source": block.get("base_fee_source"),
            "payable_amount": block.get("payable_amount"),
        }


class StudentFeePaymentSerializer(serializers.Serializer):
    """A payment against the student's own statement.

    Absent by construction, and each for a reason: `razorpay_order_id` and
    `razorpay_payment_id` are gateway identifiers a payer has no use for,
    `razorpay_signature` is security material that must never leave the server,
    `provider` is infrastructure detail, and `verified_at` is server-side
    verification bookkeeping — `paid_at` is the timestamp that means something
    to the person who paid.

    `is_sandbox` is kept, because this project labels demo behaviour everywhere
    rather than letting a student believe money moved when none did.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    amount = serializers.DecimalField(max_digits=8, decimal_places=2, read_only=True)
    currency = serializers.CharField(read_only=True)
    method = serializers.CharField(read_only=True)
    method_label = serializers.SerializerMethodField()
    state = serializers.CharField(read_only=True)
    state_label = serializers.SerializerMethodField()
    reference = serializers.CharField(read_only=True)
    is_sandbox = serializers.BooleanField(read_only=True)
    failure_reason = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)
    paid_at = serializers.DateTimeField(read_only=True, allow_null=True)
    refunded_at = serializers.DateTimeField(read_only=True, allow_null=True)

    def get_method_label(self, payment) -> str:
        return dict(domain.PAYMENT_METHOD_CHOICES).get(payment.method, payment.method)

    def get_state_label(self, payment) -> str:
        return dict(domain.PAYMENT_STATE_CHOICES).get(payment.state, payment.state)


class StudentFeeStatementSerializer(serializers.Serializer):
    """One month's bill, exactly as Phase E computed and stored it.

    The amounts come straight off the row. Nothing here re-derives them from the
    breakdown, and nothing re-runs the rules — if the two ever disagreed, that
    is a discrepancy for an administrator to see, not something a read endpoint
    should paper over.
    """

    id = serializers.UUIDField(source="public_id", read_only=True)
    period_year = serializers.IntegerField(read_only=True)
    period_month = serializers.IntegerField(read_only=True)
    period_label = serializers.CharField(read_only=True)
    base_fee = serializers.DecimalField(max_digits=8, decimal_places=2, read_only=True)
    reduction_rate = serializers.DecimalField(max_digits=4, decimal_places=3, read_only=True)
    reduction_reason = serializers.CharField(read_only=True)
    reduction_reason_label = serializers.SerializerMethodField()
    payable_amount = serializers.DecimalField(max_digits=8, decimal_places=2, read_only=True)
    is_reduced = serializers.BooleanField(read_only=True)
    is_paid = serializers.BooleanField(read_only=True)
    computed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    breakdown = serializers.SerializerMethodField()
    payments = serializers.SerializerMethodField()

    def get_reduction_reason_label(self, statement) -> str:
        return dict(MonthlyFeeStatement.REDUCTION_REASON_CHOICES).get(
            statement.reduction_reason, statement.reduction_reason
        )

    def get_breakdown(self, statement) -> dict:
        stored = statement.breakdown if isinstance(statement.breakdown, dict) else {}
        return StudentFeeBreakdownSerializer(stored).data

    def get_payments(self, statement) -> list[dict]:
        payments = statement.payments.all().order_by("created_at", "pk")
        return StudentFeePaymentSerializer(payments, many=True).data


class FeePaymentOrderSerializer(serializers.Serializer):
    """What a client needs to open a checkout for one statement.

    `public_key` is the gateway's publishable key; the secret never appears.
    `demo_completion_available` is true only with the sandbox provider, and is
    what tells the portal to offer a test completion instead of a real checkout.
    """

    payment = StudentFeePaymentSerializer()
    order_id = serializers.CharField()
    amount_minor = serializers.IntegerField()
    currency = serializers.CharField()
    public_key = serializers.CharField()
    provider = serializers.CharField()
    is_sandbox = serializers.BooleanField()
    demo_completion_available = serializers.BooleanField()
    period_label = serializers.CharField()
