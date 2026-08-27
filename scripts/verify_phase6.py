#!/usr/bin/env python3
"""Phase 6 demo-readiness verification.

Where the earlier scripts each prove one phase's feature, this one proves the
**demonstration** works: that a freshly seeded database can be walked, in order,
through the sequence in `docs/MENTOR_DEMO.md` without creating any data by hand.

    Environment    -> health, contract, honest integration reporting
    Seed data      -> every admin screen has rows; none is empty
    Student        -> login, dashboard, book, fare, REQUESTED
    Driver         -> verification, availability, requests, accept, lifecycle
    Student again  -> driver details, tracking, COMPLETED
    Guardian       -> authorised student, active ride, map; then revoked
    SOS            -> raise, records, guardian + admin fan-out
    Payment        -> sandbox settle, PAID, receipt, amount == the ride's fare
    Subscription   -> route, schedule, monthly price, sandbox settle, ACTIVE
    Honesty        -> nothing claims push, SMS, real money or Google Maps

Run it against a seeded backend:

    cd backend/api && ./.venv/bin/python manage.py seed_demo --reset
    cd backend/api && ./.venv/bin/python manage.py runserver &
    python3 scripts/verify_phase6.py

Set STCL_API_BASE_URL to point at a backend on a different port.

This script *mutates* the database — it books rides and raises an alert, which is
the point. Re-run `seed_demo --reset` before a real demo to get back to a clean
state; the last check here reminds you.

Exits non-zero if any check fails.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

API = os.environ.get("STCL_API_BASE_URL", "http://127.0.0.1:8000/api/v1")
PW = "demo-pass-1234"

STUDENT = "+919000000101"
DRIVER = "+919000000202"
ADMIN = "+919000000303"
GUARDIAN = "+919000000404"
PENDING_DRIVER = "+919000000606"

TRIP = {
    "pickup_address": "MUJ - Main Gate",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Vaishali Nagar",
    "dropoff_latitude": "26.909700",
    "dropoff_longitude": "75.742500",
}

results: list[bool] = []


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{API}{path}", data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read().decode()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        try:
            return error.code, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return error.code, raw[:160]
    except urllib.error.URLError as error:
        raise SystemExit(
            f"\nCannot reach the backend at {API}\n  {error}\n\n"
            "Start it with:  make backend\n"
        ) from error


def token(phone):
    status, body = call("POST", "/auth/token/", body={"phone": phone, "password": PW})
    if status != 200:
        raise SystemExit(
            f"\nCould not sign in as {phone} ({status}).\n"
            "Seed the demo accounts first:\n"
            "  cd backend/api && ./.venv/bin/python manage.py seed_demo --reset\n"
        )
    return body["access"]


def check(label, got, want):
    ok = got == want
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label:<56} {got} (want {want})")
    return ok


def note(label, value):
    print(f"         {label:<56} {value}")


def section(title):
    print(f"\n{title}\n{'─' * 78}")


# ═══════════════════════════════════════════════════════════════════════════
section("1. Environment — is this the current application?")

status, health = call("GET", "/health/")
check("the backend answers", status, 200)
check("the database is reachable", health["database"], "ok")
check("demo mode is on", health["demo_mode"], True)
check("the contract is Phase 5's or later", health["contract_version"] >= "0.2.0", True)
note("contract version", health["contract_version"])
note("integrations", health["integrations"])

status, contract = call("GET", "/domain/")
check(
    "every state machine is in the shared contract",
    sorted(k for k in contract if k.endswith("Transitions")),
    [
        "complaintTransitions",
        "paymentTransitions",
        "rideTransitions",
        "sosTransitions",
        "subscriptionTransitions",
        "verificationTransitions",
    ],
)
check("still exactly six ride states", len(contract["rideStates"]), 6)

S = token(STUDENT)
D = token(DRIVER)
G = token(GUARDIAN)
status, session = call("POST", "/admin/login/", body={"phone": ADMIN, "password": PW})
check("the admin panel's own sign-in works", status, 200)
A = session["access"]

# ═══════════════════════════════════════════════════════════════════════════
section("2. Seed data — no admin screen is empty")

status, dashboard = call("GET", "/admin/dashboard/", A)
check("the dashboard loads", status, 200)
check("students are seeded", dashboard["students"]["total"] >= 3, True)
check("a verified driver exists", dashboard["drivers"]["verified"] >= 1, True)
check(
    "a driver awaits verification", dashboard["drivers"]["awaiting_review"] >= 1, True
)
check("a rejected driver exists", dashboard["drivers"]["rejected"] >= 1, True)
check("a ride is under way", dashboard["rides"]["active"] >= 1, True)
check("an open request exists", dashboard["rides"]["requested"] >= 1, True)
check("completed rides exist", dashboard["rides"]["completed"] >= 3, True)
check("a cancelled ride exists", dashboard["rides"]["cancelled"] >= 1, True)
check("revenue is non-zero", float(dashboard["revenue"]["collected"]) > 0, True)
check(
    "a payment awaits settlement", dashboard["revenue"]["payments_pending"] >= 1, True
)
check(
    "a monthly plan is active", dashboard["revenue"]["active_subscriptions"] >= 1, True
)
check("an SOS alert is open", dashboard["sos"]["open"] >= 1, True)
check("a complaint is open", dashboard["complaints"]["OPEN"] >= 1, True)
check("a complaint is in review", dashboard["complaints"]["IN_REVIEW"] >= 1, True)
check("a complaint is resolved", dashboard["complaints"]["RESOLVED"] >= 1, True)
note("revenue", f"INR {dashboard['revenue']['collected']}")

if not all(results[-16:]):
    raise SystemExit(
        "\nThe seeded demo dataset is incomplete, so the rest of this script would\n"
        "report confusing failures. This script consumes the seeded active ride, so\n"
        "it needs a fresh seed on each run:\n\n"
        "  cd backend/api && ./.venv/bin/python manage.py seed_demo --reset\n"
    )

# Every screen the panel offers must return rows, not an empty list.
for label, path in [
    ("verification queue", "/admin/drivers/?awaiting_review=true"),
    ("driver register", "/admin/drivers/"),
    ("student register", "/admin/students/"),
    ("ride register", "/admin/rides/?state=ALL"),
    ("active rides", "/admin/rides/?state=ACTIVE"),
    ("complaint queue", "/admin/complaints/?state=OPEN_ONLY"),
    ("payment ledger", "/admin/payments/"),
    ("SOS queue", "/admin/sos/"),
]:
    status, rows = call("GET", path, A)
    check(f"{label} has rows", len(rows) > 0, True)

# ═══════════════════════════════════════════════════════════════════════════
section("3. Student — login, dashboard, book, fare, REQUESTED")

status, me = call("GET", "/auth/me/", S)
check("the student's role selects their experience", me["role"], "STUDENT")
note("signed in as", me["full_name"])

status, existing = call("GET", "/rides/active/", S)
check("the dashboard shows the seeded ride under way", status, 200)
note("seeded active ride", f"{existing['state']} to {existing['dropoff_address']}")

# The demo books a *fresh* ride, so finish the seeded one first: a student may
# only have one ride in flight at a time.
status, _ = call("POST", f"/driver/rides/{existing['id']}/complete/", D)
check("the seeded ride can be completed to clear the way", status, 200)

status, quote = call("POST", "/rides/quote/", S, TRIP)
check("a fare is quoted before booking", status, 200)
FARE = quote["fare_amount"]
check(
    "the quote is fixed, not surge-priced", quote["breakdown"]["pricing_model"], "FIXED"
)
note("quoted fare", f"INR {FARE} for {quote['distance_km']} km")

status, ride = call("POST", "/rides/", S, {"ride_type": "NOW", **TRIP})
check("the ride is created", status, 201)
RID = ride["id"]
check("it starts REQUESTED", ride["state"], "REQUESTED")
check("the stored fare is the quoted fare", ride["fare_amount"], FARE)
check("no driver is assigned yet", ride["driver"], None)

status, active = call("GET", "/rides/active/", S)
check("the dashboard shows it as the active ride", active["id"], RID)

# ═══════════════════════════════════════════════════════════════════════════
section("4. Driver — verification, availability, requests, accept")

status, profile = call("GET", "/driver/profile/", D)
check("the driver is VERIFIED", profile["verification_state"], "VERIFIED")
check("and may therefore work", profile["can_accept_rides"], True)
note("verified by", profile["verified_by_name"])

status, unverified = call("GET", "/driver/profile/", token(PENDING_DRIVER))
check("the pending driver is not verified", unverified["verification_state"], "PENDING")
check("and cannot accept rides", unverified["can_accept_rides"], False)
status, refused = call(
    "POST", "/driver/availability/", token(PENDING_DRIVER), {"availability": "ONLINE"}
)
check("an unverified driver is refused ONLINE", status, 403)
status, refused = call("POST", f"/driver/requests/{RID}/accept/", token(PENDING_DRIVER))
check("an unverified driver cannot accept a ride", status, 403)

status, availability = call("GET", "/driver/availability/", D)
check("the verified driver is online", availability["is_online"], True)

status, requests = call("GET", "/driver/requests/", D)
check(
    "the new request is in the driver's queue", RID in [r["id"] for r in requests], True
)
row = next(r for r in requests if r["id"] == RID)
check("the request names the student", row["student"]["full_name"], "Sarah Sharma")
check("and shows the fare", row["fare_amount"], FARE)

status, accepted = call("POST", f"/driver/requests/{RID}/accept/", D)
check("the driver accepts", status, 200)
check("the ride is ACCEPTED", accepted["state"], "ACCEPTED")

status, again = call("POST", f"/driver/requests/{RID}/accept/", D)
check("accepting twice is refused", status, 400)

# ═══════════════════════════════════════════════════════════════════════════
section("5. Student — driver details and tracking come from the backend")

status, seen = call("GET", f"/rides/{RID}/", S)
check("the student now sees ACCEPTED", seen["state"], "ACCEPTED")
check("the driver's name is revealed", seen["driver"]["full_name"], "David Kumar")
check("with a contact number", bool(seen["driver"]["phone"]), True)
check("and the vehicle", seen["vehicle"]["registration_number"], "RJ14-CA-2026")
note(
    "driver",
    f"{seen['driver']['full_name']} · {seen['vehicle']['registration_number']}",
)

# The state change came from the database, not from app memory: a fresh token
# re-reading the same ride sees the same thing.
S2 = token(STUDENT)
status, refetched = call("GET", f"/rides/{RID}/", S2)
check(
    "a fresh session reads the same state from the database",
    refetched["state"],
    "ACCEPTED",
)

status, track = call("GET", f"/rides/{RID}/track/", S)
check("tracking is readable", status, 200)
check("but nothing to track before the driver sets off", track["is_trackable"], False)

status, _ = call("POST", f"/driver/rides/{RID}/arriving/", D)
call("POST", f"/driver/rides/{RID}/location/simulate/", D)
status, track = call("GET", f"/rides/{RID}/track/", S)
check("once under way, tracking is live", track["is_trackable"], True)
check("a driver position is present", track["latest"] is not None, True)
check("an ETA is offered", track["eta_minutes"] is not None, True)
check("the ETA names its basis", track["eta_basis"], "ESTIMATE_FIXED_SPEED")
check("the feed is labelled simulated", track["latest"]["is_simulated"], True)
check("a map is drawn", track["map"]["mode"] in {"GOOGLE_STATIC", "CANVAS"}, True)
note("map mode", track["map"]["mode"])
note(
    "tracking",
    f"eta {track['eta_minutes']} min, {track['distance_remaining_km']} km to go",
)

# ═══════════════════════════════════════════════════════════════════════════
section("6. Guardian — read-only, and revocable")

status, students = call("GET", "/guardian/students/", G)
check("the guardian sees the student who authorised them", len(students) >= 1, True)
check("named", students[0]["full_name"], "Sarah Sharma")

status, guardian_rides = call("GET", "/guardian/rides/active/", G)
check(
    "the guardian sees the ride under way",
    RID in [r["id"] for r in guardian_rides],
    True,
)
gride = next(r for r in guardian_rides if r["id"] == RID)
check("with the driver", gride["driver"]["full_name"], "David Kumar")
check("with the vehicle", gride["vehicle"]["registration_number"], "RJ14-CA-2026")
check("and the current state", gride["state"], "DRIVER_ARRIVING")

status, gtrack = call("GET", f"/rides/{RID}/track/", G)
check("the guardian can follow the location", status, 200)
check(
    "the same position the student sees",
    gtrack["latest"]["latitude"],
    track["latest"]["latitude"],
)

# A guardian has no mutating endpoint at all.
for label, method, path, body in [
    ("cancel the ride", "POST", f"/rides/{RID}/cancel/", {}),
    ("accept a ride", "POST", f"/driver/requests/{RID}/accept/", None),
    ("complete the trip", "POST", f"/driver/rides/{RID}/complete/", None),
    ("read the admin dashboard", "GET", "/admin/dashboard/", None),
]:
    status, _ = call(method, path, G, body)
    check(f"a guardian cannot {label}", status in (403, 404), True)

# Revoke live location and the map goes with it.
status, links = call("GET", "/guardians/", S)
LINK = links[0]["id"]
status, revoked = call(
    "PATCH", f"/guardians/{LINK}/", S, {"can_view_live_location": False}
)
check("the student revokes live location", revoked["can_view_live_location"], False)
status, denied = call("GET", f"/rides/{RID}/track/", G)
check("tracking becomes inaccessible", status, 403)
status, still = call("GET", "/guardian/rides/active/", G)
check(
    "but the ride itself is still visible (Phase 3 model intact)", len(still) >= 1, True
)
status, regranted = call(
    "PATCH", f"/guardians/{LINK}/", S, {"can_view_live_location": True}
)
check("re-granting restores it", regranted["can_view_live_location"], True)
status, restored = call("GET", f"/rides/{RID}/track/", G)
check("tracking works again", status, 200)

# ═══════════════════════════════════════════════════════════════════════════
section("7. SOS — recorded and fanned out, but not delivered")

status, alert = call(
    "POST", "/sos/trigger/", S, {"latitude": "26.870000", "longitude": "75.650000"}
)
check("the alert is raised", status, 201)
SOS = alert["id"]
check("it starts TRIGGERED", alert["state"], "TRIGGERED")
check("it carries the ride context", alert["ride_id"], RID)
check("recipients were recorded", alert["alert_count"] >= 3, True)
note("recipients", alert["alert_count"])

# The distinction the UI must make: recorded, not delivered.
check(
    "every delivery row is honest about not being delivered",
    all(row["delivered"] is False for row in alert["alerts"]),
    True,
)
check(
    "each says why",
    all(bool(row["failure_reason"]) for row in alert["alerts"]),
    True,
)
note("delivery reason", alert["alerts"][0]["failure_reason"])
kinds = {row["recipient_kind"] for row in alert["alerts"]}
check(
    "the fan-out reached a contact, a guardian and an admin",
    {"EMERGENCY_CONTACT", "GUARDIAN", "ADMIN"} <= kinds,
    True,
)

status, guardian_inbox = call("GET", "/notifications/", G)
emergency = [n for n in guardian_inbox if n["kind"] == "SOS"]
check("the guardian has an emergency notification record", len(emergency) >= 1, True)
check(
    "nothing claims to have been pushed",
    all(n["pushed_at"] is None for n in guardian_inbox),
    True,
)

status, queue = call("GET", "/admin/sos/", A)
check("the admin's queue shows the alert", SOS in [a["id"] for a in queue], True)
found = next(a for a in queue if a["id"] == SOS)
check("with the student named", found["student_name"], "Sarah Sharma")
check("with the location captured at trigger", found["latitude"], "26.870000")
check("with the ride's state", found["ride_state"], "DRIVER_ARRIVING")

status, before_ride = call("GET", f"/admin/rides/{RID}/", A)
status, ack = call("POST", f"/sos/{SOS}/acknowledge/", A)
check("the admin acknowledges", ack["state"], "ACKNOWLEDGED")
status, after_ride = call("GET", f"/admin/rides/{RID}/", A)
check("the ride is untouched by the alert", after_ride["state"], before_ride["state"])
status, closed = call(
    "POST", f"/sos/{SOS}/resolve/", A, {"note": "Phase 6 verification run."}
)
check("the admin resolves it", closed["state"], "RESOLVED")

# ═══════════════════════════════════════════════════════════════════════════
section("8. Lifecycle to COMPLETED, then payment")

status, started = call("POST", f"/driver/rides/{RID}/start/", D)
check("the trip starts", started["state"], "IN_PROGRESS")
status, refused = call("POST", f"/rides/{RID}/cancel/", S, {"reason": "too late"})
check("a trip under way cannot be cancelled", status, 400)
status, done = call("POST", f"/driver/rides/{RID}/complete/", D)
check("the trip completes", done["state"], "COMPLETED")

# The seeded monthly plan covers the campus->Vaishali route, so this ride has
# nothing to charge. That is the Phase 4 rule, and it is worth asserting.
status, refused = call("POST", f"/rides/{RID}/pay/", S)
check("a plan-covered ride refuses a gateway order", status, 400)

status, covered = call("POST", f"/rides/{RID}/pay/subscription/", S)
check("the plan settles it instead", status, 201)
check("marked PAID", covered["state"], "PAID")
check("by the plan, not a card", covered["method"], "SUBSCRIPTION")
# It carries the fare the plan absorbed, not zero: `payment_amount_positive`
# makes a zero-amount payment impossible, and the covered value is what lets
# reporting show what a plan is worth.
check("recording the fare the plan absorbed", covered["amount"], FARE)
check(
    "through the subscription provider, not a gateway",
    covered["provider"],
    "SUBSCRIPTION",
)
note("settled by plan", f"{covered['reference']}  {covered['method']}")

status, plan_after = call("GET", "/subscriptions/active/", S)
check("the plan's ride count went up", plan_after["rides_used"] >= 1, True)
note(
    "plan usage",
    f"{plan_after['rides_used']} of {plan_after['rides_included']} rides used",
)

# --- now a ride the plan does *not* cover, so the gateway path is exercised.
section("8b. A ride outside the plan — the sandbox gateway path")

OFF_PLAN = {
    "pickup_address": "MUJ - Main Gate",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Jaipur Railway Station",
    "dropoff_latitude": "26.919600",
    "dropoff_longitude": "75.788700",
}
status, quote2 = call("POST", "/rides/quote/", S, OFF_PLAN)
FARE2 = quote2["fare_amount"]
status, ride2 = call("POST", "/rides/", S, {"ride_type": "NOW", **OFF_PLAN})
check("a ride on another route is booked", status, 201)
RID2 = ride2["id"]
call("POST", f"/driver/requests/{RID2}/accept/", D)
call("POST", f"/driver/rides/{RID2}/arriving/", D)
call("POST", f"/driver/rides/{RID2}/start/", D)
status, finished = call("POST", f"/driver/rides/{RID2}/complete/", D)
check("and completed", finished["state"], "COMPLETED")

status, order = call("POST", f"/rides/{RID2}/pay/", S)
check("a checkout opens", status, 201)
PAYMENT = order["payment"]["id"]
check(
    "the amount is the ride's stored fare, not a client's number",
    order["payment"]["amount"],
    FARE2,
)
check("it starts PENDING", order["payment"]["state"], "PENDING")
check("it is a sandbox transaction", order["is_sandbox"], True)
note("provider", f"{order['provider']}  order {order['order_id']}")

status, forged = call(
    "POST",
    f"/payments/{PAYMENT}/verify/",
    S,
    {"razorpay_payment_id": "pay_forged", "razorpay_signature": "0" * 64},
)
check("a forged signature is refused", status, 400)
status, failed = call("GET", f"/payments/{PAYMENT}/", S)
check("and the attempt survives as FAILED", failed["state"], "FAILED")

status, order2 = call("POST", f"/rides/{RID2}/pay/", S)
PAYMENT2 = order2["payment"]["id"]
status, paid = call("POST", f"/payments/{PAYMENT2}/demo-complete/", S)
check("the sandbox completion settles it", paid["state"], "PAID")
check("the amount equals the ride's fare", paid["amount"], FARE2)
check("the server recorded when it verified", bool(paid["verified_at"]), True)
check("a receipt reference exists", bool(paid["reference"]), True)
note("receipt", f"{paid['reference']}  INR {paid['amount']}  {paid['method']}")

status, ride_after = call("GET", f"/rides/{RID2}/", S)
check("paying did not move the ride", ride_after["state"], "COMPLETED")

status, ledger = call("GET", "/admin/payments/", A)
check("the admin ledger shows the payment", PAYMENT2 in [p["id"] for p in ledger], True)
check(
    "the ledger never returns a gateway signature",
    any("razorpay_signature" in row for row in ledger),
    False,
)
states = {row["state"] for row in ledger}
check(
    "the ledger shows both a settlement and a rejection",
    {"PAID", "FAILED"} <= states,
    True,
)

# ═══════════════════════════════════════════════════════════════════════════
section("9. Monthly commute plan")

status, plans = call("GET", "/subscriptions/", S)
check("the seeded plan is listed", len(plans) >= 1, True)
seeded = next((p for p in plans if p["state"] == "ACTIVE"), None)
check("one plan is ACTIVE", seeded is not None, True)
if seeded:
    check(
        "activated by the server, with a timestamp", bool(seeded["activated_at"]), True
    )
    check("it covers a route", bool(seeded["pickup_address"]), True)
    check("on a schedule", bool(seeded["weekdays"]), True)
    note("plan", f"{seeded['schedule_summary']} · INR {seeded['amount']}")
    note("period", f"{seeded['period_start']} .. {seeded['period_end']}")
    note("rides", f"{seeded['rides_used']} used of {seeded['rides_included']}")

status, quote = call(
    "POST",
    "/subscriptions/quote/",
    S,
    {
        "pickup_address": "MUJ - Main Gate",
        "pickup_latitude": "26.843100",
        "pickup_longitude": "75.565100",
        "dropoff_address": "Jaipur Railway Station",
        "dropoff_latitude": "26.919600",
        "dropoff_longitude": "75.788700",
    },
)
check("a monthly price is quoted", status, 200)
check("priced from a fixed model", quote["pricing_model"], "FIXED")
note(
    "monthly quote",
    f"INR {quote['monthly_amount']} for {quote['rides_included']} rides",
)

status, checkout = call(
    "POST",
    "/subscriptions/",
    S,
    {
        "pickup_address": "MUJ - Main Gate",
        "pickup_latitude": "26.843100",
        "pickup_longitude": "75.565100",
        "dropoff_address": "Jaipur Railway Station",
        "dropoff_latitude": "26.919600",
        "dropoff_longitude": "75.788700",
        "weekdays": ["TUE", "THU"],
        "pickup_time": "07:45",
        # Neither of these is a field the serializer accepts — proving it.
        "state": "ACTIVE",
        "amount": "1.00",
    },
)
check("a new plan is created", status, 201)
NEW_PLAN = checkout["subscription"]["id"]
check(
    "PENDING, not ACTIVE, however the client asked",
    checkout["subscription"]["state"],
    "PENDING",
)
check(
    "priced by the server", checkout["subscription"]["amount"], quote["monthly_amount"]
)
NEW_PAYMENT = checkout["order"]["payment"]["id"]
status, settled = call("POST", f"/payments/{NEW_PAYMENT}/demo-complete/", S)
check("the sandbox payment verifies", settled["state"], "PAID")
status, activated = call("GET", f"/subscriptions/{NEW_PLAN}/", S)
check("and the server activates the plan", activated["state"], "ACTIVE")
check("recording when", bool(activated["activated_at"]), True)

# ═══════════════════════════════════════════════════════════════════════════
section("10. Honesty — nothing claims more than it does")

check("payments are sandbox", dashboard["revenue"]["is_sandbox"], True)
status, health = call("GET", "/health/")
for name in ("maps", "payments", "push"):
    note(f"{name} integration", health["integrations"][name])
check(
    "an unconfigured integration reports demo, not configured",
    all(mode in ("demo", "configured") for mode in health["integrations"].values()),
    True,
)

status, inbox = call("GET", "/notifications/", S)
check(
    "no notification claims delivery", all(n["pushed_at"] is None for n in inbox), True
)
note("student notifications", len(inbox))

status, track = call("GET", f"/rides/{RID}/track/", S)
if track["map"]["mode"] == "CANVAS":
    check(
        "without a key, no Google Static URL is produced",
        track["map"]["static_url"],
        None,
    )
    check("and the client is told to draw it itself", track["map"]["is_google"], False)

status, contract = call("GET", "/domain/")
check(
    "rideTransitions is byte-for-byte what Phase 0 locked",
    contract["rideTransitions"],
    {
        "REQUESTED": ["ACCEPTED", "CANCELLED"],
        "ACCEPTED": ["DRIVER_ARRIVING", "CANCELLED"],
        "DRIVER_ARRIVING": ["IN_PROGRESS", "CANCELLED"],
        "IN_PROGRESS": ["COMPLETED"],
        "COMPLETED": [],
        "CANCELLED": [],
    },
)

print(f"\n{'═' * 78}")
failed = [r for r in results if not r]
print(f"{len(results) - len(failed)}/{len(results)} checks passed")
print(
    "\nThis run booked a ride, raised an alert and started a plan. Before a real\n"
    "demo, reset to the clean seeded state:\n"
    "  cd backend/api && ./.venv/bin/python manage.py seed_demo --reset"
)
raise SystemExit(1 if failed else 0)
