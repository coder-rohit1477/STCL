# Phase 4 — Payments, Maps and Visual Live Tracking

Ride payment, monthly commute plans, and a map on every tracking screen. Built on
top of Phase 2's tracking service and Phase 3's guardian rules without changing
either.

## Verified — the two acceptance chains

### Student → payment → ride → driver → map → moving driver → completion

```
ride REQUESTED            fare 259.08 set by the server
driver accepts            ACCEPTED
payment opened            POST /rides/<id>/pay/  (no request body — no amount)
forged signature          400   → payment recorded FAILED, and the row survives
sandbox signature         verified with HMAC-SHA256 → PAID
ride unchanged            payload byte-for-byte identical across the payment
driver arriving           DRIVER_ARRIVING   map: CANVAS, eta 4 min, to_go 1.50 km
                          driver 26.837874,75.551180   canvas driver (0.19, 0.81)
one simulated ping later  driver 26.840487,75.558140   canvas point moved
                          eta 2 min   progress advanced
guardian tracking         same position, same map block, same ETA
guardian revoked          403 — no location, and therefore no map
guardian re-granted       200
trip started, completed   IN_PROGRESS → COMPLETED
payment after completion  still PAID, still linked to the ride
```

### Student → subscription → payment → ACTIVE subscription

```
monthly quote             259.08/ride × 40 = 10363.20 → 7772.40 (25% off, FIXED)
empty schedule            400
weekday "FUNDAY"          400
plan created              PENDING — not ACTIVE
                          MON, WED, FRI at 08:30 · 2026-08-27 .. 2026-09-26
active plan endpoint      404 — nothing is active yet
forged signature          400 → plan still PENDING
sandbox signature         verified → payment PAID → server flips plan to ACTIVE
                          activated_at recorded · rides remaining 40
duplicate route           400 — one plan per commute
another student           404 on the plan, 0 plans visible
covered ride + gateway    400 — nothing to charge
covered ride + plan       PAID, method=SUBSCRIPTION, rides_used 1
```

**78/78 checks** in `scripts/verify_phase4.py`, over real HTTP against a running
server. Then read back straight out of PostgreSQL:

```
payments_payment  943153a4… | 259.08 | PAID | UPI | SANDBOX | sandbox=t
                  order_sbx_959e9654a81c41b593 | pay_sbx_d37f2e6123884612b2
                  signature length 64 | verified=t | ride COMPLETED
                  student Sarah Sharma (MUJ2427010101)
                  amount = the ride's stored fare_amount  ← t

payments_subscription 4722fd4a… | ACTIVE
                  MUJ - Hostel Block → Jaipur Railway Station
                  ["TUE","THU"] at 07:45 | 9583.20 | 40 included, 1 used
                  2026-08-27 .. 2026-09-26 | activated_at set

states present     FAILED/UPI 6 · PAID/UPI 5 · PAID/SUBSCRIPTION 2
failed attempts    "The payment signature did not match."  paid_at NULL
                                                   ↑ the record survived its 400

location pings     6 for the tracked ride, all is_simulated=t
                   26.836132 → 26.840487  ← what the map draws
ride states in db  COMPLETED, REQUESTED    ← no ARRIVED state exists

payments_payment has 20 columns and none is a card field.
Columns matching %card% / %cvv% / %pan% / %secret% across the whole schema: 0
```

## Honest status of every Phase 4 claim

| Claim | Status |
|---|---|
| Payment records, states, history, receipts | **IMPLEMENTED** |
| Server-side signature verification (HMAC-SHA256) | **IMPLEMENTED** |
| Monthly plan: create, price, activate, cover, cancel, expire | **IMPLEMENTED** |
| Map on student / driver / guardian screens | **IMPLEMENTED** |
| ETA and remaining distance | **IMPLEMENTED** — fixed-speed estimate, not traffic |
| Razorpay sandbox flow | **SIMULATED** — sandbox provider, real crypto, no real money |
| Razorpay HTTP integration | **NOT VERIFIED** — code exists, never run against Razorpay |
| Google Static Maps rendering | **FALLBACK IN USE** — no API key was available |
| Live driver GPS | **SIMULATED** — unchanged from Phase 2 |
| Push notifications | **NOT IMPLEMENTED** — `pushed_at` still null |
| Recurring billing / auto-renewal | **NOT IMPLEMENTED** — one payment, one month |
| Refunds | **NOT IMPLEMENTED** — the REFUNDED state exists, no endpoint reaches it |

## Design decisions worth defending

### The amount is not an input, anywhere

`POST /rides/<id>/pay/` takes **no request body**. `POST /payments/<id>/verify/`
takes a gateway payment id, a signature and an optional method — no amount, no
state, no success flag. `POST /subscriptions/` takes a route and a schedule. A
grep for `amount` across `payments/serializers.py` finds it only in read-only
output fields.

This is stronger than validating a client-supplied amount, because there is no
field to validate.

### A FAILED payment must survive its own rejection

The first working version of `verify_payment` was decorated
`@transaction.atomic` and raised `ValidationError` when a signature did not
match. That rolled back the FAILED record it had just written, so a forged
attempt left the payment at PENDING and no trace in the database.

Caught by `verify_phase4.py`'s own check, not by a test written to pass. The fix
records the rejection inside the transaction, lets it commit, and raises after:

```python
rejection: str | None = None
with transaction.atomic():
    ...
    try:
        provider.verify(...)
    except providers.SignatureInvalid as error:
        rejection = str(error)
    ...  # record FAILED (+notify) or PAID (+activate plan, +notify)
# transaction committed; only now report a rejection so the FAILED row survives
if rejection is not None:
    raise ValidationError({"signature": rejection})
```

### `demo-complete` is a signer, not a bypass

The demo endpoint asks the sandbox provider to **sign** the real order and payment
ids, then runs the ordinary `verify_payment`. Same HMAC comparison, same rejection
branch, same state machine. It is refused (400) when a real gateway is configured.

There was an easier option — a `mark_paid` endpoint — and it was rejected because
it would have made the demo prove nothing. This way, the thing demonstrated on
stage is the same code path a real payment takes.

### Route matching by coordinates, not addresses

`Subscription.covers()` first matched pickup and dropoff **address strings**. It
failed against the existing test fixtures because `"Vaishali Nagar"` and
`"Vaishali Nagar, Jaipur"` are the same commute typed differently. Rather than
loosen the test, matching moved to coordinates within `ROUTE_MATCH_KM = 0.25`.
An address is a label a person typed; the coordinates are the fact.

### Payments and rides are separate state machines

```
ride     REQUESTED → ACCEPTED → DRIVER_ARRIVING → IN_PROGRESS → COMPLETED
                                                             ↘ CANCELLED
payment  PENDING → PAID → REFUNDED
             ↘ FAILED
```

No payment outcome moves a ride, and no ride transition moves a payment. A ride
completes whether or not it has been paid for. `verify_phase4.py` asserts the ride
payload is unchanged across a payment, and that `rideTransitions` in the shared
contract is byte-for-byte what Phase 0 locked. **No `ARRIVED` state was added** —
arrival is still the Phase 2 milestone.

### The map adds no facts

`rides/maps.py` is a projection, not a source of truth. Every point it emits is
derived from coordinates and pings the tracking payload already carried; a client
that ignores the `map` block entirely still sees the whole ride. That is why the
map could be added to three screens without touching `tracking.interpolate`.

### The fallback never borrows Google's name

`GOOGLE_STATIC` mode is chosen only when `GOOGLE_MAPS_API_KEY` is set **and** a
URL was built. The app keys off `is_google`, badges the fallback **"Preview
map"**, and if a Google image fails to load at runtime the `errorBuilder` drops
to the canvas renderer — which re-badges itself honestly rather than showing a
broken Google image. Three tests assert the fallback never renders the string
"Google Maps".

### One tracking source for three roles

The student, driver and guardian screens all render `RideMapView` from
`GET /rides/<id>/track/`. Guardians were not given a separate implementation, so
Phase 3's authorization rule still governs the map for free: revoke
`can_view_live_location` and the endpoint returns 403, so there is no map to
draw. A test asserts exactly that.

## What changed outside `payments/`

Deliberately little:

| File | Change |
|---|---|
| `rides/serializers.py`, `rides/views.py` | four **additive** fields on the tracking payload |
| `core/domain.py` | payment/subscription/weekday/map constants and transition helpers |
| `packages/shared/domain.json` | additive; `rideTransitions` untouched |
| `config/settings.py`, `config/urls.py` | gateway/maps env vars, payment routes |
| `apps/mobile/.../ride_track.dart` | parses the new fields |
| `apps/mobile/.../live_tracking_card.dart` | ETA row, and an ETA-basis disclosure |
| `apps/mobile/.../ride_details_screen.dart` | map at the top, payment at the bottom |
| `apps/mobile/.../driver_active_ride_screen.dart` | reads the shared feed, shows the map |
| `apps/mobile/.../guardian_ride_screen.dart` | the same map widget |
| `apps/mobile/.../student_home.dart` | Monthly commute and Payments entry points |

No existing endpoint changed its contract. No migration altered an existing
column.

## Verification

| Check | Result |
|---|---|
| `manage.py check` · migration drift | clean · **no drift** |
| Backend tests | **413 passed** |
| `ruff check` (backend + scripts) · `ruff format --check` | clean |
| Admin typecheck / lint / tests / build | clean · **6 passed** · builds |
| `flutter analyze` | no issues |
| Flutter tests | **140 passed** |
| `gen_shared.py --check` | up to date |
| Scripted E2E (`make verify-phase4`) | **78/78 checks** |
| Direct PostgreSQL read | payment, plan, pings and schema confirmed |

**559 tests total** (413 backend + 6 admin + 140 mobile), up from 395.

Regression gate: the **289** Phase 0–3 backend tests and **100** Phase 0–3 Flutter
tests were run *before* any Phase 4 test was written, and all passed. The ride
lifecycle, guardian rules and tracking contract were not disturbed.

## Known limitations

- **The Razorpay HTTP client has never spoken to Razorpay.** No test key was
  available. The code is short and dependency-free (`urllib`), the signature
  scheme is identical to the sandbox provider's and is unit-tested, but the
  network call itself is unproven. It is marked so in its own docstring.
- **Google Static Maps has never rendered.** Same reason: no API key. The URL
  builder is tested; the image has not been seen. The app has been exercised only
  on the "Preview map" path.
- **No interactive map.** Static images and a `CustomPainter`, not
  `google_maps_flutter` — no pan, zoom or tap-to-pick. Adding the plugin needs
  native platform configuration this phase did not take on.
- **No refunds.** REFUNDED is a legal state with no endpoint to reach it.
- **No payment retry from a specific failed payment.** A student starts a new
  checkout instead; the failed record stays as history.
- **No admin payments view.** The admin panel still shows only the SOS queue.
- **Plan expiry is lazy**, on read. A plan can sit past `period_end` in the
  database until someone looks at it. Correct for a prototype, wrong for billing.
- One advisory oxlint warning (`set-state-in-effect`) in the admin SOS queue,
  unchanged from Phase 3. Lint still exits 0.

## Next

The two unproven integrations are both a key away from being real: set
`RAZORPAY_KEY_ID`/`RAZORPAY_KEY_SECRET` to a `rzp_test_` pair and the gateway path
takes over with no code change; set `GOOGLE_MAPS_API_KEY` and every client
switches to Google images. After that: FCM (the token store and `pushed_at` are
already waiting), then an admin payments view, then refunds.
