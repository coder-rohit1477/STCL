# API reference

Base URL `/api/v1`. All ride endpoints require a bearer token
(`Authorization: Bearer <access>`). Interactive docs: `/api/docs`.

## Authentication

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/register/` | — | Create a STUDENT, DRIVER or GUARDIAN account |
| POST | `/auth/token/` | — | Sign in (phone + password) → access/refresh |
| POST | `/auth/token/refresh/` | — | Swap a refresh token for a **new pair** (the old one is retired) |
| POST | `/auth/logout/` | — | Sign out: revoke a refresh token (`204`) |
| POST | `/auth/logout/all/` | any | Sign out everywhere: revoke all of the caller's refresh tokens |
| GET | `/auth/me/` | any | Current user, including `role` |

`ADMIN` cannot self-register; admins are created with `createsuperuser`.

### Refresh tokens are single use

`POST /auth/token/refresh/` with `{"refresh": "…"}` returns
`{"access": "…", "refresh": "…"}`. **Store the new refresh token**: the one
sent is retired. Answers:

| Status | `code` | Meaning |
|---|---|---|
| 200 | — | new pair |
| 400 | — | `refresh` missing or blank |
| 401 | `token_not_valid` | malformed, tampered, expired, or an access token |
| 401 | `no_active_account` | the account was deactivated |
| 401 | `token_reused` | a retired token came back after the 30 s grace window: **every** session of that user was revoked |

A retired token presented within `STCL_JWT_REUSE_GRACE_SECONDS` (30) of its
rotation gets a fresh pair, so two tabs or a dropped reply do not sign anyone
out. A token revoked by `/auth/logout/` gets no such window.

`POST /auth/logout/` needs only `{"refresh": "…"}`, not an access token, since
that may have expired. It is idempotent: an expired or already revoked token
also answers `204`. `POST /auth/logout/all/` answers `{"revoked": N}`. Access
tokens already issued stay valid until they expire (at most 5 minutes).

## Student

| Method | Path | Purpose |
|---|---|---|
| POST | `/rides/quote/` | Fixed-fare preview for a trip (no ride created) |
| POST | `/rides/` | Book a ride (`NOW` or `SCHEDULED`) |
| GET | `/rides/` | My rides, newest first (ride history) |
| GET | `/rides/active/` | My current in-flight ride, or 404 |
| GET | `/rides/<id>/` | One of my rides |
| GET | `/rides/<id>/track/` | Live state + driver location |
| POST | `/rides/<id>/cancel/` | Cancel my ride |
| GET/POST | `/guardians/` | List / authorise my guardians |
| PATCH/DELETE | `/guardians/<id>/` | Change or revoke a guardian |
| GET/POST | `/sos/contacts/` | List / add emergency contacts |
| DELETE | `/sos/contacts/<id>/` | Remove an emergency contact |
| POST | `/sos/trigger/` | Raise an emergency alert |
| GET | `/sos/` | Alerts I can see |
| GET | `/sos/<id>/` | One alert with its delivery trail |
| POST | `/sos/<id>/resolve/` | Stand down my own alert |
| POST | `/rides/<id>/pay/` | Open a checkout order for a ride |
| POST | `/rides/<id>/pay/subscription/` | Settle a ride with my active plan |
| GET | `/payments/` | My payments, newest first |
| GET | `/payments/<id>/` | One of my payments (receipt) |
| POST | `/payments/<id>/verify/` | Verify a gateway result server-side |
| POST | `/payments/<id>/fail/` | Record an abandoned or declined checkout |
| POST | `/payments/<id>/demo-complete/` | Sandbox-only: complete without a checkout |
| POST | `/subscriptions/quote/` | Monthly price preview for a route |
| GET/POST | `/subscriptions/` | List / start monthly plans |
| GET | `/subscriptions/active/` | My active plan, or 404 |
| DELETE | `/subscriptions/<id>/` | Cancel a plan |

## Driver

| Method | Path | Purpose |
|---|---|---|
| GET | `/driver/availability/` | My ONLINE/OFFLINE state and eligibility |
| POST | `/driver/availability/` | Go online or offline |
| GET | `/driver/requests/` | Open ride requests I may accept |
| GET | `/rides/<id>/` | One open request, or a ride assigned to me |
| POST | `/driver/requests/<id>/accept/` | Accept: `REQUESTED → ACCEPTED` |
| GET | `/driver/rides/active/` | Rides assigned to me, still in flight |
| POST | `/driver/rides/<id>/arriving/` | `ACCEPTED → DRIVER_ARRIVING` |
| POST | `/driver/rides/<id>/arrived/` | Stamp `arrived_at` (state unchanged) |
| POST | `/driver/rides/<id>/start/` | `DRIVER_ARRIVING → IN_PROGRESS` |
| POST | `/driver/rides/<id>/complete/` | `IN_PROGRESS → COMPLETED` |
| POST | `/driver/rides/<id>/location/` | Report a real device location |
| POST | `/driver/rides/<id>/location/simulate/` | Advance the simulated feed |
| POST | `/rides/<id>/cancel/` | Cancel a ride assigned to me |
| GET | `/driver/profile/` | My verification status and which documents are on file |
| POST | `/driver/documents/` | Submit documents for admin review (JSON or multipart) |
| GET/POST | `/driver/vehicle/` | List / register my vehicle (RC reviewed with me) |

## Guardian (read-only)

| Method | Path | Purpose |
|---|---|---|
| GET | `/guardian/students/` | Students who authorised me |
| GET | `/guardian/rides/active/` | Their rides under way |
| GET | `/guardian/students/<id>/rides/` | One student's recent rides |
| GET | `/rides/<id>/` | A ride of a student I follow |
| GET | `/rides/<id>/track/` | Live state + location (needs `can_view_live_location`) |
| GET | `/sos/` · `/sos/<id>/` | Their alerts (needs `receives_sos_alerts`) |

A guardian has **no** mutating endpoint. Every ride-changing path requires
`IsStudent`, `IsDriver` or `IsVerifiedDriver`.

## Admin

Every path below requires an **ADMIN** token, except `/admin/login/`, which is how
one is obtained. A student, driver or guardian token gets 403 on all of them.

| Method | Path | Purpose |
|---|---|---|
| POST | `/admin/login/` | Sign in to the panel (phone + password) → JWT pair + user |
| GET | `/admin/dashboard/` | Live counts: users, rides, revenue, alerts, complaints |
| GET | `/admin/drivers/` | Driver register (`?verification=`, `?online=`, `?awaiting_review=true`) |
| GET | `/admin/drivers/<id>/` | One driver, with the three reviewable documents |
| POST | `/admin/drivers/<id>/approve/` | `PENDING → VERIFIED` (also verifies the active RC) |
| POST | `/admin/drivers/<id>/reject/` | `PENDING → REJECTED` — `reason` required |
| GET | `/admin/students/` | Student register (`?verification=`, `?search=`) |
| GET | `/admin/rides/` | Ride register (`?state=`, `?search=`) |
| GET | `/admin/rides/<id>/` | One ride: both parties, vehicle, map, ETA |
| GET | `/admin/complaints/` | Complaint queue (`?state=`, `?state=OPEN_ONLY`) |
| POST | `/admin/complaints/<id>/state/` | Move a complaint on, with a response |
| GET | `/admin/payments/` | Payment ledger — **read-only** (`?state=`) |
| GET | `/admin/sos/` | Open emergency alerts (the monitoring queue) |
| GET | `/sos/` | Every alert ever raised (an admin's scope is the platform) |
| POST | `/sos/<id>/acknowledge/` | `TRIGGERED → ACKNOWLEDGED` |
| POST | `/sos/<id>/resolve/` | Close any alert |

**What an admin cannot do.** There is no endpoint that moves a ride
(`POST /admin/rides/<id>/` → 405), none that writes a payment
(`POST /admin/payments/` → 405), and none that edits a student or driver record.
The panel is a monitoring and approval surface.

`/admin/login/` is a wrapper around the shared token endpoint, not a second auth
system: tokens are minted the same way, so `/auth/token/refresh/` works on them.
What it adds is a role gate **at issue time** — a non-admin never receives a token
at all, so the check cannot be bypassed by calling the API directly.

## Complaints (every role)

| Method | Path | Purpose |
|---|---|---|
| GET | `/complaints/` | Complaints I can see (an admin sees them all) |
| POST | `/complaints/` | File a complaint, optionally about a ride I was party to |
| GET | `/complaints/<id>/` | One complaint, including the admin's response |

## Notifications (every role)

| Method | Path | Purpose |
|---|---|---|
| GET | `/notifications/` | My inbox (`?unread=true` to filter) |
| GET | `/notifications/unread-count/` | Badge count |
| POST | `/notifications/<id>/read/` | Mark one read (idempotent) |
| POST | `/notifications/read-all/` | Mark all read |
| POST/DELETE | `/notifications/devices/` | Register / retire a push token |

## Service

| Method | Path | Purpose |
|---|---|---|
| GET | `/health/` | Database + integration status |
| GET | `/domain/` | The shared enum contract |

---

## Booking a ride

`POST /rides/`

```json
{
  "ride_type": "NOW",
  "pickup_address": "MUJ — Main Gate",
  "pickup_latitude": "26.843100",
  "pickup_longitude": "75.565100",
  "dropoff_address": "Vaishali Nagar",
  "dropoff_latitude": "26.909700",
  "dropoff_longitude": "75.742500"
}
```

`ride_type` is `NOW` or `SCHEDULED`. A `SCHEDULED` ride additionally requires
`scheduled_for` (ISO 8601, must be in the future). `SUBSCRIPTION` is rejected in
this phase. Any `scheduled_for` sent with a `NOW` booking is ignored — its
pickup time is `created_at`, surfaced as `pickup_at`.

**The fare is computed server-side** from the coordinates. A client cannot choose
what it pays.

`201 Created`:

```json
{
  "id": "df41d0bc-…",
  "state": "REQUESTED",
  "state_label": "Requested",
  "ride_type": "NOW",
  "ride_type_label": "Book now",
  "pickup_address": "MUJ — Main Gate",
  "dropoff_address": "Vaishali Nagar",
  "pickup_at": "2026-08-26T16:21:43.712Z",
  "fare_amount": "259.08",
  "driver": null,
  "vehicle": null,
  "allowed_transitions": ["ACCEPTED", "CANCELLED"],
  "created_at": "2026-08-26T16:21:43.712Z"
}
```

Once accepted, the same endpoint returns the `driver` and `vehicle` blocks:

```json
{
  "state": "ACCEPTED",
  "driver": {
    "full_name": "David Kumar",
    "phone": "+919000000202",
    "licence_number": "RJ14-2026-0101",
    "average_rating": null
  },
  "vehicle": {
    "registration_number": "RJ14-CA-2026",
    "make": "Maruti Suzuki",
    "model": "Dzire",
    "colour": "White"
  },
  "allowed_transitions": ["DRIVER_ARRIVING", "CANCELLED"]
}
```

## Fare quote

`POST /rides/quote/` takes the same six location fields and creates nothing:

```json
{
  "distance_km": "19.09",
  "fare_amount": "259.08",
  "currency": "INR",
  "breakdown": {
    "base_fare": "30.00",
    "per_km_rate": "12.00",
    "distance_km": "19.09",
    "distance_component": "229.08",
    "minimum_fare": "50.00",
    "total": "259.08",
    "pricing_model": "FIXED"
  }
}
```

Fare = `max(BASE_FARE + distance_km × PER_KM_RATE, MINIMUM_FARE)`, with distance
as the great-circle distance between the two points. Deterministic and
symmetric; no surge, no time-of-day component. See `backend/api/rides/fares.py`.

## Availability

`POST /driver/availability/` with `{"availability": "ONLINE"}` or `"OFFLINE"`:

```json
{
  "availability": "ONLINE",
  "is_online": true,
  "is_verified": true,
  "verification_state": "VERIFIED",
  "can_accept_rides": true
}
```

An unverified driver going online gets `403` — verification is an admin action.

## Authorization rules

| Rule | Response |
|---|---|
| Unauthenticated | `401` |
| Student tries to accept a ride | `403` |
| Driver tries to book a ride | `403` |
| Unverified driver lists requests or accepts | `403` |
| Unverified driver goes online | `403` |
| Offline driver accepts | `403` |
| Offline driver lists requests | `200` with `[]` |
| Ride already accepted by another driver | `400` |
| Same driver accepts twice | `400` |
| Non-terminal state no longer `REQUESTED` | `400` |
| Reading a ride you are not party to | `404` |
| Illegal state transition | `409` |
| Non-admin signs in at `/admin/login/` | `403`, and **no token is issued** |
| Non-admin token on any `/admin/…` path | `403` |
| Driver sends `verification_state` when submitting documents | ignored — stays `PENDING` |
| Driver approves themselves | `403` |
| Approving a driver twice | `400` |
| Approving a driver who submitted nothing | `400` |
| Rejecting without a reason | `400` |
| Verified driver resubmits documents | `400` — `VERIFIED` is terminal |
| Student reads or moves the admin complaint queue | `403` |
| Closing a complaint with no response | `400` |
| Reopening a resolved complaint | `400` |
| Complaint about a ride you were not party to | `404` |
| Admin tries to move a ride or write a payment | `405` |

A caller who is not party to a ride gets **404, not 403** — they should not be
able to confirm the ride exists.

## Concurrency

`accept_ride` re-reads the row under `SELECT … FOR UPDATE` inside a transaction
before any check, so two drivers racing on one ride serialise. The loser is told
another driver took it; the assignment is never silently overwritten.

## Errors

Standard DRF shapes. Field errors:

```json
{"scheduled_for": ["Pickup time must be in the future."]}
```

Non-field and permission errors:

```json
{"detail": "Go online before accepting rides."}
```

The mobile client maps these to user-facing sentences in
`ApiException.userMessage` and never shows a stack trace.

## Ride lifecycle

```
REQUESTED ──► ACCEPTED ──► DRIVER_ARRIVING ──► IN_PROGRESS ──► COMPLETED
    │             │         (+ arrived_at)
    └─────────────┴──────────────┘ ──► CANCELLED
```

`arrived_at` is a **milestone, not a state**: marking arrival stamps the
timestamp and leaves the ride in `DRIVER_ARRIVING`. The contract has six states
and no `ARRIVED`. Starting the trip does not require it.

Each action returns the updated ride. An illegal move returns **409** and writes
nothing.

### Cancellation

| Actor | May cancel from |
|---|---|
| Student (own ride) | `REQUESTED`, `ACCEPTED`, `DRIVER_ARRIVING` |
| Driver (assigned ride) | `ACCEPTED`, `DRIVER_ARRIVING` |

`IN_PROGRESS -> CANCELLED` does not exist in the contract, so a trip under way
must be completed. A driver cannot cancel an unassigned `REQUESTED` ride, and
anyone not party to a ride gets **404**. `cancelled_by` records the actor and the
other party is notified.

Body is optional: `{"reason": "Changed plans"}`.

## Tracking

Two ways to read the same snapshot: poll it over HTTP, or have it pushed over a
WebSocket (below). Both use one access rule and one serializer.

`GET /rides/<id>/track/` — readable by the ride's student and its assigned
driver, 404 for anyone else:

```json
{
  "ride_id": "df41d0bc-...",
  "state": "DRIVER_ARRIVING",
  "state_label": "Driver arriving",
  "has_arrived": false,
  "is_trackable": true,
  "leg": "APPROACH",
  "leg_progress": 0.375,
  "latest": {
    "latitude": "26.837874",
    "longitude": "75.551180",
    "recorded_at": "2026-08-27T16:12:10Z",
    "is_simulated": true
  },
  "trail": [],
  "distance_remaining_km": "1.50",
  "eta_minutes": 4,
  "eta_basis": "ESTIMATE_FIXED_SPEED",
  "route_distance_km": "19.09",
  "map": {
    "mode": "CANVAS",
    "is_google": false,
    "static_url": null,
    "canvas": {
      "pickup": {"x": 0.12, "y": 0.88},
      "dropoff": {"x": 0.88, "y": 0.12},
      "driver": {"x": 0.19, "y": 0.81},
      "trail": [{"x": 0.12, "y": 0.88}, {"x": 0.19, "y": 0.81}]
    }
  },
  "updated_at": "2026-08-27T16:12:10Z"
}
```

`leg` is `APPROACH` during `DRIVER_ARRIVING`, `TRIP` during `IN_PROGRESS`, and
null otherwise. `trail` is oldest-first so a path can be drawn. The trail is kept
after completion as history; `is_trackable` goes false.

### Two location feeds, one table

| Endpoint | `is_simulated` | Purpose |
|---|---|---|
| `POST /driver/rides/<id>/location/` | `false` | a real device reporting GPS |
| `POST /driver/rides/<id>/location/simulate/` | `true` | controlled demo feed |

The simulated feed computes the next point **server-side** from the ride's route
and the number of simulated pings on the current leg, then persists it. It is
deterministic: the same ride from the same state produces the same sequence every
run. Both feeds write the same row shape, so a client cannot tell them apart
beyond the flag.

Location is refused (400) outside `DRIVER_ARRIVING` and `IN_PROGRESS`.

## Guardians

Access is granted by the **student**, never claimed by the guardian:

1. the guardian registers with role `GUARDIAN`
2. the student `POST /guardians/` with their phone, choosing permissions
3. the student can `PATCH` those permissions or `DELETE` the link at any time

`POST /guardians/`:

```json
{
  "phone": "+919000000404",
  "relationship": "Mother",
  "can_view_live_location": true,
  "receives_ride_notifications": true,
  "receives_sos_alerts": true
}
```

A link only counts once `authorised_at` is set; an unauthorised row confers
nothing. Revoking `can_view_live_location` returns **403** from
`/rides/<id>/track/` while leaving `/rides/<id>/` readable.

`Guardian.user` is a ForeignKey, so one guardian may follow several students.

## SOS

An SOS has **its own state machine**, entirely separate from the ride's:

```
TRIGGERED ──► ACKNOWLEDGED ──► RESOLVED
    └──────────────────────────────┘
```

Raising, acknowledging or resolving an alert **never changes `Ride.state`**.

`POST /sos/trigger/`:

```json
{
  "latitude": "26.838500",
  "longitude": "75.552000",
  "note": "Driver took a wrong turn",
  "attach_active_ride": true
}
```

`ride_id` is optional. With `attach_active_ride` (the default) the backend
attaches the caller's in-flight ride so the alert carries trip context. Response
carries `triggered_at` (the stored `created_at`), the student, the ride's state
for context, and the per-recipient delivery trail.

### Fan-out

Three audiences, each recorded as its own `SOSAlert` so delivery is auditable:

| Audience | Channel | Condition |
|---|---|---|
| Emergency contacts | `SMS` | priority order |
| Guardians | `PUSH` | authorised **and** `receives_sos_alerts` |
| Admins | `PUSH` | all active admins |

**Nothing is actually delivered.** Every row is written `delivered=false` with a
`failure_reason` saying no channel is integrated in this phase.

### Who may do what

| Action | Who |
|---|---|
| Raise | student only (403 for driver, admin, guardian) |
| Acknowledge | admin only |
| Resolve | admin, or the person who raised it |
| Read | own (student) · linked students' (guardian) · all (admin) |

Drivers have no SOS access at all. A caller outside those rules gets **404**.

### Live tracking socket

`ws(s)://<host>/api/v1/rides/<id>/track/live/` pushes the `/track/` payload
whenever the ride changes: a location ping (simulated or from a device) or a
state change. The protocol is JSON text frames:

| Direction | Message | Meaning |
|---|---|---|
| client → server | `{"type": "auth", "token": "<access token>"}` | must be the **first** message, within 10 s |
| server → client | `{"type": "track", "track": {…}}` | the current snapshot, sent once on auth and again after every change |
| client → server | `{"type": "ping"}` | keep-alive; answered with `{"type": "pong"}` |
| server → client | `{"type": "error", "code": 4403, "detail": "…"}` | sent just before the server closes with that code |

The token travels in the first message, not in the URL, so it never reaches an
access log. Access is checked on auth **and again before every push**.

| Close code | Meaning | What the app does |
|---|---|---|
| 1000 | the ride finished; the last snapshot was sent | stops |
| 4400 | malformed, oversized (> 4 KB) or out-of-order message | keeps polling |
| 4401 | no auth in time, bad token, inactive user, or the token expired | renews the token, reconnects |
| 4403 | not permitted (guardian without live location) | shows "live location is off" |
| 4404 | no such ride, or not party to it | stops trying |

## Notifications

Every ride lifecycle step writes a `Notification` for the student **and** for
their guardians who opted in — the guardian's copy is worded for a third party
("Sarah is on the way to…"). An SOS notifies guardians, admins and the raiser.

**No push is sent**: `pushed_at` stays null until Firebase Cloud Messaging is
integrated. `POST /notifications/devices/` stores a token for that phase and
enables nothing today. Clients poll.

## Maps and ETA

The `map` block on a tracking response is a **rendering hint, not a source of
truth**. It adds no new facts: every point in it is projected from the same
persisted pings, pickup and dropoff coordinates the rest of the payload already
carries. A client that ignores `map` entirely still sees the whole ride.

| `mode` | When | What the client draws |
|---|---|---|
| `GOOGLE_STATIC` | `GOOGLE_MAPS_API_KEY` is set | the `static_url` image, from Google |
| `CANVAS` | no key configured | a hand-drawn route from `canvas` geometry |

`canvas` coordinates are normalised to 0..1 with latitude flipped (so y grows
downward, as screens do) and a 12% margin, computed server-side so every client
draws the same picture. `driver` is null until the first ping.

The fallback is labelled **"Preview map"** in the app and never carries Google's
name or logo. `is_google` is what the client keys off; `mode` is for logs and
tests.

`eta_minutes` is `distance_remaining / 22 km/h`, rounded up, and
`eta_basis` says so: `ESTIMATE_FIXED_SPEED`. It is **not** traffic-aware, and
there is no code path that could make it so — no Directions API call, no
historical speed data. `route_distance_km` is the whole pickup→dropoff haversine
distance, for context next to the remaining distance.

## Payments

Fixed pricing, sandbox gateway, server-side verification. No surge, no dynamic
or AI pricing — the amount is always the ride's stored `fare_amount` or the
plan's stored monthly price.

### Opening and settling a ride payment

```
POST /rides/<id>/pay/        →  201  { payment, order_id, amount_minor,
                                        currency, public_key, provider,
                                        is_sandbox, demo_completion_available }
POST /payments/<id>/verify/  →  200  the payment, now PAID
     { "razorpay_payment_id": "...", "razorpay_signature": "...",
       "method": "UPI" }
```

**No request body anywhere in this API accepts an amount.** `POST /rides/<id>/pay/`
takes no body at all — the amount comes from the ride. `verify` takes a gateway
id and a signature and nothing else: no amount, no state, no "success" flag.
There is no field a client could set to pay less or to declare itself paid.

`public_key` is the gateway's **publishable** key. The secret lives in
`RAZORPAY_KEY_SECRET` on the server, is used only to compute an HMAC, and appears
in no serializer, no response and no log line.

### Verification

`razorpay_signature` must be `HMAC-SHA256(secret, "<order_id>|<payment_id>")`,
compared with `hmac.compare_digest`. A mismatch:

1. records the payment as **FAILED** with the reason, and notifies the student;
2. **commits that record**, then
3. returns **400**.

The ordering matters. An earlier draft wrapped the whole endpoint in
`transaction.atomic` and raised on rejection, which rolled the FAILED row back
and left the payment at PENDING — a forged attempt left no trace. It is now
recorded inside the transaction and reported after the commit, and
`verify_phase4.py` checks exactly that.

### Payment states

```
PENDING ──► PAID ──► REFUNDED
   └────► FAILED
```

A separate machine from the ride's, deliberately: **no payment outcome ever
moves a ride, and no ride transition ever moves a payment.** A ride completes
whether or not it has been paid for; a failed payment leaves the ride exactly
where it was. `verify_phase4.py` asserts the ride payload is unchanged across a
payment.

### Sandbox and `demo-complete`

`POST /payments/<id>/demo-complete/` is not a bypass. It asks the sandbox
provider for a **genuine signature** over the real order and payment ids, then
runs the same `verify` path as any other payment — including the same rejection
branch if the signature is wrong. With a live gateway configured
(`RAZORPAY_KEY_ID` starting `rzp_live_`) the app refuses to start, and with a
test key the endpoint returns **400**: there is no shortcut to PAID.

### What is never stored

`payments_payment` has 20 columns and none of them is a card number, an expiry,
a CVV, a UPI VPA or any other raw credential. The gateway holds those; STCL
stores an order id, a payment id, a signature and an outcome. A schema-wide
search for `%card%`, `%cvv%`, `%pan%` and `%secret%` column names returns **0
rows**.

## Subscriptions (monthly commute)

```
PENDING ──► ACTIVE ──► EXPIRED
   │           └─────► CANCELLED
   └────► CANCELLED
```

`POST /subscriptions/` creates a plan **PENDING** and opens a payment for it. The
plan becomes ACTIVE only when that payment verifies — activation happens inside
`verify_payment`, server-side, never on a client's word. The monthly price is
`per-ride fare × 40 × 0.75`, all fixed inputs.

A plan `covers` a ride when it is ACTIVE, has rides remaining, the ride's pickup
date falls inside the period, and both endpoints are within **250 m** of the
plan's route. Route matching is by **coordinates**, not address strings — an
address is a label a student typed, and "Vaishali Nagar" and "Vaishali Nagar,
Jaipur" are the same commute. The duplicate-plan guard uses the same notion, so
a student cannot hold two plans for one route.

`POST /rides/<id>/pay/subscription/` settles a covered ride: it writes a PAID
payment with `method=SUBSCRIPTION` and `provider=SUBSCRIPTION`, carrying **the
fare the plan absorbed** (not zero — the `payment_amount_positive` constraint
makes a zero-amount payment impossible, and recording the covered value is what
lets reporting show what a plan is worth). It also increments `rides_used`.

A ride a plan covers **refuses** a gateway order (400) — there is nothing more to
charge, because the month was paid when the plan was activated.

Expiry is lazy: a plan past `period_end` is moved to EXPIRED on the next read,
so no scheduler is required. **Billing is not automatic** — one test payment
activates one month. There is no recurring mandate, no auto-renewal, and nothing
in this prototype charges anyone a second time.

## Driver verification

```
PENDING ──► VERIFIED
   └─────► REJECTED ──► PENDING     (the driver fixes it and resubmits)
```

The SRS rule — *an administrator must approve a driver's documents before that
driver can access the platform* — is enforced by `DriverProfile.can_accept_rides`
(verified **and** online), which `IsVerifiedDriver` and
`rides.services.assert_driver_can_accept` already checked since Phase 1. Phase 5
adds the two ends: submission and approval.

`POST /driver/documents/` accepts JSON (reference numbers) or
`multipart/form-data` (with scans). Either way it lands the driver in **PENDING**
and sets `is_online = False`: a submission nobody has reviewed must not leave a
driver in the dispatch pool. There is no field on the serializer that could set a
verification state, so a driver cannot verify themselves — the request may send
one and it is dropped.

Each document in the response carries both flags:

```json
{
  "kind": "LICENCE",
  "label": "Driving licence",
  "reference": "RJ14-2026-0606",
  "has_reference": true,
  "has_file": false,
  "file_url": null
}
```

`has_file: false` is honest, not a placeholder: the number was declared and no
scan was attached. Both the admin panel and the driver's own screen say exactly
that rather than showing an empty frame.

`?awaiting_review=true` is the queue an admin works: PENDING **and**
`documents_submitted_at` set. A driver who registered and handed in nothing is
waiting on themselves and is not in it — they are still listed under all drivers,
marked "Not submitted".

Approving verifies the driver's **active vehicle** in the same move: the admin
reviewed the licence, the ID and the RC together, so approving the driver while
leaving the RC pending would record a review that did not happen. Approving does
**not** put the driver online — that stays their decision.

`VERIFIED` is terminal in this phase, so a verified driver cannot swap the licence
an admin approved.

## Admin ride monitoring

`GET /admin/rides/?state=` takes any ride state, plus one convenience value:

| `state=` | Means |
|---|---|
| `ACTIVE` | `ACCEPTED`, `DRIVER_ARRIVING` and `IN_PROGRESS` at once |
| `REQUESTED` | booked, nobody driving yet — deliberately **not** "active" |
| any contract state | that state alone |
| omitted | everything |

`ACTIVE` is a query-string filter, never a value in the database. The shared
contract still has exactly six ride states.

`GET /admin/rides/<id>/` adds the map, the ETA and the remaining distance, built
by `rides.maps` and `rides.tracking` — the **same** functions the student and
guardian screens use, over the same persisted pings. The admin view therefore
cannot disagree with the student view about where a driver is, and `eta_basis` is
`ESTIMATE_FIXED_SPEED` here too: not traffic-aware.

## Complaints

```
OPEN ──► IN_REVIEW ──► RESOLVED
   │           └─────► DISMISSED
   └──► RESOLVED / DISMISSED
```

Any authenticated role can file one. A ride may be attached, but only one the
caller was party to — anyone else gets **404**, so a complaint cannot be used to
probe for ride ids. Every complaint starts `OPEN`; `state` is not an input.

Only an admin moves one on. Closing it (`RESOLVED` or `DISMISSED`) **requires** a
`response`, because "Resolved" with no explanation tells the student nothing;
`IN_REVIEW` does not, being an acknowledgement rather than an answer. The response
appears on the reporter's own copy of the complaint. Nothing reopens a resolved
complaint in this phase.

**A complaint never moves the ride it is about.** `engagement/complaints.py` never
writes `ride.state`, and a test asserts the ride row — `updated_at` included — is
unchanged across a complaint's whole lifecycle.

## Admin dashboard

`GET /admin/dashboard/` returns live aggregates, zero-filled per contract state so
that "pending: 0" reads as good news rather than as missing data:

```json
{
  "students": {"total": 24, "verified": 22, "pending": 2, "rejected": 0},
  "drivers":  {"total": 8, "verified": 6, "pending": 2, "rejected": 0,
               "online": 3, "awaiting_review": 2},
  "rides":    {"total": 38, "requested": 1, "active": 4,
               "completed": 31, "cancelled": 2, "by_state": {…}},
  "revenue":  {"currency": "INR", "collected": "8450.00", "refunded": "0.00",
               "from_rides": "8450.00", "from_subscriptions": "0.00",
               "payments_paid": 12, "payments_pending": 1, "payments_failed": 0,
               "active_subscriptions": 1, "is_sandbox": true},
  "sos":      {"total": 5, "open": 1, "triggered": 1,
               "acknowledged": 0, "resolved": 4},
  "complaints": {"OPEN": 2, "IN_REVIEW": 1, "RESOLVED": 4, "DISMISSED": 0},
  "generated_at": "2026-08-27T18:20:00Z"
}
```

Amounts are decimal **strings**, not JSON numbers — a `DictField` would hand
`259.08` over as `259.07999999999998`.

Only `PAID` payments count as revenue: `PENDING` is not revenue, and `REFUNDED` is
reported separately rather than netted away. `is_sandbox` is on the payload so the
panel can state that **no real money has moved** instead of implying a balance.
