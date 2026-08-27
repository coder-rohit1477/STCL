#!/usr/bin/env python3
"""Phase 4 acceptance verification, end to end over HTTP.

Exercises the two flows this phase exists to deliver, plus the security
properties that make them trustworthy:

    Student -> payment -> ride -> driver -> map -> moving driver -> completion
    Student -> subscription -> payment -> ACTIVE subscription

Also checks that a client cannot choose what it pays, cannot mark a payment paid
without a verifying signature, cannot read another student's payments, and that
no payment outcome moves a ride.

    cd backend/api && ./.venv/bin/python manage.py seed_demo --reset --accounts-only
    cd backend/api && ./.venv/bin/python manage.py runserver &
    python3 scripts/verify_phase4.py

`--accounts-only` matters: from Phase 6 a plain `seed_demo` also creates an
ACTIVE monthly plan covering the campus->Vaishali route, and this script books
that exact route. A plan-covered ride correctly refuses a gateway order (400),
which is the behaviour Phase 4 built — so the script needs a database with no
covering plan. `make verify-all` sets this up for you.

Exits non-zero if any check fails.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

API = "http://127.0.0.1:8000/api/v1"
PW = "demo-pass-1234"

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


def token(phone):
    status, body = call("POST", "/auth/token/", body={"phone": phone, "password": PW})
    assert status == 200, (status, body)
    return body["access"]


def check(label, got, want):
    ok = got == want
    results.append(ok)
    print(f"  [{'PASS' if ok else 'FAIL'}] {label:<52} {got} (want {want})")
    return ok


def note(label, value):
    print(f"         {label:<52} {value}")


S = token("+919000000101")
D = token("+919000000202")
G = token("+919000000404")

call(
    "POST",
    "/auth/register/",
    body={
        "phone": "+919000000929",
        "full_name": "Other Payer",
        "role": "STUDENT",
        "password": PW,
        "university_id": "MUJ2427019290",
    },
)
OTHER = token("+919000000929")


# ══════════════ FLOW 1: payment -> ride -> driver -> map -> completion ═══════
print("\n═══ Flow 1: student -> payment -> ride -> driver -> map -> completion ═══")

status, ride = call("POST", "/rides/", S, {"ride_type": "NOW", **TRIP})
check("ride created REQUESTED", ride["state"], "REQUESTED")
RID = ride["id"]
server_fare = ride["fare_amount"]
note("server-side fare", f"INR {server_fare}")

# --- the amount is the server's, not the client's -------------------------
status, order = call("POST", f"/rides/{RID}/pay/", S)
check("payment order opened", status, 201)
check("order amount matches the server fare", order["payment"]["amount"], server_fare)
check("payment starts PENDING", order["payment"]["state"], "PENDING")
check("order is sandbox", order["is_sandbox"], True)
note("provider", order["provider"])
note("order id", order["order_id"])
PAYMENT = order["payment"]["id"]

# Opening twice must not create a second order.
status, again = call("POST", f"/rides/{RID}/pay/", S)
check("re-opening returns the same order", again["payment"]["id"], PAYMENT)

# --- a client cannot mark a payment paid without a real signature ---------
status, _ = call(
    "POST",
    f"/payments/{PAYMENT}/verify/",
    S,
    {"razorpay_payment_id": "pay_forged", "razorpay_signature": "not-a-signature"},
)
check("forged signature refused", status, 400)
status, after_forge = call("GET", f"/payments/{PAYMENT}/", S)
check("forged attempt recorded as FAILED", after_forge["state"], "FAILED")

# A failed payment cannot be re-verified; open a fresh order.
status, order2 = call("POST", f"/rides/{RID}/pay/", S)
check("a new order can be opened after failure", status, 201)
PAYMENT2 = order2["payment"]["id"]

# --- another student cannot touch it -------------------------------------
status, _ = call("GET", f"/payments/{PAYMENT2}/", OTHER)
check("another student cannot read the payment", status, 404)
status, _ = call(
    "POST",
    f"/payments/{PAYMENT2}/verify/",
    OTHER,
    {"razorpay_payment_id": "x", "razorpay_signature": "y"},
)
check("another student cannot verify it", status, 404)
status, rows = call("GET", "/payments/", OTHER)
check("another student's history is empty", len(rows), 0)

# --- a driver has no access to payments ----------------------------------
status, _ = call("GET", "/payments/", D)
check("driver cannot list payments", status, 403)
status, _ = call("GET", "/subscriptions/", D)
check("driver cannot list subscriptions", status, 403)
status, _ = call("GET", "/payments/", G)
check("guardian cannot list payments", status, 403)

# --- complete the payment through the real verification path -------------
status, paid = call("POST", f"/payments/{PAYMENT2}/demo-complete/", S)
check("sandbox completion verified", status, 200)
check("payment is PAID", paid["state"], "PAID")
check("amount unchanged by payment", paid["amount"], server_fare)
check("payment is linked to the ride", paid["ride_id"], RID)
note("gateway payment id", paid["razorpay_payment_id"])
note("verified_at", paid["verified_at"])
note("receipt reference", paid["reference"])

status, _ = call("POST", f"/payments/{PAYMENT2}/demo-complete/", S)
check("a paid payment cannot be paid twice", status, 400)
status, _ = call("POST", f"/rides/{RID}/pay/", S)
check("a paid ride refuses a new order", status, 400)

# --- paying did not move the ride ----------------------------------------
status, ride_after = call("GET", f"/rides/{RID}/", S)
check("ride still REQUESTED after payment", ride_after["state"], "REQUESTED")

# --- driver accepts and drives -------------------------------------------
status, accepted = call("POST", f"/driver/requests/{RID}/accept/", D)
check("driver accepted", accepted["state"], "ACCEPTED")
call("POST", f"/driver/rides/{RID}/arriving/", D)
for _ in range(3):
    call("POST", f"/driver/rides/{RID}/location/simulate/", D)

# --- the map and ETA come from the tracking data -------------------------
status, track = call("GET", f"/rides/{RID}/track/", S)
check("track returns 200", status, 200)
check("map mode is the labelled fallback", track["map"]["mode"], "CANVAS")
check("map does not claim to be Google", track["map"]["is_google"], False)
check("no static URL without a key", track["map"]["static_url"], None)
check("canvas has a pickup point", "x" in track["map"]["canvas"]["pickup"], True)
check("canvas has a driver point", track["map"]["canvas"]["driver"] is not None, True)
check("canvas trail has 3 points", len(track["map"]["canvas"]["trail"]), 3)
check("ETA basis is declared an estimate", track["eta_basis"], "ESTIMATE_FIXED_SPEED")
check("ETA is a number", isinstance(track["eta_minutes"], int), True)
note("eta_minutes", track["eta_minutes"])
note("distance remaining", f"{track['distance_remaining_km']} km")
note("route distance", f"{track['route_distance_km']} km")
first_position = track["latest"]["latitude"], track["latest"]["longitude"]
note("driver position", f"{first_position[0]},{first_position[1]}")

# --- the driver moves, and the map follows -------------------------------
for _ in range(3):
    call("POST", f"/driver/rides/{RID}/location/simulate/", D)
status, moved = call("GET", f"/rides/{RID}/track/", S)
second_position = moved["latest"]["latitude"], moved["latest"]["longitude"]
check("driver position changed", second_position != first_position, True)
check(
    "canvas driver point moved",
    moved["map"]["canvas"]["driver"] != track["map"]["canvas"]["driver"],
    True,
)
check("progress advanced", moved["leg_progress"] > track["leg_progress"], True)
note("driver position now", f"{second_position[0]},{second_position[1]}")
note("eta now", moved["eta_minutes"])

# --- guardian sees the same map from the same source ---------------------
status, gtrack = call("GET", f"/rides/{RID}/track/", G)
check("guardian can track", status, 200)
check(
    "guardian sees the same position",
    (gtrack["latest"]["latitude"], gtrack["latest"]["longitude"]),
    second_position,
)
check("guardian gets a map block", gtrack["map"]["mode"], "CANVAS")
check("guardian gets an ETA", isinstance(gtrack["eta_minutes"], int), True)

# --- revoked guardian loses live tracking -------------------------------
status, links = call("GET", "/guardians/", S)
LINK = links[0]["id"]
call("PATCH", f"/guardians/{LINK}/", S, {"can_view_live_location": False})
status, _ = call("GET", f"/rides/{RID}/track/", G)
check("revoked guardian cannot track", status, 403)
call("PATCH", f"/guardians/{LINK}/", S, {"can_view_live_location": True})
status, _ = call("GET", f"/rides/{RID}/track/", G)
check("re-granted guardian can track", status, 200)

# --- complete the ride; the payment stays attached ----------------------
call("POST", f"/driver/rides/{RID}/start/", D)
status, done = call("POST", f"/driver/rides/{RID}/complete/", D)
check("ride COMPLETED", done["state"], "COMPLETED")
status, payment_after = call("GET", f"/payments/{PAYMENT2}/", S)
check("payment still PAID after completion", payment_after["state"], "PAID")
check("payment still linked to the ride", payment_after["ride_id"], RID)


# ══════════════ FLOW 2: subscription -> payment -> ACTIVE ═══════════════════
print("\n═══ Flow 2: student -> subscription -> payment -> ACTIVE plan ═══")

# This script deliberately leaves a plan ACTIVE at the end so the demo and the
# psql proof have something to look at. That makes a second run start dirty, so
# clear the student's open plans first — through the API, using the same
# cancellation endpoint a student would.
status, existing = call("GET", "/subscriptions/", S)
cleared = 0
if status == 200:
    for plan in existing:
        if plan["state"] in {"PENDING", "ACTIVE"}:
            call("DELETE", f"/subscriptions/{plan['id']}/", S)
            cleared += 1
if cleared:
    note("cleared plans from an earlier run", cleared)
status, _ = call("GET", "/subscriptions/active/", S)
check("no active plan at the start", status, 404)

status, quote = call(
    "POST",
    "/subscriptions/quote/",
    S,
    {**TRIP, "rides_included": 40},
)
check("monthly quote returned", status, 200)
check("pricing model is FIXED", quote["pricing_model"], "FIXED")
note("per-ride fare", f"INR {quote['per_ride_fare']}")
note("undiscounted", f"INR {quote['undiscounted']}")
note("monthly amount", f"INR {quote['monthly_amount']}")
note("discount", f"{quote['discount_percent']}%")

status, _ = call("POST", "/subscriptions/", S, {**TRIP, "weekdays": [], "pickup_time": "08:30"})
check("empty schedule refused", status, 400)
status, _ = call(
    "POST",
    "/subscriptions/",
    S,
    {**TRIP, "weekdays": ["FUNDAY"], "pickup_time": "08:30"},
)
check("invalid weekday refused", status, 400)

status, checkout = call(
    "POST",
    "/subscriptions/",
    S,
    {**TRIP, "weekdays": ["MON", "WED", "FRI"], "pickup_time": "08:30"},
)
check("subscription created", status, 201)
plan = checkout["subscription"]
SUB = plan["id"]
SUB_PAYMENT = checkout["order"]["payment"]["id"]
check("plan starts PENDING, not ACTIVE", plan["state"], "PENDING")
check("plan amount matches the quote", plan["amount"], quote["monthly_amount"])
check("schedule stored week-ordered", plan["weekdays"], ["MON", "WED", "FRI"])
note("schedule", plan["schedule_summary"])
note("period", f"{plan['period_start']} .. {plan['period_end']}")

status, _ = call("GET", "/subscriptions/active/", S)
check("no active plan before payment", status, 404)

status, _ = call(
    "POST",
    f"/payments/{SUB_PAYMENT}/verify/",
    S,
    {"razorpay_payment_id": "pay_x", "razorpay_signature": "bad"},
)
check("plan payment rejects a forged signature", status, 400)
status, still = call("GET", f"/subscriptions/{SUB}/", S)
check("plan still PENDING after failed payment", still["state"], "PENDING")

status, checkout2 = call(
    "POST",
    "/subscriptions/",
    S,
    {
        "pickup_address": "MUJ - Hostel Block",
        "pickup_latitude": "26.840500",
        "pickup_longitude": "75.562300",
        "dropoff_address": "Jaipur Railway Station",
        "dropoff_latitude": "26.919700",
        "dropoff_longitude": "75.788700",
        "weekdays": ["TUE", "THU"],
        "pickup_time": "07:45",
    },
)
check("a second plan on a different route is allowed", status, 201)
SUB2 = checkout2["subscription"]["id"]
SUB2_PAYMENT = checkout2["order"]["payment"]["id"]

status, activated = call("POST", f"/payments/{SUB2_PAYMENT}/demo-complete/", S)
check("plan payment verified", activated["state"], "PAID")
status, active = call("GET", f"/subscriptions/{SUB2}/", S)
check("plan is now ACTIVE", active["state"], "ACTIVE")
check("activated_at recorded", active["activated_at"] is not None, True)
status, current = call("GET", "/subscriptions/active/", S)
check("active plan endpoint finds it", current["id"], SUB2)
note("rides remaining", current["rides_remaining"])

status, _ = call(
    "POST",
    "/subscriptions/",
    S,
    {
        "pickup_address": "MUJ - Hostel Block",
        "pickup_latitude": "26.840500",
        "pickup_longitude": "75.562300",
        "dropoff_address": "Jaipur Railway Station",
        "dropoff_latitude": "26.919700",
        "dropoff_longitude": "75.788700",
        "weekdays": ["TUE"],
        "pickup_time": "07:45",
    },
)
check("duplicate plan on the same route refused", status, 400)

status, rows = call("GET", "/subscriptions/", OTHER)
check("plans are isolated between students", len(rows), 0)
status, _ = call("GET", f"/subscriptions/{SUB2}/", OTHER)
check("another student cannot read the plan", status, 404)

# --- an active plan can cover a ride, with no gateway --------------------
status, covered_ride = call(
    "POST",
    "/rides/",
    S,
    {
        "ride_type": "NOW",
        "pickup_address": "MUJ - Hostel Block",
        "pickup_latitude": "26.840500",
        "pickup_longitude": "75.562300",
        "dropoff_address": "Jaipur Railway Station",
        "dropoff_latitude": "26.919700",
        "dropoff_longitude": "75.788700",
    },
)
CRID = covered_ride["id"]
status, _ = call("POST", f"/rides/{CRID}/pay/", S)
check("a covered ride refuses a gateway order", status, 400)
status, covered_payment = call("POST", f"/rides/{CRID}/pay/subscription/", S)
check("plan settles the ride", covered_payment["state"], "PAID")
check("settled by SUBSCRIPTION method", covered_payment["method"], "SUBSCRIPTION")
status, used = call("GET", f"/subscriptions/{SUB2}/", S)
check("plan ride count incremented", used["rides_used"], 1)

# --- cancellation -------------------------------------------------------
status, cancelled = call("DELETE", f"/subscriptions/{SUB}/", S)
check("a pending plan can be cancelled", cancelled["state"], "CANCELLED")
status, _ = call("DELETE", f"/subscriptions/{SUB}/", S)
check("cancelling twice refused", status, 400)

# --- payment history ----------------------------------------------------
status, history = call("GET", "/payments/", S)
check("history lists every payment", len(history) >= 4, True)
states = {row["state"] for row in history}
check("history shows both PAID and FAILED", {"PAID", "FAILED"} <= states, True)
note("payments in history", len(history))

# --- notifications ------------------------------------------------------
status, inbox = call("GET", "/notifications/", S)
titles = {row["title"] for row in inbox}
check("payment success notified", "Payment successful" in titles, True)
check("payment failure notified", "Payment failed" in titles, True)
check("plan activation notified", "Monthly plan active" in titles, True)
check(
    "nothing claims to have been pushed",
    all(row["pushed_at"] is None for row in inbox),
    True,
)

# --- the ride contract is untouched -------------------------------------
status, contract = call("GET", "/domain/", S)
check(
    "rideTransitions unchanged by Phase 4",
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
check(
    "no ARRIVED ride state was introduced",
    "ARRIVED" in [s["value"] for s in contract["rideStates"]],
    False,
)

# Deliberately leave SUB2 ACTIVE: it is a usable plan for the demo, and it lets
# a direct database read confirm an active subscription row after this run.

print(f"\n{'═' * 68}")
failed = [r for r in results if not r]
print(f"{len(results) - len(failed)}/{len(results)} checks passed")
print(f"  ride id     {RID}")
print(f"  payment id  {PAYMENT2}")
print(f"  plan id     {SUB2}")
raise SystemExit(1 if failed else 0)
