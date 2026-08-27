#!/usr/bin/env python3
"""Phase 5 acceptance verification, end to end over HTTP.

Walks the exact flow the phase was specified against:

    Driver   -> register + documents -> PENDING
    Admin    -> login -> Driver Verification -> approve
    Driver   -> refresh -> VERIFIED -> ONLINE
    Student  -> book ride -> driver accepts
    Admin    -> Rides -> sees the active ride with student, driver, vehicle, state
    Student  -> SOS
    Admin    -> SOS -> sees the active emergency

and then the parts that must *not* work: a student token on an admin endpoint, a
driver verifying themselves, an admin marking a payment paid, a complaint moving
a ride.

    cd backend/api && ./.venv/bin/python manage.py seed_demo
    cd backend/api && ./.venv/bin/python manage.py runserver &
    python3 scripts/verify_phase5.py

Set STCL_API_BASE_URL to point at a backend on a different port.

Exits non-zero if any check fails.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid

#: Where the backend is. Overridable so a run can target a server on another
#: port without editing this file — useful when :8000 is already taken.
API = os.environ.get("STCL_API_BASE_URL", "http://127.0.0.1:8000/api/v1")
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
    print(f"  [{'PASS' if ok else 'FAIL'}] {label:<54} {got} (want {want})")
    return ok


def note(label, value):
    print(f"         {label:<54} {value}")


def section(title):
    print(f"\n{title}")
    print("─" * 68)


# A fresh driver each run, so the flow starts from a genuinely unverified state
# rather than from whatever a previous run left behind.
SUFFIX = uuid.uuid4().hex[:6]
NEW_DRIVER_PHONE = f"+9199{SUFFIX[:8]}"

# ═══════════════════════════════════════════════════════════════════════════
section("1. Admin login — no more pasted tokens")

status, session = call(
    "POST", "/admin/login/", body={"phone": "+919000000303", "password": PW}
)
check("admin signs in with phone + password", status, 200)
check("the session names the admin", session["user"]["role"], "ADMIN")
A = session["access"]
REFRESH = session["refresh"]

status, refreshed = call("POST", "/auth/token/refresh/", body={"refresh": REFRESH})
check("the refresh token works on the shared endpoint", status, 200)

status, refused = call(
    "POST", "/admin/login/", body={"phone": "+919000000101", "password": PW}
)
check("a student cannot sign in to the panel", status, 403)
check("and receives no token at all", "access" in (refused or {}), False)

status, wrong = call(
    "POST", "/admin/login/", body={"phone": "+919000000303", "password": "nope-nope"}
)
check("a wrong password is refused", status, 403)

S = token("+919000000101")
for path in ("/admin/dashboard/", "/admin/drivers/", "/admin/rides/", "/admin/sos/"):
    status, _ = call("GET", path, S)
    check(f"a student token is refused on {path}", status, 403)

# ═══════════════════════════════════════════════════════════════════════════
section("2. Driver registration and document submission -> PENDING")

status, registered = call(
    "POST",
    "/auth/register/",
    body={
        "phone": NEW_DRIVER_PHONE,
        "full_name": f"Verify Me {SUFFIX}",
        "role": "DRIVER",
        "password": PW,
        "licence_number": f"RJ14-2026-{SUFFIX}",
    },
)
check("a driver registers", status, 201)
ND = token(NEW_DRIVER_PHONE)

status, fresh = call("GET", "/driver/profile/", ND)
check("a fresh driver starts PENDING", fresh["verification_state"], "PENDING")
check("with nothing submitted", fresh["has_submitted_documents"], False)

status, blocked = call("POST", "/driver/availability/", ND, {"availability": "ONLINE"})
check("an unverified driver cannot go online", status, 403)

status, submitted = call(
    "POST",
    "/driver/documents/",
    ND,
    {
        "licence_number": f"RJ14-2026-{SUFFIX}",
        "identity_number": f"AADHAAR-{SUFFIX}",
        # Neither of these is a field the serializer accepts — proving it.
        "verification_state": "VERIFIED",
        "is_online": True,
    },
)
check("documents are accepted", status, 200)
check("the driver is still PENDING", submitted["verification_state"], "PENDING")
check("a driver cannot verify themselves", submitted["is_verified"], False)
check("nor put themselves online", submitted["is_online"], False)
check("documents are now on file", submitted["has_submitted_documents"], True)
DRIVER_ID = submitted["id"]

status, vehicle = call(
    "POST",
    "/driver/vehicle/",
    ND,
    {
        "registration_number": f"RJ14-CZ-{SUFFIX[:4]}",
        "make": "Tata",
        "model": "Tigor",
        "colour": "Blue",
        "verification_state": "VERIFIED",
    },
)
check("a vehicle is registered", status, 201)
check("its RC starts PENDING", vehicle["verification_state"], "PENDING")

# ═══════════════════════════════════════════════════════════════════════════
section("3. Admin reviews the documents and approves")

status, queue = call("GET", "/admin/drivers/?awaiting_review=true", A)
check(
    "the driver is in the verification queue",
    DRIVER_ID in [r["id"] for r in queue],
    True,
)
note("drivers awaiting review", len(queue))

status, detail = call("GET", f"/admin/drivers/{DRIVER_ID}/", A)
kinds = [d["kind"] for d in detail["documents"]]
check("three documents are reviewable", kinds, ["LICENCE", "IDENTITY", "VEHICLE_RC"])
check(
    "the licence reference is shown",
    detail["documents"][0]["reference"],
    f"RJ14-2026-{SUFFIX}",
)
check(
    "a missing scan is reported honestly, not implied",
    detail["documents"][0]["has_file"],
    False,
)

status, refused = call("POST", f"/admin/drivers/{DRIVER_ID}/approve/", S)
check("a student cannot approve a driver", status, 403)
status, refused = call("POST", f"/admin/drivers/{DRIVER_ID}/approve/", ND)
check("a driver cannot approve themselves", status, 403)

status, approved = call("POST", f"/admin/drivers/{DRIVER_ID}/approve/", A)
check("the admin approves", status, 200)
check("the driver is VERIFIED", approved["verification_state"], "VERIFIED")
check("the auditor is recorded", approved["verified_by_name"], "Asha Menon")
check("approving does not put them online", approved["is_online"], False)
check(
    "the RC is verified with them",
    approved["vehicle"]["verification_state"],
    "VERIFIED",
)

status, again = call("POST", f"/admin/drivers/{DRIVER_ID}/approve/", A)
check("approving twice is refused", status, 400)

status, queue = call("GET", "/admin/drivers/?awaiting_review=true", A)
check("the driver has left the queue", DRIVER_ID in [r["id"] for r in queue], False)

# ═══════════════════════════════════════════════════════════════════════════
section("4. Driver refreshes -> VERIFIED -> ONLINE")

status, mine = call("GET", "/driver/profile/", ND)
check("the driver sees VERIFIED", mine["verification_state"], "VERIFIED")
status, online = call("POST", "/driver/availability/", ND, {"availability": "ONLINE"})
check("the driver can now go online", status, 200)
check("and can accept rides", online["can_accept_rides"], True)

# ═══════════════════════════════════════════════════════════════════════════
section("5. Student books a ride, the new driver accepts")

status, ride = call("POST", "/rides/", S, {"ride_type": "NOW", **TRIP})
check("the ride is booked", status, 201)
RID = ride["id"]

status, accepted = call("POST", f"/driver/requests/{RID}/accept/", ND)
check("the newly verified driver accepts", status, 200)
check("the ride is ACCEPTED", accepted["state"], "ACCEPTED")

# ═══════════════════════════════════════════════════════════════════════════
section("6. Admin ride monitoring")

status, active = call("GET", "/admin/rides/?state=ACTIVE", A)
row = next((r for r in active if r["id"] == RID), None)
check("the active ride is in the admin register", row is not None, True)
check("with the student", row["student_name"], "Sarah Sharma")
check("with the driver", row["driver_name"], f"Verify Me {SUFFIX}")
check("with the vehicle", row["vehicle_registration"], f"RJ14-CZ-{SUFFIX[:4]}")
check("with the state", row["state"], "ACCEPTED")
check("marked active", row["is_active"], True)

status, requested = call("GET", "/admin/rides/?state=REQUESTED", A)
check(
    "a REQUESTED ride is not counted as active",
    RID in [r["id"] for r in requested],
    False,
)

# Move the ride under way and give it a position, so the map has something real.
call("POST", f"/driver/rides/{RID}/arriving/", ND)
call("POST", f"/driver/rides/{RID}/start/", ND)
call("POST", f"/driver/rides/{RID}/location/simulate/", ND)

status, detail = call("GET", f"/admin/rides/{RID}/", A)
check("the ride detail loads", status, 200)
check("state is IN_PROGRESS", detail["state"], "IN_PROGRESS")
check("the licence is shown", detail["licence_number"], f"RJ14-2026-{SUFFIX}")
check("a distance is reported", detail["distance_km"] is not None, True)
check("an ETA is reported", detail["eta_minutes"] is not None, True)
check("the ETA names its basis", detail["eta_basis"], "ESTIMATE_FIXED_SPEED")
check("a driver location is present", detail["latest_location"] is not None, True)
check("a map is present", detail["map"]["mode"] in {"GOOGLE_STATIC", "CANVAS"}, True)
note("map mode", detail["map"]["mode"])
note(
    "ETA",
    f"{detail['eta_minutes']} min, {detail['distance_remaining_km']} km remaining",
)

status, student_view = call("GET", f"/rides/{RID}/track/", S)
check(
    "the admin sees the same position the student sees",
    detail["latest_location"]["latitude"],
    student_view["latest"]["latitude"],
)
check("and the same ETA", detail["eta_minutes"], student_view["eta_minutes"])

status, _ = call("POST", f"/admin/rides/{RID}/", A, {"state": "COMPLETED"})
check("there is no admin path that moves a ride", status, 405)

# ═══════════════════════════════════════════════════════════════════════════
section("7. Student raises SOS, the admin sees it")

status, alert = call(
    "POST", "/sos/trigger/", S, {"latitude": "26.870000", "longitude": "75.650000"}
)
check("the alert is raised", status, 201)
SOS_ID = alert["id"]
check("it starts TRIGGERED", alert["state"], "TRIGGERED")
check("it carries the ride context", alert["ride_id"], RID)

status, open_alerts = call("GET", "/admin/sos/", A)
found = next((a for a in open_alerts if a["id"] == SOS_ID), None)
check("the admin sees the active emergency", found is not None, True)
check("with the student named", found["student_name"], "Sarah Sharma")
check("with a location", found["latitude"], "26.870000")
check("with the ride state", found["ride_state"], "IN_PROGRESS")
note("recipients alerted", found["alert_count"])

status, acknowledged = call("POST", f"/sos/{SOS_ID}/acknowledge/", A)
check("the admin acknowledges", acknowledged["state"], "ACKNOWLEDGED")

status, ride_after_sos = call("GET", f"/admin/rides/{RID}/", A)
check("an SOS never moves the ride", ride_after_sos["state"], "IN_PROGRESS")

status, resolved = call(
    "POST", f"/sos/{SOS_ID}/resolve/", A, {"note": "Verification run."}
)
check("the admin resolves", resolved["state"], "RESOLVED")

# ═══════════════════════════════════════════════════════════════════════════
section("8. Complaint handling")

call("POST", f"/driver/rides/{RID}/complete/", ND)

status, complaint = call(
    "POST",
    "/complaints/",
    S,
    {
        "subject": "Verification run complaint",
        "description": "Filed by scripts/verify_phase5.py.",
        "ride_id": RID,
        "state": "RESOLVED",
    },
)
check("a student files a complaint", status, 201)
CID = complaint["id"]
check("it starts OPEN whatever the client sent", complaint["state"], "OPEN")

status, refused = call("GET", "/admin/complaints/", S)
check("a student cannot read the admin queue", status, 403)
status, refused = call(
    "POST", f"/admin/complaints/{CID}/state/", S, {"state": "RESOLVED"}
)
check("a student cannot move their own complaint", status, 403)

status, queue = call("GET", "/admin/complaints/?state=OPEN_ONLY", A)
check("the admin sees it in the open queue", CID in [c["id"] for c in queue], True)

status, reviewing = call(
    "POST", f"/admin/complaints/{CID}/state/", A, {"state": "IN_REVIEW"}
)
check("the admin starts reviewing", reviewing["state"], "IN_REVIEW")

status, noreason = call(
    "POST", f"/admin/complaints/{CID}/state/", A, {"state": "RESOLVED"}
)
check("closing without a response is refused", status, 400)

status, closed = call(
    "POST",
    f"/admin/complaints/{CID}/state/",
    A,
    {"state": "RESOLVED", "response": "Checked by the verification run."},
)
check("the admin resolves it", closed["state"], "RESOLVED")
check(
    "with a response the student can read",
    closed["admin_response"],
    "Checked by the verification run.",
)
check("and the handler recorded", closed["handled_by_name"], "Asha Menon")

status, mine = call("GET", f"/complaints/{CID}/", S)
check(
    "the student sees the response",
    mine["admin_response"],
    "Checked by the verification run.",
)

status, ride_after = call("GET", f"/admin/rides/{RID}/", A)
check("a complaint never moves the ride", ride_after["state"], "COMPLETED")

status, reopened = call(
    "POST", f"/admin/complaints/{CID}/state/", A, {"state": "IN_REVIEW"}
)
check("a resolved complaint cannot be reopened", status, 400)

# ═══════════════════════════════════════════════════════════════════════════
section("9. Dashboard — real figures, not constants")

status, dashboard = call("GET", "/admin/dashboard/", A)
check("the dashboard loads", status, 200)
check(
    "every section is present",
    set(dashboard),
    {"students", "drivers", "rides", "revenue", "sos", "complaints", "generated_at"},
)
check("students are counted", dashboard["students"]["total"] >= 1, True)
check("the new driver is counted verified", dashboard["drivers"]["verified"] >= 1, True)
check("rides are counted", dashboard["rides"]["completed"] >= 1, True)
check("revenue reports a currency", dashboard["revenue"]["currency"], "INR")
check("revenue is honest about sandbox", dashboard["revenue"]["is_sandbox"], True)
check(
    "the resolved complaint is counted", dashboard["complaints"]["RESOLVED"] >= 1, True
)
check("the resolved alert is counted", dashboard["sos"]["resolved"] >= 1, True)
note(
    "students / drivers",
    f"{dashboard['students']['total']} / {dashboard['drivers']['total']}",
)
note(
    "rides active / completed",
    f"{dashboard['rides']['active']} / {dashboard['rides']['completed']}",
)
note("revenue collected", f"INR {dashboard['revenue']['collected']}")
note("open SOS", dashboard["sos"]["open"])

# The counts must actually move. Rejecting a second driver proves the figures
# are aggregates rather than a fixture.
status, second = call(
    "POST",
    "/auth/register/",
    body={
        "phone": f"+9198{SUFFIX[:8]}",
        "full_name": f"Reject Me {SUFFIX}",
        "role": "DRIVER",
        "password": PW,
        "licence_number": f"RJ14-2027-{SUFFIX}",
    },
)
SD = token(f"+9198{SUFFIX[:8]}")
status, sd_profile = call(
    "POST", "/driver/documents/", SD, {"licence_number": f"RJ14-2027-{SUFFIX}"}
)
SECOND_ID = sd_profile["id"]

status, before = call("GET", "/admin/dashboard/", A)
status, refused = call("POST", f"/admin/drivers/{SECOND_ID}/reject/", A, {"reason": ""})
check("rejecting without a reason is refused", status, 400)
status, rejected = call(
    "POST",
    f"/admin/drivers/{SECOND_ID}/reject/",
    A,
    {"reason": "Verification run — no real documents submitted."},
)
check("the admin rejects with a reason", rejected["verification_state"], "REJECTED")
status, after = call("GET", "/admin/dashboard/", A)
check(
    "the dashboard's pending count moved",
    after["drivers"]["pending"] < before["drivers"]["pending"],
    True,
)
check(
    "the rejected count moved",
    after["drivers"]["rejected"] > before["drivers"]["rejected"],
    True,
)

status, sd_after = call("GET", "/driver/profile/", SD)
check(
    "the rejected driver sees the reason",
    "no real documents" in sd_after["rejection_reason"],
    True,
)
status, resubmitted = call(
    "POST", "/driver/documents/", SD, {"identity_number": "AADHAAR-RETRY"}
)
check("a rejected driver can resubmit", resubmitted["verification_state"], "PENDING")
check("and the stale reason is cleared", resubmitted["rejection_reason"], "")

# ═══════════════════════════════════════════════════════════════════════════
section("10. Registers, and what an admin still cannot do")

status, students = call("GET", "/admin/students/", A)
check("the student register loads", status, 200)
check(
    "Sarah is listed", "MUJ2427010101" in [s["university_id"] for s in students], True
)

status, searched = call("GET", "/admin/students/?search=MUJ2427010101", A)
check("the register is searchable", len(searched), 1)

status, payments = call("GET", "/admin/payments/", A)
check("the payment ledger is readable", status, 200)
check(
    "the ledger never returns a gateway signature",
    any("razorpay_signature" in row for row in payments),
    False,
)
status, _ = call("POST", "/admin/payments/", A, {"amount": "1.00"})
check("an admin cannot write a payment", status, 405)

status, contract = call("GET", "/domain/", A)
check(
    "rideTransitions unchanged by Phase 5",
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
    "sosTransitions unchanged by Phase 5",
    contract["sosTransitions"],
    {
        "TRIGGERED": ["ACKNOWLEDGED", "RESOLVED"],
        "ACKNOWLEDGED": ["RESOLVED"],
        "RESOLVED": [],
    },
)
check(
    "verificationTransitions are in the contract",
    contract["verificationTransitions"],
    {"PENDING": ["VERIFIED", "REJECTED"], "VERIFIED": [], "REJECTED": ["PENDING"]},
)
check(
    "complaintTransitions are in the contract",
    contract["complaintTransitions"],
    {
        "OPEN": ["IN_REVIEW", "RESOLVED", "DISMISSED"],
        "IN_REVIEW": ["RESOLVED", "DISMISSED"],
        "RESOLVED": [],
        "DISMISSED": [],
    },
)

print(f"\n{'═' * 68}")
failed = [r for r in results if not r]
print(f"{len(results) - len(failed)}/{len(results)} checks passed")
print("  admin        +919000000303")
print(f"  new driver   {NEW_DRIVER_PHONE}  (VERIFIED, online)")
print(f"  ride id      {RID}")
print(f"  complaint id {CID}")
raise SystemExit(1 if failed else 0)
