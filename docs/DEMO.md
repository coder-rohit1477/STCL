# Demo guide

The operational reference for running STCL: what to install, how to start it,
what the demo accounts are, what to show, how to reset, and exactly which parts
are real.

For the **narrated 5–10 minute presentation script**, see
[`MENTOR_DEMO.md`](MENTOR_DEMO.md). This document is the manual behind it.

---

## 1. Prerequisites

| Need | Version | For |
|---|---|---|
| Python | 3.12+ | the Django backend |
| PostgreSQL | 18 | the database |
| Node.js | 20+ | the React admin panel |
| Flutter SDK | 3.47+ | the mobile app (optional — see §9) |

On macOS with Homebrew:

```bash
brew install python@3.12 postgresql@18 node
brew services start postgresql@18
export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"   # so psql is found
```

Nothing else is required. **Every third-party integration is optional** — with no
API keys the backend runs in demo mode and says so at `/api/v1/health/`.

## 2. Database setup

```bash
createuser -s stcl 2>/dev/null || true
createdb -O stcl stcl_dev 2>/dev/null || true
```

Credentials come from `backend/api/.env` (copied from `.env.example` by
`make setup`). Defaults: database `stcl_dev`, user `stcl`, password `stcl`,
host `localhost`, port `5432`.

Confirm it is up:

```bash
pg_isready            # expect: accepting connections
```

## 3. One-time install

```bash
make setup            # venv + Python deps + migrations, npm install, flutter pub get
```

`make setup` is safe to re-run. It creates `.env` files from the examples if they
do not exist and never overwrites one you have edited.

## 4. Seed the demonstration data

```bash
make demo-reset       # == manage.py seed_demo --reset
```

This is the command to run **before every demo**. It returns the database to a
known, fully-populated state:

| | |
|---|---|
| 3 students | one with a guardian and an emergency contact |
| 3 drivers | one VERIFIED + ONLINE, one PENDING awaiting review, one REJECTED with a reason |
| 6 rides | 3 COMPLETED, 1 IN_PROGRESS (with location pings), 1 REQUESTED, 1 CANCELLED |
| 4 payments | 3 PAID, 1 PENDING |
| 1 monthly plan | ACTIVE |
| 1 SOS alert | **open**, attached to the in-progress ride |
| 3 complaints | one OPEN, one IN_REVIEW, one RESOLVED with an admin response |
| ~50 notifications | the fan-out all of the above generates |

So **no admin screen is empty** and nothing has to be created live on stage.

Every row is built through the real service functions, so a seeded ride has
passed the same state machine a real one does — the dataset cannot contain a
state the API would refuse to produce.

Other forms:

```bash
make demo-reset                                          # clean slate, recommended
cd backend/api && ./.venv/bin/python manage.py seed_demo  # top up, keep what exists
cd backend/api && ./.venv/bin/python manage.py seed_demo --accounts-only
cd backend/api && ./.venv/bin/python manage.py seed_demo --reset-rides
```

`--reset` also removes accounts that are not in the documented demo set, because
the verification scripts register throwaway drivers on each run and six mystery
names in the review queue make the demo harder to read. It refuses to run unless
`STCL_DEMO_MODE=True`.

## 5. Start it

Two terminals:

```bash
make backend          # Django on http://127.0.0.1:8000
make admin            # admin panel on http://localhost:5175
```

Then check you are looking at the **current** application:

```bash
curl -s http://127.0.0.1:8000/api/v1/health/
```

Expect `"contract_version": "0.2.0"` or later. If it says `0.1.0` you have an old
server still running from a previous session — find and stop it:

```bash
lsof -nP -iTCP:8000 -sTCP:LISTEN     # who holds the port
kill <pid>
```

> **Port clash.** The panel is pinned to 5175 with `strictPort`, so it never
> drifts onto a port another project is using. If 5175 is taken, `make admin`
> fails immediately and says so rather than starting somewhere unexpected.
> To move it, change `server.port` in `apps/admin/vite.config.ts` and add the
> new origin to `DJANGO_CORS_ALLOWED_ORIGINS` in
> `backend/api/.env`, or the panel will report that it cannot reach the backend.

## 6. Demo accounts

| Role | Phone | Name | State |
|---|---|---|---|
| Student | `+919000000101` | Sarah Sharma | Verified · has a guardian, an emergency contact, ride history, an active plan |
| Student | `+919000000808` | Priya Nair | Verified · has the open ride request |
| Student | `+919000000909` | Arjun Mehta | Verified |
| Driver | `+919000000202` | David Kumar | **VERIFIED + ONLINE**, vehicle `RJ14-CA-2026` |
| Driver | `+919000000606` | Rahul Verma | **PENDING** — documents submitted, waiting in the admin queue |
| Driver | `+919000000707` | Imran Sheikh | **REJECTED** with a reason |
| Admin | `+919000000303` | Asha Menon | Signs in to the **web panel**; also a Django superuser |
| Guardian | `+919000000404` | Meera Sharma | **Authorised** for Sarah as "Mother" |

Password for every account comes from `STCL_DEMO_PASSWORD` in
`backend/api/.env`, defaulting to `demo-pass-1234`.

**These are development credentials.** They live in a gitignored `.env` with a
plainly-labelled default; nothing secret is committed. Never reuse them anywhere
real.

## 7. Reset

```bash
make demo-reset       # after a rehearsal, or after running the verify scripts
```

The verification scripts book rides, raise alerts and start plans on purpose.
Always reset before presenting.

To start completely over:

```bash
cd backend/api
PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH" dropdb stcl_dev && createdb -O stcl stcl_dev
./.venv/bin/python manage.py migrate
./.venv/bin/python manage.py seed_demo --reset
```

## 8. Which integrations are real

| Integration | Status | Needs |
|---|---|---|
| PostgreSQL | **real** | — |
| JWT auth | **real** | — |
| Fare calculation | **real** — fixed formula, server-side | — |
| Ride state machine | **real** — enforced, 409 on an illegal move | — |
| Driver verification | **real** — admin-gated, server-enforced | — |
| Payment signature verification | **real** HMAC-SHA256, against a **sandbox** provider | — |
| Google Maps | **NOT proven** — fallback "Preview map" in use | `GOOGLE_MAPS_API_KEY` |
| Razorpay | **NOT proven** — sandbox provider used instead | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` (a `rzp_test_` pair; a `rzp_live_` key is refused) |
| Firebase push | **not implemented** — rows written, nothing sent | `FCM_SERVER_KEY` |
| Device GPS | **simulated** — server-computed, deterministic | a real device |
| SMS / phone calls | **not implemented** | an SMS gateway |

Set a key in `backend/api/.env` and `/api/v1/health/` flips that integration from
`demo` to `configured`. No code change is needed.

## 9. Running the mobile app

```bash
cd apps/mobile && flutter run
```

This needs a device or emulator. Without one, run the **web build** instead:
`make mobile-web` serves the same app on <http://localhost:5180> (see
[`SETUP.md`](SETUP.md) §4). §14 of [`PHASE-6.md`](PHASE-6.md) records why no
APK can be built on this machine.

---

## 10. What to demonstrate, feature by feature

The narrated running order is in [`MENTOR_DEMO.md`](MENTOR_DEMO.md). This section
is the detail behind each step, and the terminal equivalents for anything that
cannot be shown on a device.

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

### The ride lifecycle and live tracking (Phase 2)

Best shown with two devices, or by switching accounts between steps.

**Driver side** — the active ride screen offers exactly one action at a time:

13. Tap **I'm on my way** → the ride becomes `DRIVER_ARRIVING`.
14. Press **Send next location** a few times. Each press asks the *server* for
    the next point on the route and stores it.
15. Tap **I've arrived** → `arrived_at` is stamped; the chip reads
    **Waiting at pickup**. The state is still `DRIVER_ARRIVING`.
16. Tap **Start trip** → `IN_PROGRESS`. Send a few more locations: the feed now
    runs pickup → destination.
17. Tap **Complete trip** → `COMPLETED`. The action button disappears.

**Student side** — while the ride is under way the details screen polls every
4 seconds and shows the driver's changing position, the leg progress bar and the
distance still to go. Scroll to the timeline on the driver screen to show the
backend timestamps for every step.

### Hands-free: drive a whole ride from the terminal

```bash
cd backend/api
# Walk the newest open ride to COMPLETED, pausing 2s between location pings
./.venv/bin/python manage.py simulate_ride --latest --delay 2

# Or stop part-way to inspect a mid-flight state
./.venv/bin/python manage.py simulate_ride --latest --until IN_PROGRESS
```

Leave the student app open on the ride while this runs — the position and state
update on their own, because both are being read from the database.

### Cancellation

- **Student** can cancel from `REQUESTED`, `ACCEPTED` or `DRIVER_ARRIVING` — the
  cancel icon appears in the app bar only while it is legal.
- **Driver** can cancel a ride they took on, but not an unassigned request.
- **Neither** can cancel once the trip is `IN_PROGRESS`; the contract has no such
  transition. Try it and the backend refuses with a plain-language reason.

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

### Guardian tracking (Phase 3)

18. Sign out, sign in as `+919000000404` (Meera).
19. The dashboard shows **Following 1 student** and, while Sarah's ride is under
    way, a card under *Happening now* with the state, driver and vehicle.
20. Tap it → the ride state, the driver's live position, leg progress and
    distance remaining. Poll runs every 5 seconds.
21. Note the permission chips on Sarah's card: Live location, Ride updates, SOS
    alerts. These are **Sarah's** to grant.

**Show revocation.** As Sarah, in a second session, turn live location off:

```bash
API=http://127.0.0.1:8000/api/v1
# ... obtain a student token as $S, then:
curl -s "$API/guardians/" -H "Authorization: Bearer $S"          # find the link id
curl -s -X PATCH "$API/guardians/<link-id>/" -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $S" -d '{"can_view_live_location": false}'
```

Meera's tracking card is replaced by **"Live location is off"** — the ride detail
still loads. Turn it back on and tracking returns.

### SOS (Phase 3)

22. As Sarah, on a live ride, scroll to the red **EMERGENCY SOS** button.
23. Press it → a confirmation dialog naming who will be alerted.
24. Confirm → the dialog lists exactly who the **backend** recorded: the
    emergency contact, Meera, and Asha. It also states plainly that no SMS or
    call is actually placed.
25. The button is replaced by an open-alert card with **"I'm safe — stand down"**.
26. Sign in as Meera or check her notification bell: an **Emergency alert**
    notification is waiting.

**Admin side.** Open the admin panel (`make admin`), sign in as `+919000000303`
and go to **SOS**. The alert appears — within ten seconds, unprompted — with
Sarah's name, student ID, phone, location, her ride's state and the recipient
count. **Acknowledge** → `ACKNOWLEDGED`. **Resolve** → it moves to the *All
alerts* tab.

**The point worth making:** while all of that happens, the ride keeps its own
state. Press SOS mid-trip and the ride is still `IN_PROGRESS`; the driver can
still complete it. The two state machines are independent.

### Notifications

Every role has a bell in the app bar with an unread badge. A completed ride
produces six notifications for the student, and guardians who opted in get their
own copies worded for a third party.

### Map and visual tracking (Phase 4)

The student's active-ride screen now leads with a map. So does the driver's, and
so does the guardian's — all three read the **same** `GET /rides/<id>/track/`
feed, so they cannot disagree.

What to point at:

- the **route drawn** with pickup, destination and driver markers, the travelled
  part of the route brighter than the rest
- the **badge in the corner**: "Google Maps" when a key is configured, "Preview
  map" when not. It never says Google unless a Google image is what loaded.
- **ETA** and **remaining distance**, both from the server, with the footer
  "ETA is estimated from a fixed average speed, not traffic."
- tap *Send location* on the driver screen and watch the marker move on the
  student's — the movement is a persisted ping being re-read, not an animation

Set `GOOGLE_MAPS_API_KEY` in `backend/api/.env` to switch every client to real
Google Static Maps images with no client change; unset it and every client falls
back. The map layer sits on top of Phase 2's tracking service and did not replace
it.

### Payment (Phase 4)

After a ride completes, the student's screen offers **Pay ₹259.08** — the fare
fixed at booking, not recalculated.

1. tap it: fare summary, method picker, and a plain "Test mode — no real money
   moves" notice
2. tap **Pay**: the app calls `POST /rides/<id>/pay/`, which opens an order
   server-side. The app never states an amount.
3. the sandbox provider issues a **genuine signature**, the backend verifies it
   with HMAC-SHA256, and only then is the payment PAID
4. a receipt appears with the reference the backend issued
   (`STCL-PAY-000001`), and the ride screen now shows the receipt instead of
   another chance to pay

Worth showing: the payment did **not** move the ride, and the ride completing did
not create a payment. They are separate state machines on purpose.

### Monthly commute (Phase 4)

Student dashboard → **Monthly commute** → *Set up a plan*:

1. pick a route and days (MON–FRI preselected) and a pickup time
2. the monthly price appears live from `POST /subscriptions/quote/` — 40 rides
   at a 25% discount, all fixed arithmetic
3. tap **Pay … and activate**: the plan is created **PENDING**, the payment is
   verified, and *the server* flips it to ACTIVE. The app then re-reads the plan
   rather than assuming.
4. book a ride on that route and open payment: the screen offers **Use my plan
   instead**, which settles the ride with `method=SUBSCRIPTION` at ₹0.00 and
   decrements the plan's remaining rides

Say plainly that billing is not automatic: one test payment activates one month,
with no mandate and no renewal.

### The admin panel (Phase 5)

Run the backend (`make backend`) and the panel (`make admin`, on
<http://localhost:5175>).

**Sign in.** `+919000000303` / `demo-pass-1234`. There is no pasted token any
more. Worth showing: try the *student's* phone number and password — the backend
returns 403 and issues no token at all, so the refusal is a rule rather than a
hidden button.

**Dashboard.** Every figure is a live aggregate from `GET /admin/dashboard/`:
students, drivers, verified, pending, active rides, completed, revenue, active
SOS, open complaints. If an alert is open or a driver is waiting, a banner at the
top links straight to that screen. The revenue tile says **sandbox** underneath —
no real money has moved.

**Driver Verification** — the strongest flow to show:

1. Rahul Verma is in the queue with three documents: licence, government ID and
   vehicle RC. Each says whether a scan is attached; here each is a declared
   number, and the panel says so rather than showing an empty frame.
2. Press **Reject**, type a reason, confirm. Now sign in to the mobile app as
   `+919000000606` — the dashboard shows the reason and a **Submit documents**
   button. Resubmit; the panel's queue has him back.
3. Press **Approve**. He becomes VERIFIED, the RC is verified with him, and the
   auditor's name is recorded — but he is *not* put online. That stays his choice.
4. In the app, pull to refresh: **Verified**. The availability switch now moves,
   and he starts receiving ride requests.

Try approving twice: 400. Try approving from a driver's own token: 403.

**Rides.** Tabs for Active, Requested, Completed, Cancelled and All. Each row
carries the student, the driver, the vehicle, the fare and the state. Book a ride
as Sarah and accept it as David, then watch it appear under **Active** — and note
that a REQUESTED ride is on its own tab, because nobody is driving yet.

Click the ride. The detail shows both parties, the vehicle, the distance, the ETA
and a map. Advance the simulated feed (`simulate_ride`, below) and refresh: the
driver marker moves. Open the student's app side by side — same position, same
ETA, because both read `GET /rides/<id>/track/`.

**SOS.** Press SOS in the student app. The alert appears in the panel within ten
seconds with the student, their phone, the coordinates and the ride state.
Acknowledge it, then check the ride — still IN_PROGRESS. Resolve it and it moves
to the *All alerts* tab.

**Complaints.** Open a completed ride in the student app → **Report a problem**.
It lands on the panel's *Open* tab. Move it to *In review*, then try to resolve it
with an empty response — 400. Write one, resolve, and read it back on the
student's own complaint list.

**Payments** is a small read-only ledger. Point out that there is no button to
mark a payment paid: a payment reaches PAID only by presenting a signature the
server verifies.

## 11. Verifying it all from the terminal

Four acceptance scripts run the whole thing over real HTTP against a running
backend. They are the fastest way to prove the prototype works without touching
a UI:

```bash
make backend &            # they need a live server
make verify-all           # reseed, run every script, reseed again
```

Or one at a time:

```bash
make verify-phase3        # guardian authorisation + SOS         28 checks
make verify-phase4        # payments, plans, maps, tracking      78 checks
make verify-phase5        # admin auth, verification, monitoring 107 checks
make verify-phase6        # demo readiness, all six roles        145 checks
make demo-reset           # always reset afterwards
```

`verify_phase6.py` needs a **freshly seeded** database — it consumes the seeded
in-flight ride — and it tells you so rather than failing confusingly.

### The same flow by hand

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

# --- Phase 2: lifecycle and tracking ---
curl -s -X POST $API/driver/rides/$RID/arriving/ -H "Authorization: Bearer $D"
for i in 1 2 3; do
  curl -s -X POST $API/driver/rides/$RID/location/simulate/ -H "Authorization: Bearer $D"
done
curl -s $API/rides/$RID/track/ -H "Authorization: Bearer $S2"   # student's live view

curl -s -X POST $API/driver/rides/$RID/arrived/  -H "Authorization: Bearer $D"
curl -s -X POST $API/driver/rides/$RID/start/    -H "Authorization: Bearer $D"

# --- Phase 3: guardian + SOS ---
G=$(tok +919000000404)
A=$(tok +919000000303)

curl -s $API/guardian/students/     -H "Authorization: Bearer $G"   # who I follow
curl -s $API/guardian/rides/active/ -H "Authorization: Bearer $G"   # their live rides
curl -s $API/rides/$RID/track/      -H "Authorization: Bearer $G"   # state + location

curl -s -X POST $API/sos/trigger/ -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $S2" \
  -d '{"latitude":"26.838500","longitude":"75.552000","note":"Feeling unsafe"}'

curl -s $API/admin/sos/       -H "Authorization: Bearer $A"   # admin queue
curl -s $API/notifications/   -H "Authorization: Bearer $G"   # guardian inbox

# The ride is untouched by the alert:
curl -s $API/rides/$RID/ -H "Authorization: Bearer $S2"
curl -s -X POST $API/driver/rides/$RID/complete/ -H "Authorization: Bearer $D"

# --- Phase 4: payment, verified server-side ---
# Note there is no request body: the amount comes from the ride, not the client.
ORDER=$(curl -s -X POST $API/rides/$RID/pay/ -H "Authorization: Bearer $S2")
PAY=$(echo "$ORDER" | python3 -c 'import json,sys;print(json.load(sys.stdin)["payment"]["id"])')

# A forged signature is rejected — and the attempt is recorded as FAILED.
curl -s -X POST $API/payments/$PAY/verify/ -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $S2" \
  -d '{"razorpay_payment_id":"pay_forged","razorpay_signature":"nonsense"}'

# The sandbox provider signs the real order, and the backend verifies it.
curl -s -X POST $API/payments/$PAY/demo-complete/ -H "Authorization: Bearer $S2"
curl -s $API/payments/ -H "Authorization: Bearer $S2"

# --- Phase 4: monthly plan, activated only by a verified payment ---
curl -s -X POST $API/subscriptions/quote/ -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $S2" -d '{
  "pickup_address":"MUJ — Main Gate","pickup_latitude":"26.843100","pickup_longitude":"75.565100",
  "dropoff_address":"Vaishali Nagar","dropoff_latitude":"26.909700","dropoff_longitude":"75.742500"}'

PLAN=$(curl -s -X POST $API/subscriptions/ -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $S2" -d '{
  "pickup_address":"MUJ — Main Gate","pickup_latitude":"26.843100","pickup_longitude":"75.565100",
  "dropoff_address":"Vaishali Nagar","dropoff_latitude":"26.909700","dropoff_longitude":"75.742500",
  "weekdays":["MON","WED","FRI"],"pickup_time":"08:30"}')
PLAN_PAY=$(echo "$PLAN" | python3 -c 'import json,sys;print(json.load(sys.stdin)["order"]["payment"]["id"])')

curl -s $API/subscriptions/active/ -H "Authorization: Bearer $S2"   # 404 — still PENDING
curl -s -X POST $API/payments/$PLAN_PAY/demo-complete/ -H "Authorization: Bearer $S2"
curl -s $API/subscriptions/active/ -H "Authorization: Bearer $S2"   # now ACTIVE
```

There is also a scripted 28-check verification of the whole Phase 3 surface —
permissions, revocation, isolation and the ride invariant — in the Phase 3
report, and a **78-check** Phase 4 run:

```bash
make verify-phase4        # needs a running backend and a seeded database
```

It walks both Phase 4 flows end to end over real HTTP and additionally proves
that a client cannot choose its own amount, cannot reach PAID without a verifying
signature, cannot read another student's payments or plans, that a revoked
guardian loses the map along with the location, and that `rideTransitions` is
byte-for-byte what Phase 0 locked.

### Phase 5 from the terminal

```bash
API=http://127.0.0.1:8000/api/v1

# Admin sign-in. A student's credentials here return 403 and no token.
A=$(curl -s -X POST $API/admin/login/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000000303","password":"demo-pass-1234"}' | jq -r .access)

# The dashboard the panel renders.
curl -s $API/admin/dashboard/ -H "Authorization: Bearer $A" | jq \
  '{students:.students.total, drivers:.drivers.total,
    verified:.drivers.verified, pending:.drivers.pending,
    active:.rides.active, completed:.rides.completed,
    revenue:.revenue.collected, sos:.sos.open}'

# The verification queue, and the three documents an admin reviews.
DRIVER=$(curl -s "$API/admin/drivers/?awaiting_review=true" \
  -H "Authorization: Bearer $A" | jq -r '.[0].id')
curl -s "$API/admin/drivers/$DRIVER/" -H "Authorization: Bearer $A" \
  | jq '.documents[] | {kind, reference, has_file}'

# Approve. The driver becomes VERIFIED and their RC is verified with them.
curl -s -X POST $API/admin/drivers/$DRIVER/approve/ \
  -H "Authorization: Bearer $A" | jq '{verification_state, verified_by_name,
    is_online, rc: .vehicle.verification_state}'

# Monitoring: what is on the road right now.
curl -s "$API/admin/rides/?state=ACTIVE" -H "Authorization: Bearer $A" \
  | jq '.[] | {reference, student_name, driver_name, vehicle_registration, state}'

# There is no admin path that moves a ride, or writes a payment.
curl -s -o /dev/null -w '%{http_code}\n' -X POST $API/admin/rides/$RID/ \
  -H "Authorization: Bearer $A"          # 405
curl -s -o /dev/null -w '%{http_code}\n' -X POST $API/admin/payments/ \
  -H "Authorization: Bearer $A"          # 405
```

Or run the whole acceptance chain at once:

```bash
make verify-phase5        # 107/107 checks over real HTTP
```

It walks registration → documents → PENDING → admin approval → VERIFIED → ONLINE
→ booking → active-ride monitoring → SOS → complaint resolution, and additionally
proves that a non-admin never receives a panel token, that a driver cannot verify
themselves, that an admin cannot move a ride or write a payment, and that neither
an SOS nor a complaint touches `rideTransitions`.

## 12. Known limitations

Be explicit about these if asked. None of them is implemented, and the UI says so
on screen wherever it matters:

- **Google Maps is configured but unproven.** With `GOOGLE_MAPS_API_KEY` set,
  the backend builds real Google Static Maps URLs and the app renders them. No
  key was available to test against, so what has actually been *seen* working is
  the labelled **"Preview map"** fallback. Do not claim the Google path works.
  Locations are still a curated list of real coordinates
  (`apps/mobile/lib/features/rides/models/place.dart`) — there is no map picker
  and no interactive pan/zoom map.
- No **real** GPS. Driver location is a *controlled simulation*: the server
  computes each next point from the ride's route and persists it. The driver
  screen labels the feed `SIMULATED` and the student's card says so too. The
  real-device endpoint (`POST /driver/rides/<id>/location/`) exists and is
  tested, but nothing reads a phone's GPS sensor.
- **No real money.** Payments run against a sandbox provider that signs and
  verifies with the same HMAC scheme Razorpay uses. The Razorpay HTTP client
  exists and is used when a `rzp_test_` key is configured, but it has never been
  run against Razorpay's servers — no key was available. A `rzp_live_` key is
  refused outright.
- **No recurring billing.** A monthly plan is activated by one test payment and
  runs for one month. No mandate, no auto-renewal, no second charge.
- No Firebase Cloud Messaging. Six `Notification` rows are written per completed
  ride and `pushed_at` stays null — nothing is pushed. Clients poll.
- No **delivery** of alerts or notifications. Every `SOSAlert` is recorded
  `delivered=false` with a reason; `Notification.pushed_at` is always null. No
  SMS, no call, no push. Both apps say so on screen.
- **No document file upload from the app.** A driver submits reference *numbers*.
  `POST /driver/documents/` accepts multipart and writes real files, but no client
  attaches one — adding a file picker plugin was out of scope. Both the panel and
  the driver's screen say "no scan attached" rather than implying a document is on
  file. Do not claim a scanned licence was reviewed.
- **The mobile app has run in a browser, never on a phone.** Its web build was
  driven in headless Chromium as a driver (home, commute, ratings, an active
  ride with its map), a student and a guardian, at phone widths, with no
  console errors and no request leaving the machine. This machine has no
  Android SDK, no Java runtime and an incomplete Xcode, so **no APK exists**
  and the app has not been seen on a phone or an emulator. Do not claim it has.
- **A mobile sign-in lasts a day.** The app renews its 5-minute access token
  by itself and remembers the sign-in across restarts. After a day it returns
  to sign-in with "Your session has ended". To show the renewal live, start the
  backend with `STCL_JWT_ACCESS_SECONDS=15` and wait twenty seconds.
- The **admin panel** *has* been verified in a real browser (headless Chromium,
  157 checks across all eight screens, light and dark, 1440px and 390px, plus
  induced API failures). Screenshots were reviewed. That verification covers the
  panel only, not the Flutter app.
- **No admin edits.** An admin cannot change a student's or driver's details,
  deactivate an account, reassign a ride or issue a refund. The panel monitors and
  approves; that is the whole scope.
- **Student verification is not reviewable.** The register shows a student's
  verification state, but nothing moves it except `seed_demo`.
- **The panel polls** (10–20 s). Two admins on one queue can each see a stale row
  for up to one interval; the backend refuses the second action, so the outcome is
  a clear error rather than a double-approve.
- No emergency-contact UI. The endpoints exist and `seed_demo` creates one, but a
  student cannot add contacts from the app yet.
- No device GPS for SOS: the button sends the ride's last tracked position.
- **No pagination.** Every admin register is capped at 200 rows and a truncated
  list does not say it was truncated. Fine at demo scale, wrong at real scale.

---

## 13. If something goes wrong mid-demo

| Symptom | Cause | Fix |
|---|---|---|
| `/health/` says `contract_version 0.1.0` | an old server is still running | `lsof -nP -iTCP:8000 -sTCP:LISTEN`, then `kill <pid>`, then `make backend` |
| Panel: "Could not reach the backend" | backend down, or its origin is not in the CORS list | start `make backend`; check the port Vite actually used and `DJANGO_CORS_ALLOWED_ORIGINS` |
| Panel: "That account is not an administrator" | signed in with a student or driver phone | use `+919000000303` |
| Admin screens are empty | database was never seeded, or a script consumed the data | `make demo-reset` |
| A screen shows "Showing the last successful read" | a poll tick failed; the figures are the last good ones | press **Retry now**; check the backend is up |
| Driver cannot go online | that driver is PENDING or REJECTED | use `+919000000202`, or approve them in the panel first |
| `seed_demo` refuses to run | `STCL_DEMO_MODE` is not True | set it in `backend/api/.env` |
| Student cannot book | they already have a ride in flight | complete or cancel it, or `make demo-reset` |
