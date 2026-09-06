# Mentor demo — 10 minutes

A narrated running order for STCL. Every screen already has data, so **nothing is
created by hand during the presentation**.

Operational detail — install, ports, accounts, reset, limitations — is in
[`DEMO.md`](DEMO.md). This is the script.

---

## Before you start (2 minutes, off stage)

```bash
make demo-reset       # clean, fully-populated database
make backend          # terminal 1 — http://127.0.0.1:8000
make admin            # terminal 2 — http://localhost:5175
```

Then confirm you are on the current build:

```bash
curl -s http://127.0.0.1:8000/api/v1/health/ | grep 0.2.0 && echo OK
```

**Open in advance**, so no tab-hunting on stage:

1. Admin panel, signed in as `+919000000303` / `demo-pass-1234`, on **Dashboard**
2. A second browser window or terminal for the student/driver API calls
3. This file

The dataset `make demo-reset` builds is **46 students and 9 drivers**. The six
accounts below are the ones you sign in as; the rest populate the registers, the
cab rosters and the fee ledger.

| Role | Phone | Used in |
|---|---|---|
| Student | `+919000000101` Sarah Sharma | §2–9, and §11 (her cab and fees) |
| Driver | `+919000000202` David Kumar | §3–5, §9 |
| Guardian | `+919000000404` Meera Sharma | §6 |
| Admin | `+919000000303` Asha Menon | §10, §11 |
| Cab driver, rated | `+919000030004` Deepak Yadav | §11 |
| Cab driver, unrated | `+919000030005` Anita Sharma | §11 |

Every password is `demo-pass-1234`.

> If the Flutter app cannot run on your machine (no Android SDK / Xcode / Chrome
> — see `DEMO.md` §9), do the student and driver steps with the `curl` blocks
> below. The story is identical; the data is the same database the panel reads.

---

## 1 · What STCL is (30 seconds)

> "STCL is a student commute platform — three user experiences over one backend.
>
> A **student** books a ride and pays for it. A **driver** accepts it and drives
> it. A **guardian** — a parent — can watch that ride, read-only, because the
> student allowed them to. An **administrator** verifies drivers before they may
> work, monitors what is on the road, and handles emergencies and complaints.
>
> The rules live in one place: a shared contract that the Django backend, the
> Flutter app and the React panel all read, so none of them can disagree about
> what a ride state means."

Point at the panel's footer: `contract 0.2.0 · maps: demo · payments: demo · push: demo`.

> "And that footer is the honesty policy in one line — the panel tells you which
> integrations are real and which are not."

---

## 2 · A student books a ride (1 minute)

**In the app** — sign in as `+919000000101`, Book now, destination *Vaishali
Nagar*. The fare appears **before** booking: ₹259.08.

**Or in a terminal:**

```bash
API=http://127.0.0.1:8000/api/v1
S=$(curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000000101","password":"demo-pass-1234"}' | jq -r .access)
TRIP='{"pickup_address":"MUJ - Main Gate","pickup_latitude":"26.843100","pickup_longitude":"75.565100","dropoff_address":"Vaishali Nagar","dropoff_latitude":"26.909700","dropoff_longitude":"75.742500"}'

curl -s -X POST $API/rides/quote/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d "$TRIP" | jq '{fare_amount, distance_km}'

RID=$(curl -s -X POST $API/rides/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d "{\"ride_type\":\"NOW\",$(echo $TRIP | cut -c2-)" | jq -r .id)
echo "ride $RID"
```

> "The fare is computed **server-side** from the coordinates and stored on the
> ride. There is no field in this API that accepts an amount — a client cannot
> choose what it pays. And it is a fixed formula: base plus distance. The SRS
> explicitly rules out surge or AI pricing, so there is none."

The ride is `REQUESTED`. No driver yet.

---

## 3 · A driver accepts (1 minute)

**In the app** — sign in as `+919000000202`. The request is in the queue with
Sarah's name and the fare. Tap **Accept ride**.

**Or:**

```bash
D=$(curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000000202","password":"demo-pass-1234"}' | jq -r .access)
curl -s $API/driver/requests/ -H "Authorization: Bearer $D" | jq '.[0] | {student: .student.full_name, fare_amount}'
curl -s -X POST $API/driver/requests/$RID/accept/ -H "Authorization: Bearer $D" | jq .state
```

**The point worth making** — try it twice:

```bash
curl -s -X POST $API/driver/requests/$RID/accept/ -H "Authorization: Bearer $D" | jq .
```

> "400. The row is re-read under a database lock before any check, so two drivers
> racing for one ride serialise — the loser is told, never silently overwritten."

---

## 4 · The student sees the driver, and tracks them (1 minute)

**In the app** — pull to refresh. The banner becomes **Accepted** with the
driver's name and `RJ14-CA-2026`.

> "That did not come from app memory. Pulling to refresh **re-read the database**
> — the driver block appeared because the backend says a driver was assigned."

```bash
curl -s $API/rides/$RID/ -H "Authorization: Bearer $S" \
  | jq '{state, driver: .driver.full_name, vehicle: .vehicle.registration_number}'

curl -s -X POST $API/driver/rides/$RID/arriving/ -H "Authorization: Bearer $D" > /dev/null
curl -s -X POST $API/driver/rides/$RID/location/simulate/ -H "Authorization: Bearer $D" > /dev/null

curl -s $API/rides/$RID/track/ -H "Authorization: Bearer $S" \
  | jq '{state, eta_minutes, eta_basis, distance_remaining_km, map: .map.mode, simulated: .latest.is_simulated}'
```

> "One tracking feed. The student's map, the driver's map, the guardian's map and
> the admin's map all render *this* payload — so they cannot disagree about where
> the car is.
>
> Two honest labels in that response: `eta_basis` is `ESTIMATE_FIXED_SPEED`, so
> it is distance over an assumed speed and **not** traffic-aware. And
> `is_simulated: true` — the position is computed by the server, not read from a
> phone's GPS. The real-device endpoint exists next to it; nothing reads a sensor."

---

## 5 · The lifecycle, and what it refuses (45 seconds)

```bash
curl -s -X POST $API/driver/rides/$RID/start/ -H "Authorization: Bearer $D" | jq .state
# a trip under way cannot be cancelled:
curl -s -X POST $API/rides/$RID/cancel/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d '{"reason":"changed my mind"}' | jq .
```

> "Six states, and the legal moves between them are in the shared contract. An
> illegal move is refused and **nothing is written** — a ride can never be shown
> in an impossible state. There is no `ARRIVED` state: arrival stamps a timestamp
> inside `DRIVER_ARRIVING`, because that is what the contract says."

---

## 6 · The guardian (1 minute)

```bash
G=$(curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000000404","password":"demo-pass-1234"}' | jq -r .access)

curl -s $API/guardian/rides/active/ -H "Authorization: Bearer $G" \
  | jq '.[0] | {student: .student_name // "Sarah", state, driver: .driver.full_name, vehicle: .vehicle.registration_number}'
```

> "Meera is Sarah's mother. She sees the ride, the driver and the vehicle —
> because Sarah authorised her. Access is granted by the student, never claimed
> by the guardian."

Now revoke it, live:

```bash
LINK=$(curl -s $API/guardians/ -H "Authorization: Bearer $S" | jq -r '.[0].id')
curl -s -X PATCH $API/guardians/$LINK/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d '{"can_view_live_location":false}' > /dev/null

curl -s -o /dev/null -w "tracking now returns %{http_code}\n" \
  $API/rides/$RID/track/ -H "Authorization: Bearer $G"
```

> "403. One switch, and the live location is gone — and with it the map, because
> the map is drawn from that same feed. A guardian has **no** mutating endpoint
> anywhere in this API: they cannot cancel, accept or complete anything."

Put it back:

```bash
curl -s -X PATCH $API/guardians/$LINK/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d '{"can_view_live_location":true}' > /dev/null
```

---

## 7 · SOS (1 minute)

**In the app** — the SOS button on the live ride. Confirm.

```bash
curl -s -X POST $API/sos/trigger/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' -d '{"latitude":"26.870000","longitude":"75.650000"}' \
  | jq '{state, ride_id, alert_count, alerts: [.alerts[] | {recipient_name, recipient_kind, channel, delivered, failure_reason}]}'
```

> "Three recipients recorded: Sarah's emergency contact, her guardian, and the
> administrator. Each is an auditable row.
>
> Look at `delivered: false` on every one, with a reason. **Nothing was actually
> sent.** No SMS, no phone call, no push. The rows are the record of who *should*
> be told; delivery is not built. I would rather show you an honest audit trail
> than claim an integration that isn't there."

---

## 8 · The administrator receives it (1 minute)

Switch to the panel → **SOS**. The alert is there — it arrived on its own, the
screen polls every ten seconds.

Point at: Sarah's name, her student ID, her phone, the coordinates, and **the
ride's state at the moment she pressed it**.

Press **Acknowledge**. Then go to **Rides** and open that ride.

> "The ride is still `IN_PROGRESS`. The emergency has its own three-state machine,
> deliberately separate from the ride's — raising or resolving an alert never
> moves a ride, and a ride completing never closes an alert. There is a test that
> asserts the ride row is byte-for-byte unchanged across an SOS."

Press **Resolve**.

---

## 9 · Payment (1 minute)

```bash
curl -s -X POST $API/driver/rides/$RID/complete/ -H "Authorization: Bearer $D" | jq .state

PAY=$(curl -s -X POST $API/rides/$RID/pay/ -H "Authorization: Bearer $S")
echo $PAY | jq '{amount: .payment.amount, state: .payment.state, provider, is_sandbox}'
PID=$(echo $PAY | jq -r .payment.id)
```

Try to forge it:

```bash
curl -s -X POST $API/payments/$PID/verify/ -H "Authorization: Bearer $S" \
  -H 'Content-Type: application/json' \
  -d '{"razorpay_payment_id":"pay_forged","razorpay_signature":"0000000000000000000000000000000000000000000000000000000000000000"}' | jq .
curl -s $API/payments/$PID/ -H "Authorization: Bearer $S" | jq '{state, failure_reason}'
```

> "Rejected — and note the payment is now `FAILED`, not stuck at pending. The
> rejection is **committed** before the error is raised, so a forged attempt
> leaves a trace. That was a real bug we found and fixed: the first version
> rolled its own audit record back."

Now the sandbox completion:

```bash
PAY2=$(curl -s -X POST $API/rides/$RID/pay/ -H "Authorization: Bearer $S" | jq -r .payment.id)
curl -s -X POST $API/payments/$PAY2/demo-complete/ -H "Authorization: Bearer $S" \
  | jq '{state, amount, method, reference, verified_at}'
```

> "`PAID`. And the amount equals the fare stored on the ride when it was booked.
>
> This is a **sandbox** gateway. No real money moved. But the signature check is
> the real one — HMAC-SHA256, verified server-side. The demo endpoint *signs* the
> order and then runs the ordinary verification; it is not a bypass. There is no
> `mark_paid` in this API, deliberately, because that would have made this demo
> prove nothing."

---

## 10 · The admin panel: dashboard and verification (1 minute 30)

Panel → **Dashboard**.

> "Every figure here is a live aggregate. Students, drivers, how many are
> verified, how many are waiting on me, what is on the road right now, completed
> rides, revenue collected, open emergencies, open complaints. Not one of these
> numbers is hardcoded — this is a single API call returning database counts."

Point at the note under Revenue: *"Every payment above is a sandbox transaction.
No real money has moved."*

Now the strongest flow — the orange banner says a driver is waiting. Click
**Review documents**.

Panel → **Driver Verification**. Rahul Verma is in the queue.

> "Three documents: his driving licence, a government ID, and the vehicle
> registration. The SRS requires an administrator to approve these **before** a
> driver can access the platform.
>
> Notice each one says *'Number declared, no scan attached'*. He submitted
> reference numbers; there is no photograph. The API accepts file uploads and the
> panel would show them — but it would be dishonest to display an empty frame as
> if a document were on file, so it says exactly what is there."

Press **Reject**, type *"The licence photograph is unreadable"*, confirm.

> "He gets that reason, and he can fix it and resubmit — the contract allows
> `REJECTED → PENDING`."

Now **Approve** him (he reappears in the queue after a resubmit, or use the
seeded state).

> "`VERIFIED`, and my name is recorded as the auditor. His vehicle's RC was
> verified in the same action, because I reviewed all three together.
>
> But he is **not** online. Approving is permission to work, not a decision to
> work — that stays his."

Finally, Panel → **Rides** → open the in-progress ride.

> "Student, driver, vehicle, state, distance, ETA, and the route on a map. That
> map is badged **Preview map** — no Google Maps key is configured, so the panel
> draws the backend's own coordinates itself and never puts Google's name on it.
>
> And there is nothing on this screen that changes the ride. The lifecycle belongs
> to the driver. `POST` to this endpoint returns 405. Same for payments — an
> administrator cannot mark a payment paid, because only a verified signature can."

---

## 11 · The monthly commute: grouping, cabs and fees (2 minutes)

This is the part the ride demo does not show: STCL is not only a taxi app. Forty
students are grouped into shared cabs by where they live, and each is billed
monthly for the seat.

### The grouping rule

```bash
cd backend/api && ./.venv/bin/python manage.py recompute_clusters --dry-run
```

```
RJ14-PA-3005  Bhankrota       9/10 seats  1.49 km across
RJ14-PA-3004  Vaishali Nagar   8/8 seats  1.49 km across
RJ14-PA-3002  Malviya Nagar    7/7 seats  1.49 km across
RJ14-PA-3003  Mansarovar       7/7 seats  4.16 km across
RJ14-PA-3006  Amer Road       7/12 seats  1.49 km across
RJ14-PA-3001  Jamdoli          6/6 seats  1.39 km across

Unassigned:
   MUJ2427020042  Vivek Choudhary  — NO_VEHICLE_WITH_SUFFICIENT_CAPACITY
   MUJ2427020043  Sneha Pandey     — NO_COORDINATES
```

> "Six pickup groups, six cabs, forty-four students seated. The rule is that
> **every pair** of students in a cab must be within 6 km of each other — not
> that they sit within 6 km of some centre.
>
> That distinction is the whole reason this is complete-linkage clustering.
> Three students strung along a 7 km road all sit within 3.5 km of their
> midpoint, so a centre-based rule would put them in one cab and give the first
> and last a 7 km detour from each other. Look at Mansarovar: **4.16 km across**,
> and it is allowed. Add one more student at the far end and the group splits
> rather than stretching.
>
> Look at the seats, too. The nine-student group took the **ten**-seater, not the
> idle twelve — each group is offered the smallest cab that fits, so the big
> vehicles stay free for the groups that need them.
>
> And nobody is forced anywhere. Two students end the run without a seat, each
> with a reason: one lives in Chomu, 25 km from anyone else, and by the time his
> group of one is offered a cab there is none left. The other's address was never
> geocoded. Breaking the distance rule or overfilling a cab to avoid those two
> lines is exactly the failure this design exists to prevent."

The seeder proves it rather than asserting it — it runs `assignment.verify()`
after writing and refuses to finish if any invariant is broken.

### The student's side

Panel → sign out → sign in as **`+919000000101`** (Sarah Sharma), the same
account from §2. → **My commute**.

> "Her group is **Vaishali Nagar**, her driver is Deepak Yadav, the plate she
> looks for at the kerb is RJ14-PA-3004, and she is **stop 7 of 8** on the
> morning run. What she does **not** get is the other seven students — she sees
> `8 / 8 seats taken` as a number. Who they are is their business, and there is
> no field on that endpoint that could name them."

→ **Monthly fees**.

> "Three months, and each one shows a different rule.
>
> **July** — half price, `COLLEGE_HOLIDAY`. The college was shut for twenty days,
> over the fourteen-day threshold.
>
> **August** — half price again, but `EXTENDED_ABSENCE`: she was away for twelve
> consecutive scheduled commute days, past the seven-day personal allowance.
>
> **September** — the full ₹4,000."

Open August's breakdown.

> "Every rule the engine evaluated, whether it fired, and why — in words. Note
> the first one, `PERSONAL_SHORT_HOLIDAY`. For Priya Nair it *fires* and reduces
> nothing: 'the longest absence was 3 commute days, within the 7-day personal
> allowance, so the fee is unchanged.' A short holiday not reducing the fee is
> something the system **states**, not something you infer from silence.
>
> And when two rules fire together the system takes the **larger** rate, never
> the sum — so a reduction can never exceed half, and a bill can never reach
> zero.
>
> This screen recomputes nothing. Every number was calculated once, stored with
> its reasoning, and is being read back. If the engine changed tomorrow, this
> statement would still say what she was actually charged."

### The driver's side — API only

There is **no driver screen for this**. The four endpoints exist and are tested;
no client consumes them.

```bash
D=$(curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000030004","password":"demo-pass-1234"}' | jq -r .access)
curl -s $API/driver/roster/ -H "Authorization: Bearer $D" | jq '.[0]'
curl -s $API/driver/performance/ -H "Authorization: Bearer $D" | jq '{average_rating, ratings_count, performance_points, categories}'
```

> "Deepak Yadav's roster: name, university id, pickup address, stop order. No
> student phone number and no coordinates — a roster's pickup point *is* a
> student's home, and a driver needs the address to drive to, not a map pin on
> where they sleep.
>
> His standing: 3.67 stars, 73 points. And look at the categories — punctuality
> and behaviour have averages, `safety` and `driving_quality` are **null**. Nobody
> rated him on those. Null, not zero: unrated is not the same as badly rated, and
> showing a zero there would be a lie about him."

Then a driver nobody has rated:

```bash
A=$(curl -s -X POST $API/auth/token/ -H 'Content-Type: application/json' \
  -d '{"phone":"+919000030005","password":"demo-pass-1234"}' | jq -r .access)
curl -s $API/driver/performance/ -H "Authorization: Bearer $A" | jq '{average_rating, ratings_count, performance_points}'
```

```json
{"average_rating": null, "ratings_count": 0, "performance_points": 0}
```

> "Anita Sharma drives the busiest cab and has never been rated. `null` stars,
> zero ratings — the pair is unambiguous. The two zeros are there only because
> those columns cannot be null; the star rating, which can be, is."

### What is not built here

Say it plainly rather than being asked:

> "Three gaps, deliberately not papered over. There is **no way to pay a fee
> statement** — the engine computes what is owed and the portal shows it, but no
> screen and no endpoint settles it, so every statement is unpaid. The **driver
> commute API has no user interface**. And clusters, rosters and statements are
> visible to an administrator only through the Django admin at
> `/django-admin/`, not the React panel."


---

## Closing (15 seconds)

> "1,609 automated tests — 1,300 backend, 131 in the panel, 178 in the Flutter
> app — plus four end-to-end scripts that drive the real HTTP API. The admin panel
> is verified in a real browser across all eight screens.
>
> What is **not** real: Google Maps and Razorpay have never been contacted — no
> keys were available. Push, SMS and calls are not implemented; the rows are
> written and marked undelivered. GPS is a server-side simulation. There is no
> APK, because this machine has no Android SDK. A fee statement cannot be paid,
> and the driver commute API has no screen.
>
> Everything else you have just seen came out of PostgreSQL."

---

## Recovery, if something breaks

| Problem | Do this |
|---|---|
| Anything looks wrong or empty | `make demo-reset` and start from §2 |
| Panel cannot reach the backend | check `make backend` is running and which port Vite used |
| `/health/` shows `0.1.0` | an old server is running: `lsof -nP -iTCP:8000 -sTCP:LISTEN`, `kill <pid>` |
| Student cannot book | they already have a ride in flight — `make demo-reset` |
| **§9 payment says "no active plan covers this ride"** | known defect, see below — skip to §10, or run the demo after 05:30 IST |
| Commute or fees screen is empty | `make demo-reset`, then check the run printed `44 seats filled` |

Full table in [`DEMO.md`](DEMO.md) §13.

---

## Known defect: subscription cover, between midnight and 05:30 IST

`Subscription.covers()` (`backend/api/payments/models.py:118`) compares a
**locally-derived** date against a **UTC-derived** one:

```python
ride_date = ride.pickup_at.date()          # UTC date of an aware datetime
...
if not (self.period_start <= ride_date <= self.period_end)   # period_start is timezone.localdate()
```

Between 00:00 and 05:30 IST the two disagree by a day — `period_start` is already
tomorrow by IST while `pickup_at.date()` is still today by UTC — so an active plan
stops covering a ride booked minutes earlier and `POST /rides/<id>/pay/subscription/`
answers *"No active plan covers this ride."*

This is the TD-01 class of bug that `commute/calendar.py` was written to avoid,
in a module that predates it. It affects §9 only, and only in that window.

Rehearse and present outside 00:00–05:30 IST and the flow behaves normally. It is
recorded here rather than worked around, and it is **not** fixed in the release
preparation commits — it is production payment logic, outside their scope.
