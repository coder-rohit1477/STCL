"""Monthly commute plans: fixed pricing, schedule validation, activation.

The property that matters most: a plan becomes ACTIVE **only** after a payment
is verified server-side. Nothing a client says can activate one.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from core import domain
from payments import services
from payments.models import Payment, Subscription
from rides.models import Ride

SUBSCRIPTIONS = "/api/v1/subscriptions/"
QUOTE = "/api/v1/subscriptions/quote/"
ACTIVE = "/api/v1/subscriptions/active/"

ROUTE = {
    "pickup_address": "MUJ Gate 1",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Vaishali Nagar",
    "dropoff_latitude": "26.909700",
    "dropoff_longitude": "75.742500",
}
SCHEDULE = {"weekdays": ["MON", "WED", "FRI"], "pickup_time": "08:30"}


def detail_url(plan: Subscription) -> str:
    return f"{SUBSCRIPTIONS}{plan.public_id}/"


def start_plan(api, student, **overrides):
    payload = {**ROUTE, **SCHEDULE, **overrides}
    response = api.login_as(student).post(SUBSCRIPTIONS, payload)
    assert response.status_code == 201, response.content
    body = response.json()
    plan = Subscription.objects.get(public_id=body["subscription"]["id"])
    payment = Payment.objects.get(public_id=body["order"]["payment"]["id"])
    return plan, payment


def complete(api, payment: Payment):
    return api.post(f"/api/v1/payments/{payment.public_id}/demo-complete/")


# ------------------------------------------------------------------- pricing


def test_quote_is_fixed_pricing(api, student):
    body = api.login_as(student).post(QUOTE, {**ROUTE, "rides_included": 40}).json()

    assert body["pricing_model"] == "FIXED"
    assert body["rides_included"] == 40
    assert Decimal(body["per_ride_fare"]) > 0
    # A flat multiple, then a flat discount. No demand or time component.
    expected_undiscounted = Decimal(body["per_ride_fare"]) * 40
    assert Decimal(body["undiscounted"]) == expected_undiscounted.quantize(Decimal("0.01"))
    assert Decimal(body["monthly_amount"]) < Decimal(body["undiscounted"])
    assert body["discount_percent"] == 25


def test_the_same_route_always_quotes_the_same_price(api, student):
    api.login_as(student)
    first = api.post(QUOTE, ROUTE).json()
    second = api.post(QUOTE, ROUTE).json()
    assert first == second


def test_quote_rejects_an_identical_pickup_and_destination(api, student):
    payload = {**ROUTE}
    payload["dropoff_latitude"] = payload["pickup_latitude"]
    payload["dropoff_longitude"] = payload["pickup_longitude"]
    assert api.login_as(student).post(QUOTE, payload).status_code == 400


def test_quote_requires_authentication(api, db):
    assert api.post(QUOTE, ROUTE).status_code == 401


# ---------------------------------------------------------------- scheduling


def test_a_plan_stores_its_route_and_schedule(api, student):
    plan, _ = start_plan(api, student)

    assert plan.pickup_address == ROUTE["pickup_address"]
    assert plan.dropoff_address == ROUTE["dropoff_address"]
    assert plan.weekdays == ["MON", "WED", "FRI"]
    assert plan.pickup_time.strftime("%H:%M") == "08:30"
    assert plan.schedule_summary == "MON, WED, FRI at 08:30"


def test_weekdays_are_stored_in_week_order(api, student):
    plan, _ = start_plan(api, student, weekdays=["FRI", "MON", "WED"])
    assert plan.weekdays == ["MON", "WED", "FRI"]


def test_duplicate_weekdays_are_collapsed(api, student):
    plan, _ = start_plan(api, student, weekdays=["MON", "MON", "TUE"])
    assert plan.weekdays == ["MON", "TUE"]


def test_an_empty_schedule_is_refused(api, student):
    response = api.login_as(student).post(
        SUBSCRIPTIONS, {**ROUTE, "weekdays": [], "pickup_time": "08:30"}
    )
    assert response.status_code == 400
    assert Subscription.objects.count() == 0


def test_an_unknown_weekday_is_refused(api, student):
    response = api.login_as(student).post(
        SUBSCRIPTIONS, {**ROUTE, "weekdays": ["MON", "CATURDAY"], "pickup_time": "08:30"}
    )
    assert response.status_code == 400
    assert "weekdays" in str(response.json())
    assert Subscription.objects.count() == 0


def test_a_pickup_time_is_required(api, student):
    response = api.login_as(student).post(SUBSCRIPTIONS, {**ROUTE, "weekdays": ["MON"]})
    assert response.status_code == 400
    assert "pickup_time" in response.json()


def test_the_period_is_one_month_from_today(api, student):
    plan, _ = start_plan(api, student)
    assert plan.period_start == timezone.localdate()
    assert plan.period_end > plan.period_start
    assert (plan.period_end - plan.period_start).days >= 27


# ---------------------------------------------------------------- activation


def test_a_new_plan_is_pending_not_active(api, student):
    plan, _ = start_plan(api, student)

    assert plan.state == domain.SUBSCRIPTION_PENDING
    assert plan.activated_at is None
    assert plan.is_active is False
    assert api.get(ACTIVE).status_code == 404


def test_the_plan_amount_is_server_side(api, student):
    quote = api.login_as(student).post(QUOTE, ROUTE).json()
    plan, payment = start_plan(api, student)

    assert plan.amount == Decimal(quote["monthly_amount"])
    assert payment.amount == plan.amount


def test_posting_an_amount_has_no_effect(api, student):
    quote = api.login_as(student).post(QUOTE, ROUTE).json()
    plan, _ = start_plan(api, student, amount="1.00")
    assert plan.amount == Decimal(quote["monthly_amount"])


def test_a_verified_payment_activates_the_plan(api, student):
    plan, payment = start_plan(api, student)

    response = complete(api, payment)
    assert response.status_code == 200
    assert response.json()["state"] == domain.PAYMENT_PAID

    plan.refresh_from_db()
    assert plan.state == domain.SUBSCRIPTION_ACTIVE
    assert plan.activated_at is not None
    assert api.get(ACTIVE).json()["id"] == str(plan.public_id)


def test_a_failed_payment_leaves_the_plan_pending(api, student):
    plan, payment = start_plan(api, student)

    response = api.post(
        f"/api/v1/payments/{payment.public_id}/verify/",
        {"razorpay_payment_id": "pay_x", "razorpay_signature": "forged"},
    )
    assert response.status_code == 400

    plan.refresh_from_db()
    assert plan.state == domain.SUBSCRIPTION_PENDING
    assert plan.activated_at is None
    assert Payment.objects.get(pk=payment.pk).state == domain.PAYMENT_FAILED


def test_activation_notifies_the_student(api, student):
    from engagement.models import Notification

    plan, payment = start_plan(api, student)
    complete(api, payment)

    notification = Notification.objects.get(recipient=student, title="Monthly plan active")
    assert plan.dropoff_address in notification.body
    assert notification.pushed_at is None


def test_activating_twice_is_idempotent(db, student):
    plan = Subscription.objects.create(
        student=student.student_profile,
        state=domain.SUBSCRIPTION_ACTIVE,
        period_start=timezone.localdate(),
        period_end=timezone.localdate() + timedelta(days=30),
        amount=Decimal("1000.00"),
    )
    services.activate_subscription(subscription=plan)
    assert plan.state == domain.SUBSCRIPTION_ACTIVE


# ------------------------------------------------------------ the machine


@pytest.mark.parametrize(
    ("source", "target", "legal"),
    [
        ("PENDING", "ACTIVE", True),
        ("PENDING", "CANCELLED", True),
        ("ACTIVE", "EXPIRED", True),
        ("ACTIVE", "CANCELLED", True),
        ("ACTIVE", "PENDING", False),
        ("EXPIRED", "ACTIVE", False),
        ("CANCELLED", "ACTIVE", False),
        ("PENDING", "EXPIRED", False),
    ],
)
def test_subscription_transition_matrix(source, target, legal):
    assert domain.can_transition_subscription(source, target) is legal


def test_illegal_subscription_transition_raises(db, student):
    from core.exceptions import InvalidStateTransition

    plan = Subscription.objects.create(
        student=student.student_profile,
        state=domain.SUBSCRIPTION_CANCELLED,
        period_start=timezone.localdate(),
        period_end=timezone.localdate() + timedelta(days=30),
        amount=Decimal("1000.00"),
    )
    with pytest.raises(InvalidStateTransition):
        plan.transition_to(domain.SUBSCRIPTION_ACTIVE)


# --------------------------------------------------------------- lifecycle


def test_a_pending_plan_can_be_cancelled(api, student):
    plan, _ = start_plan(api, student)
    response = api.delete(detail_url(plan))

    assert response.status_code == 200
    assert response.json()["state"] == domain.SUBSCRIPTION_CANCELLED
    plan.refresh_from_db()
    assert plan.cancelled_at is not None


def test_an_active_plan_can_be_cancelled(api, student):
    plan, payment = start_plan(api, student)
    complete(api, payment)

    assert api.delete(detail_url(plan)).json()["state"] == (domain.SUBSCRIPTION_CANCELLED)


def test_cancelling_twice_is_refused(api, student):
    plan, _ = start_plan(api, student)
    assert api.delete(detail_url(plan)).status_code == 200
    assert api.delete(detail_url(plan)).status_code == 400


def test_a_plan_past_its_end_date_expires_on_read(api, student):
    plan, payment = start_plan(api, student)
    complete(api, payment)

    Subscription.objects.filter(pk=plan.pk).update(
        period_end=timezone.localdate() - timedelta(days=1)
    )
    api.get(SUBSCRIPTIONS)

    plan.refresh_from_db()
    assert plan.state == domain.SUBSCRIPTION_EXPIRED


def test_a_duplicate_plan_on_the_same_route_is_refused(api, student):
    start_plan(api, student)
    response = api.post(SUBSCRIPTIONS, {**ROUTE, **SCHEDULE})
    assert response.status_code == 400
    assert "already have a plan" in str(response.json())


def test_a_plan_on_a_different_route_is_allowed(api, student):
    start_plan(api, student)
    response = api.post(
        SUBSCRIPTIONS,
        {
            "pickup_address": "MUJ Hostel",
            "pickup_latitude": "26.840500",
            "pickup_longitude": "75.562300",
            "dropoff_address": "Jaipur Railway Station",
            "dropoff_latitude": "26.919700",
            "dropoff_longitude": "75.788700",
            "weekdays": ["TUE"],
            "pickup_time": "07:45",
        },
    )
    assert response.status_code == 201
    assert Subscription.objects.count() == 2


def test_a_cancelled_route_can_be_started_again(api, student):
    plan, _ = start_plan(api, student)
    api.delete(detail_url(plan))

    response = api.post(SUBSCRIPTIONS, {**ROUTE, **SCHEDULE})
    assert response.status_code == 201


# ---------------------------------------------------------------- isolation


def test_plans_are_isolated_between_students(api, student, other_student):
    plan, _ = start_plan(api, student)

    api.logout_user().login_as(other_student)
    assert api.get(SUBSCRIPTIONS).json() == []
    assert api.get(detail_url(plan)).status_code == 404
    assert api.delete(detail_url(plan)).status_code == 404
    assert api.get(ACTIVE).status_code == 404

    plan.refresh_from_db()
    assert plan.state == domain.SUBSCRIPTION_PENDING


def test_drivers_and_guardians_have_no_subscription_access(
    api, verified_online_driver, guardian_link
):
    for user in (verified_online_driver, guardian_link.user):
        api.logout_user().login_as(user)
        assert api.get(SUBSCRIPTIONS).status_code == 403, user.role
        assert api.post(QUOTE, ROUTE).status_code == 403, user.role


def test_unauthenticated_has_no_access(api, db):
    for url in (SUBSCRIPTIONS, ACTIVE):
        assert api.get(url).status_code == 401


# --------------------------------------------------- a plan covering a ride


def test_an_active_plan_covers_a_matching_ride(api, student, trip):
    plan, payment = start_plan(api, student)
    complete(api, payment)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])

    # The gateway route is refused, because no payment is owed.
    gateway = api.post(f"/api/v1/rides/{ride.public_id}/pay/")
    assert gateway.status_code == 400
    assert "covered by your monthly" in str(gateway.json())

    settled = api.post(f"/api/v1/rides/{ride.public_id}/pay/subscription/")
    assert settled.status_code == 201
    assert settled.json()["state"] == domain.PAYMENT_PAID
    assert settled.json()["method"] == domain.PAYMENT_METHOD_SUBSCRIPTION

    plan.refresh_from_db()
    assert plan.rides_used == 1


def test_a_plan_does_not_cover_a_different_route(api, student, trip):
    """Route matching is on coordinates, so a different place really differs."""
    plan, payment = start_plan(
        api,
        student,
        pickup_address="Jaipur Airport",
        pickup_latitude="26.824200",
        pickup_longitude="75.812200",
        dropoff_address="Chandpole Bazaar",
        dropoff_latitude="26.926600",
        dropoff_longitude="75.808300",
    )
    complete(api, payment)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])

    settled = api.post(f"/api/v1/rides/{ride.public_id}/pay/subscription/")
    assert settled.status_code == 400
    assert "No active plan covers" in str(settled.json())


def test_a_pending_plan_covers_nothing(api, student, trip):
    start_plan(api, student)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])

    assert api.post(f"/api/v1/rides/{ride.public_id}/pay/subscription/").status_code == 400
    # And a normal gateway order is still available.
    assert api.post(f"/api/v1/rides/{ride.public_id}/pay/").status_code == 201


def test_a_plan_with_no_rides_left_covers_nothing(api, student, trip):
    plan, payment = start_plan(api, student, rides_included=1)
    complete(api, payment)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    first = Ride.objects.get(public_id=created.json()["id"])
    assert api.post(f"/api/v1/rides/{first.public_id}/pay/subscription/").status_code == 201

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    second = Ride.objects.get(public_id=created.json()["id"])
    response = api.post(f"/api/v1/rides/{second.public_id}/pay/subscription/")
    assert response.status_code == 400


def test_covering_a_ride_does_not_move_it(api, student, trip):
    plan, payment = start_plan(api, student)
    complete(api, payment)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])
    api.post(f"/api/v1/rides/{ride.public_id}/pay/subscription/")

    ride.refresh_from_db()
    assert ride.state == domain.RIDE_REQUESTED


def test_a_nearby_pin_still_counts_as_the_same_route(api, student, trip):
    """Address wording must not decide pricing; proximity does.

    The plan is created with a different address string and a pin ~50 m away.
    A student should not lose their plan's cover over that.
    """
    plan, payment = start_plan(
        api,
        student,
        pickup_address="Manipal University Jaipur, Gate 1",
        pickup_latitude="26.843500",
        dropoff_address="Vaishali Nagar",
        dropoff_latitude="26.909900",
    )
    complete(api, payment)

    created = api.post("/api/v1/rides/", {"ride_type": "NOW", **trip})
    ride = Ride.objects.get(public_id=created.json()["id"])

    settled = api.post(f"/api/v1/rides/{ride.public_id}/pay/subscription/")
    assert settled.status_code == 201, settled.content


def test_a_plan_without_coordinates_covers_nothing(db, student, requested_ride):
    """A legacy row with no pins must fail closed, not match everything."""
    from payments.models import Subscription

    plan = Subscription.objects.create(
        student=student.student_profile,
        state=domain.SUBSCRIPTION_ACTIVE,
        pickup_address=requested_ride.pickup_address,
        dropoff_address=requested_ride.dropoff_address,
        period_start=timezone.localdate(),
        period_end=timezone.localdate() + timedelta(days=30),
        amount=Decimal("1000.00"),
    )
    assert plan.covers(requested_ride) is False


# ------------------------------------------- the period is in *local* dates


def test_a_plan_covers_a_ride_booked_just_after_local_midnight(db, student, requested_ride):
    """A ride taken at 00:46 IST is on the plan's first day, not the day before.

    `period_start` and `period_end` are local dates — `month_window` builds them
    from `timezone.localdate()`, `expire_due_subscriptions` compares against it,
    and `pickup_time` is documented as "Local time the commute leaves". The
    ride's date has to be local too.

    Taking `.date()` off an aware datetime gives the **UTC** date instead, which
    in IST (UTC+05:30) is a day behind for any pickup between 00:00 and 05:30.
    A plan bought on the 7th therefore stopped covering a ride booked minutes
    into the 7th, and answered "No active plan covers this ride."

    The straddle is explicit rather than clock-dependent: 2026-09-06 19:16 UTC
    **is** 2026-09-07 00:46 IST, so this test exercises the boundary whatever
    time of day it runs — which matters, because the defect it guards was
    reachable for only five and a half hours out of twenty-four and left the
    suite green the rest of the time.
    """
    straddling = datetime(2026, 9, 6, 19, 16, tzinfo=UTC)
    assert straddling.date() == date(2026, 9, 6), "the UTC date is the day before"
    assert timezone.localdate(straddling) == date(2026, 9, 7), "the local date is the 7th"

    # Set the pickup directly: `pickup_at` prefers `scheduled_for`, and going
    # through the API would refuse a time in the past.
    requested_ride.scheduled_for = straddling
    requested_ride.save(update_fields=["scheduled_for", "updated_at"])

    plan = Subscription.objects.create(
        student=student.student_profile,
        state=domain.SUBSCRIPTION_ACTIVE,
        pickup_address=requested_ride.pickup_address,
        pickup_latitude=requested_ride.pickup_latitude,
        pickup_longitude=requested_ride.pickup_longitude,
        dropoff_address=requested_ride.dropoff_address,
        dropoff_latitude=requested_ride.dropoff_latitude,
        dropoff_longitude=requested_ride.dropoff_longitude,
        period_start=date(2026, 9, 7),
        period_end=date(2026, 10, 6),
        amount=Decimal("1000.00"),
    )

    assert plan.covers(requested_ride) is True


def test_a_plan_does_not_cover_the_local_day_after_it_ends(db, student, requested_ride):
    """The same correction at the other end of the period.

    00:46 IST on the 7th is no longer the 6th, so a plan that ended on the 6th
    does not stretch to cover it. Read against the UTC date it would.
    """
    requested_ride.scheduled_for = datetime(2026, 9, 6, 19, 16, tzinfo=UTC)
    requested_ride.save(update_fields=["scheduled_for", "updated_at"])

    plan = Subscription.objects.create(
        student=student.student_profile,
        state=domain.SUBSCRIPTION_ACTIVE,
        pickup_address=requested_ride.pickup_address,
        pickup_latitude=requested_ride.pickup_latitude,
        pickup_longitude=requested_ride.pickup_longitude,
        dropoff_address=requested_ride.dropoff_address,
        dropoff_latitude=requested_ride.dropoff_latitude,
        dropoff_longitude=requested_ride.dropoff_longitude,
        period_start=date(2026, 8, 7),
        period_end=date(2026, 9, 6),
        amount=Decimal("1000.00"),
    )

    assert plan.covers(requested_ride) is False
