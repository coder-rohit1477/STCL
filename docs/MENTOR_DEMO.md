# Mentor demo — 8 minutes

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

## Closing (15 seconds)

> "802 automated tests, plus four end-to-end scripts that drive the real HTTP API:
> 358 checks in total. The admin panel is verified in a real browser across all
> eight screens.
>
> What is **not** real: Google Maps and Razorpay have never been contacted — no
> keys were available. Push, SMS and calls are not implemented; the rows are
> written and marked undelivered. GPS is a server-side simulation. And there is no
> APK, because this machine has no Android SDK.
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

Full table in [`DEMO.md`](DEMO.md) §13.
