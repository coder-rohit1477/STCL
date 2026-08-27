#!/usr/bin/env python3
"""Phase 3 acceptance verification, end to end over HTTP.

Checks the guardian permission model, SOS fan-out, isolation, and — most
importantly — that an SOS never moves a ride.

    cd backend/api && ./.venv/bin/python manage.py seed_demo --reset-rides
    cd backend/api && ./.venv/bin/python manage.py runserver &
    python3 scripts/verify_phase3.py

Exits non-zero if any check fails.
"""

import json
import urllib.error
import urllib.request

API = "http://127.0.0.1:8000/api/v1"
PW = "demo-pass-1234"


def call(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{API}{path}", data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as response:
            raw = response.read().decode()
            return response.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        try:
            return error.code, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return error.code, raw[:120]


def token(phone):
    status, body = call("POST", "/auth/token/", body={"phone": phone, "password": PW})
    assert status == 200, (status, body)
    return body["access"]


def check(label, got, want):
    ok = "PASS" if got == want else "FAIL"
    print(f"  [{ok}] {label:<50} {got} (want {want})")
    return got == want


S = token("+919000000101")
D = token("+919000000202")
A = token("+919000000303")
G = token("+919000000404")

# A guardian with no links at all.
call(
    "POST",
    "/auth/register/",
    body={
        "phone": "+919000000919",
        "full_name": "Unlinked Guardian",
        "role": "GUARDIAN",
        "password": PW,
    },
)
NG = token("+919000000919")

TRIP = {
    "ride_type": "NOW",
    "pickup_address": "MUJ - Main Gate",
    "pickup_latitude": "26.843100",
    "pickup_longitude": "75.565100",
    "dropoff_address": "Vaishali Nagar",
    "dropoff_latitude": "26.909700",
    "dropoff_longitude": "75.742500",
}

results = []

# --- Set up a ride under way, with location pings -------------------------
_, ride = call("POST", "/rides/", S, TRIP)
RID = ride["id"]
call("POST", f"/driver/requests/{RID}/accept/", D)
call("POST", f"/driver/rides/{RID}/arriving/", D)
for _ in range(3):
    call("POST", f"/driver/rides/{RID}/location/simulate/", D)

print("\n== guardian link permissions are the STUDENT's to set ==")
_, links = call("GET", "/guardians/", S)
GID = links[0]["id"]
print(f"  link {GID} -> {links[0]['full_name']} ({links[0]['relationship']})")

status, _ = call("PATCH", f"/guardians/{GID}/", G, {"can_view_live_location": True})
results.append(check("guardian cannot edit own permissions", status, 403))

print("\n== revoking live-location removes tracking, keeps ride detail ==")
status, _ = call("PATCH", f"/guardians/{GID}/", S, {"can_view_live_location": False})
results.append(check("student revokes live-location", status, 200))
status, _ = call("GET", f"/rides/{RID}/track/", G)
results.append(check("guardian track after revoke", status, 403))
status, _ = call("GET", f"/rides/{RID}/", G)
results.append(check("guardian ride detail still readable", status, 200))

status, _ = call("PATCH", f"/guardians/{GID}/", S, {"can_view_live_location": True})
status, _ = call("GET", f"/rides/{RID}/track/", G)
results.append(check("guardian track after re-granting", status, 200))

print("\n== turning off ride notifications stops the fan-out ==")
call("PATCH", f"/guardians/{GID}/", S, {"receives_ride_notifications": False})
_, before = call("GET", "/notifications/", G)
call("POST", f"/driver/rides/{RID}/arrived/", D)
_, after = call("GET", "/notifications/", G)
results.append(check("guardian got no ride notification", len(after), len(before)))
call("PATCH", f"/guardians/{GID}/", S, {"receives_ride_notifications": True})

print("\n== revoking the link entirely ==")
status, _ = call("DELETE", f"/guardians/{GID}/", S)
results.append(check("student revokes the link", status, 204))
status, _ = call("GET", f"/rides/{RID}/", G)
results.append(check("ex-guardian cannot read the ride", status, 404))
status, _ = call("GET", f"/rides/{RID}/track/", G)
results.append(check("ex-guardian cannot track", status, 404))
status, body = call("GET", "/guardian/rides/active/", G)
results.append(check("ex-guardian sees no active rides", len(body), 0))

print("\n== unlinked guardian is blind ==")
for label, path in [
    ("ride detail", f"/rides/{RID}/"),
    ("ride track", f"/rides/{RID}/track/"),
]:
    status, _ = call("GET", path, NG)
    results.append(check(f"unlinked guardian {label}", status, 404))
status, body = call("GET", "/guardian/rides/active/", NG)
results.append(check("unlinked guardian active rides", len(body), 0))

print("\n== re-authorising restores access ==")
status, link = call(
    "POST", "/guardians/", S, {"phone": "+919000000404", "relationship": "Mother"}
)
results.append(check("student re-authorises guardian", status, 201))
status, _ = call("GET", f"/rides/{RID}/track/", G)
results.append(check("guardian can track again", status, 200))
status, _ = call(
    "POST", "/guardians/", S, {"phone": "+919000000404", "relationship": "Mother"}
)
results.append(check("duplicate authorisation refused", status, 400))
status, _ = call("POST", "/guardians/", S, {"phone": "+910000000000"})
results.append(check("unknown phone refused", status, 400))
status, _ = call("POST", "/guardians/", S, {"phone": "+919000000202"})
results.append(check("non-guardian account refused", status, 400))

print("\n== the ride lifecycle is untouched by any of it ==")
_, ride_now = call("GET", f"/rides/{RID}/", S)
results.append(
    check("ride still DRIVER_ARRIVING", ride_now["state"], "DRIVER_ARRIVING")
)
status, started = call("POST", f"/driver/rides/{RID}/start/", D)
results.append(
    check("driver can still start the trip", started["state"], "IN_PROGRESS")
)
status, done = call("POST", f"/driver/rides/{RID}/complete/", D)
results.append(check("driver can still complete", done["state"], "COMPLETED"))

print("\n== SOS during a live ride never moves the ride ==")
_, ride2 = call("POST", "/rides/", S, TRIP)
R2 = ride2["id"]
call("POST", f"/driver/requests/{R2}/accept/", D)
call("POST", f"/driver/rides/{R2}/arriving/", D)
call("POST", f"/driver/rides/{R2}/start/", D)
_, before_ride = call("GET", f"/rides/{R2}/", S)
status, sos = call(
    "POST",
    "/sos/trigger/",
    S,
    {"latitude": "26.860000", "longitude": "75.600000", "note": "Feeling unsafe"},
)
results.append(check("SOS created", status, 201))
results.append(check("SOS attached the active ride", sos["ride_id"], R2))
results.append(check("SOS carries the ride state", sos["ride_state"], "IN_PROGRESS"))
_, after_ride = call("GET", f"/rides/{R2}/", S)
same = {k: v for k, v in before_ride.items() if k != "updated_at"} == {
    k: v for k, v in after_ride.items() if k != "updated_at"
}
results.append(check("ride payload identical after SOS", same, True))

status, queue = call("GET", "/admin/sos/", A)
results.append(
    check("admin sees the open alert", any(e["id"] == sos["id"] for e in queue), True)
)
status, gsos = call("GET", "/sos/", G)
results.append(
    check("guardian sees the alert", any(e["id"] == sos["id"] for e in gsos), True)
)
status, _ = call("GET", "/sos/", NG)
results.append(check("unlinked guardian sees no alerts", len(_ or []), 0))

# Tidy up so the demo DB is not left mid-emergency.
call("POST", f"/sos/{sos['id']}/resolve/", S, {"note": "Verification run"})
call("POST", f"/driver/rides/{R2}/complete/", D)

failed = [r for r in results if not r]
print(f"\n{'=' * 62}")
print(f"{len(results) - len(failed)}/{len(results)} checks passed")
raise SystemExit(1 if failed else 0)
