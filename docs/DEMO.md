# Demo guide

Development accounts and the exact sequence to show the Phase 1 booking flow.

## Seeding

```bash
cd backend/api
./.venv/bin/python manage.py seed_demo               # idempotent
./.venv/bin/python manage.py seed_demo --reset-rides # also clear demo rides
```

The command refuses to run unless `STCL_DEMO_MODE=True`, so it cannot provision
weak accounts against a real deployment.

## Demo accounts

| Role | Phone | Name | State |
|---|---|---|---|
| Student | `+919000000101` | Sarah Sharma | Verified |
| Driver | `+919000000202` | David Kumar | **Verified + ONLINE**, vehicle `RJ14-CA-2026` |
| Admin | `+919000000303` | Asha Menon | Superuser (Django admin) |

Password for all three comes from `STCL_DEMO_PASSWORD` in `backend/api/.env`,
defaulting to `demo-pass-1234`.

**These are development credentials.** They live in `.env` (gitignored) with a
plainly-labelled default; nothing secret is committed. Never reuse them anywhere
real.

## The flow to demonstrate

Run the backend (`make backend`) and the app (`cd apps/mobile && flutter run`).

### Student — book a ride
1. Sign in as `+919000000101`.
2. Dashboard → **Book now**.
3. Pickup defaults to *MUJ — Main Gate*; choose **Vaishali Nagar** as
   destination. The fixed fare appears (₹259.08 for that pair).
4. Press **Book now** → confirmation screen → **Track this ride**.
5. The ride shows **Requested** — "Looking for a nearby driver…", no driver yet.

### Driver — accept it
6. Sign out, sign in as `+919000000202`.
7. Dashboard shows **Online** and the request under *Ride requests*, with
   Sarah's name, the trip and the fare.
8. Tap the request → **Accept ride**.
9. The screen switches to *Your ride* — "This ride is assigned to you".

### Student — see the acceptance
10. Sign out, sign in as `+919000000101`.
11. The dashboard banner now reads **Accepted** with the driver's name and
    vehicle registration.
12. Open the ride → driver card with **David Kumar**, phone, and
    **RJ14-CA-2026 · White Maruti Suzuki Dzire**.

Pull to refresh at step 11 to make the point that the state came from the
database, not from app memory.

### Worth showing deliberately

- **Offline driver.** Toggle the driver offline: the request queue empties.
  Toggle back on and it returns. Availability is a server-side fact.
- **Race handling.** Accept the same ride twice — the second attempt is refused
  with "You have already accepted this ride." With two drivers, the loser sees
  "Another driver has already accepted this ride."
- **Scheduling validation.** Choose *Schedule* and try to book without a date,
  or with a past time — both are rejected, by the client and again by the server.
- **Fixed pricing.** The same trip always quotes the same fare. There is no
  surge model in the code.

## Verifying the same flow from the terminal

Useful if you want to show that the API, not the app, is the authority:

```bash
API=http://127.0.0.1:8000/api/v1
tok() { curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d "{\"phone\":\"$1\",\"password\":\"demo-pass-1234\"}" | python3 -c 'import json,sys;print(json.load(sys.stdin)["access"])'; }

S=$(tok +919000000101)
RIDE=$(curl -s -X POST $API/rides/ -H 'Content-Type: application/json' -H "Authorization: Bearer $S" -d '{
  "ride_type":"NOW",
  "pickup_address":"MUJ — Main Gate","pickup_latitude":"26.843100","pickup_longitude":"75.565100",
  "dropoff_address":"Vaishali Nagar","dropoff_latitude":"26.909700","dropoff_longitude":"75.742500"}')
RID=$(echo "$RIDE" | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')

D=$(tok +919000000202)
curl -s $API/driver/requests/ -H "Authorization: Bearer $D"
curl -s -X POST $API/driver/requests/$RID/accept/ -H "Authorization: Bearer $D"

# Re-authenticate as the student — a fresh token, a fresh read.
S2=$(tok +919000000101)
curl -s $API/rides/$RID/ -H "Authorization: Bearer $S2"
```

## Not in this phase

Be explicit about these if asked — none of them are implemented:

- No Google Maps. Locations are a curated list of real coordinates
  (`apps/mobile/lib/features/rides/models/place.dart`); the API already takes
  latitude/longitude, so a map picker slots in without backend changes.
- No live GPS tracking. `RideLocationPing` exists as a table; nothing writes to
  it yet.
- No Razorpay. The fare is calculated and stored; **no payment is taken**.
- No Firebase Cloud Messaging. `Notification` rows are written on request and
  acceptance, and `pushed_at` stays null — nothing is pushed. Clients re-fetch.
- No admin panel screens for verification, monitoring or complaints.
- Ride states beyond `ACCEPTED` (`DRIVER_ARRIVING`, `IN_PROGRESS`, `COMPLETED`)
  and cancellation are defined and guarded but have no UI or endpoint yet.
