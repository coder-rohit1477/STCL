# Phase 5 — Admin Panel, Admin Authentication and Driver Verification

A real admin panel behind a real sign-in: seven screens, live figures, and the
document-approval gate the SRS requires before a driver can work. Built on the
Phase 0–4 endpoints without changing any of their contracts.

```
Admin
├── Dashboard              live counts of users, rides, revenue, alerts
├── Driver Verification    the queue, the three documents, approve / reject
├── Students               the register
├── Drivers                every driver, at every verification state
├── Rides                  requested · active · completed · cancelled, + detail with map
├── SOS                    the emergency queue, carried over from Phase 3
└── Complaints             Open · In review · Resolved
    Payments               a small read-only ledger
```

## Verified — the acceptance chain, end to end

```
1. admin login            POST /admin/login/ → JWT pair + who it belongs to
   student credentials    403 — and no token is issued at all
   wrong password         403 — same body as an unknown phone number
   student token          403 on dashboard, drivers, rides, sos

2. driver registers       PENDING, has_submitted_documents=false
   tries to go online     403 "documents are still pending admin verification"
   submits documents      PENDING — and the request also sent
                          verification_state=VERIFIED, is_online=true, both ignored
   registers a vehicle    RC created PENDING (the request claimed VERIFIED)

3. admin queue            the driver is listed, three documents reviewable
                          LICENCE / IDENTITY / VEHICLE_RC, has_file=false each
   student approves       403
   driver approves self   403
   admin approves         VERIFIED · verified_by "Asha Menon" · RC → VERIFIED
                          is_online still false — approving is not a decision to work
   admin approves again   400
   queue                  the driver has left it

4. driver refreshes       VERIFIED
   goes online            200 · can_accept_rides=true

5. student books          REQUESTED
   the new driver accepts ACCEPTED

6. admin Rides ?ACTIVE    the ride, with Sarah Sharma · Verify Me · RJ14-CZ-… · ACCEPTED
   admin Rides ?REQUESTED the same ride is NOT in the active tab
   ride under way + ping  IN_PROGRESS
   admin ride detail      licence · distance 19.09 km · eta 52 min
                          eta_basis ESTIMATE_FIXED_SPEED · map mode CANVAS
   same as the student    latitude and eta identical to GET /rides/<id>/track/
   POST the ride detail   405 — there is no admin path that moves a ride

7. student SOS            TRIGGERED, carrying the IN_PROGRESS ride, 3 recipients
   admin SOS queue        the alert, with the student, the location, the ride state
   admin acknowledges     ACKNOWLEDGED
   the ride               still IN_PROGRESS ← an SOS never moves a ride
   admin resolves         RESOLVED

8. student complains      OPEN — the request said RESOLVED and was ignored
   student reads queue    403
   student moves own      403
   admin → IN_REVIEW      200
   admin → RESOLVED, ""   400 — closing needs a response the student will see
   admin → RESOLVED       response + handled_by recorded, student can read it
   the ride               still COMPLETED ← a complaint never moves a ride
   admin reopens          400

9. dashboard              students 4 · drivers 4 (2 verified, 2 pending)
                          rides 0 active / 7 completed · revenue INR 30744.24
                          complaints 1 open, 1 in review, 1 resolved
   reject a second driver pending count falls, rejected count rises
                          ← the figures are aggregates, not a fixture
   that driver resubmits  REJECTED → PENDING, stale reason cleared

10. admin payments POST   405 — an admin cannot mark a payment paid
    ledger                no razorpay_signature in any row
    contract              rideTransitions and sosTransitions byte-for-byte as locked
```

**107/107 checks** in `scripts/verify_phase5.py`, over real HTTP against a running
server. Then read back straight out of PostgreSQL:

```
accounts_driver_profile
  David Kumar        VERIFIED  submitted=False online=True  verified_by=Asha Menon
  Rahul Verma        PENDING   submitted=True  online=False verified_by=None
  Verify Me cbf3df   VERIFIED  submitted=True  online=True  verified_by=Asha Menon
  Reject Me cbf3df   PENDING   submitted=True  online=False verified_by=None
      reason: Verification run — no real documents submitted.   ← then resubmitted

fleet_vehicle
  RJ14-CA-2026     VERIFIED  active=True  David Kumar
  RJ14-CB-0606     PENDING   active=True  Rahul Verma      ← waiting in the queue
  RJ14-CZ-cbf3     VERIFIED  active=True  Verify Me cbf3df ← verified *with* its driver

engagement_complaint
  648c789f | OPEN      | Driver took a longer route        | ride=REQUESTED
  6f0b3cb8 | IN_REVIEW | App showed the wrong pickup point | ride=None
  ffc54a2a | RESOLVED  | Verification run complaint        | ride=COMPLETED | by=Asha Menon
      response: Checked by the verification run.

safety_sos_event   5 events, all RESOLVED, 3 alert rows each

columns added this phase
  accounts_driver_profile.documents_submitted_at   timestamp with time zone
  accounts_driver_profile.identity_number          character varying

columns in any console_* table: 0     ← the admin app holds no models
ride states in db: ['COMPLETED', 'REQUESTED']   ← still no ARRIVED state
```

## Honest status of every Phase 5 claim

| Claim | Status |
|---|---|
| Admin sign-in with phone + password, JWT, no pasted tokens | **IMPLEMENTED** |
| Non-admin refused a panel token at issue time | **IMPLEMENTED** |
| Dashboard from live aggregates | **IMPLEMENTED** |
| Driver document submission → PENDING → admin approval → VERIFIED → ONLINE | **IMPLEMENTED** |
| Rejection with a reason, and resubmission | **IMPLEMENTED** |
| Driver vehicle registration, RC verified with the driver | **IMPLEMENTED** |
| Ride monitoring: all five stages, student, driver, vehicle, fare, state | **IMPLEMENTED** |
| Ride detail with map, ETA and remaining distance | **IMPLEMENTED** — same feed the student reads |
| SOS dashboard | **IMPLEMENTED** — Phase 3 endpoints, now behind a login |
| Complaint lifecycle with an admin response | **IMPLEMENTED** |
| Student and driver registers | **IMPLEMENTED** — read-only |
| Payments section | **IMPLEMENTED** — read-only, no write path exists |
| Document **file** upload from the mobile app | **NOT IMPLEMENTED** — see below |
| Google Static Maps in the panel | **FALLBACK IN USE** — no API key, "Preview map" |
| The panel rendered in a browser | **NOT VERIFIED** — see Known limitations |
| Admin-initiated refunds | **NOT IMPLEMENTED** |
| Admin editing a student or driver record | **NOT IMPLEMENTED** — deliberately |
| Push notification of a verification decision | **NOT IMPLEMENTED** — `pushed_at` still null |

## Design decisions worth defending

### The role gate is at token-issue time, not in the panel's JavaScript

`POST /admin/login/` authenticates, then refuses a non-admin **before** issuing
anything. A student's correct password produces a 403 and no token.

The easier version was to sign in through the shared `/auth/token/` endpoint and
have the panel check `role === "ADMIN"` before rendering. That would have been
advice, not a control: the token would exist, and anyone holding it could call
the API directly. Checking in the view makes it a rule.

It is still a *wrapper*, not a second auth system — tokens are minted with the
same `RefreshToken.for_user`, so the existing `/auth/token/refresh/` works on
them unchanged. `verify_phase5.py` asserts exactly that.

### `console` is an app with no models

Every admin-panel endpoint lives in one app, `console`, mounted at
`/api/v1/admin/`. It has no models — a direct schema read confirms zero
`console_*` columns.

What it deliberately does not contain is the logic behind its three write
endpoints. Those delegate:

| Admin action | Owned by |
|---|---|
| approve / reject a driver | `accounts.verification` |
| move a complaint | `engagement.complaints` |
| acknowledge / resolve an alert | `safety.services` (Phase 3, untouched) |

So there is one writer per concern. An admin approving a driver runs the same
function a management command would, and the panel cannot become a second place
where the rules live.

### Submitting documents takes the driver offline

`submit_documents` sets `is_online = False`. A driver who was working and then
uploads a new licence must not keep taking rides on an unreviewed document — the
approval an admin gave was for the old one.

VERIFIED is terminal in this phase for the same reason inverted: a verified
driver cannot quietly swap the licence an admin approved. `POST /driver/documents/`
returns 400, and a test asserts the licence number in the database is unchanged.

### `has_file` is reported honestly, and the UI repeats it

The mobile app has no file picker (no plugin was added), so a driver submits
document *numbers*. The API accepts multipart uploads either way, and each
document in the payload carries both `has_reference` and `has_file`.

The admin panel prints **"Number declared, no scan attached"** rather than showing
an empty image frame, and the driver's own screen says the same. A reviewer can
see precisely what was and was not handed in. Overstating this would have been a
one-word change and would have made the whole verification screen a lie.

### The verification queue is "who is waiting on me", not "who exists"

`?awaiting_review=true` means PENDING **and** `documents_submitted_at IS NOT NULL`.
A driver who registered and submitted nothing is waiting on themselves; putting
them in the admin's queue would make the queue impossible to clear. They are still
listed under **Drivers**, marked "Not submitted".

### `state=ACTIVE` is a filter, not a ride state

`GET /admin/rides/?state=ACTIVE` maps to the three in-flight states at once, so
an admin can ask "what is on the road right now" without knowing the state
machine. `REQUESTED` is excluded on purpose — nobody is driving anywhere yet, and
counting it as active would overstate the fleet.

The shared contract still has exactly six ride states. `ACTIVE` exists only as a
query-string convenience, never as a value in the database.

### The admin ride detail reads the student's feed

`AdminRideDetailSerializer` calls `rides.maps.build_map`, `rides.maps.eta_minutes`
and `rides.tracking.distance_km` — the same functions the student and guardian
screens use, over the same persisted pings. `verify_phase5.py` asserts the
admin's latitude and ETA are identical to `GET /rides/<id>/track/`'s.

Writing a separate admin tracking query would have let the two screens disagree
about where a driver is, and in a demo they would have.

### Monitoring only — the admin cannot move a ride

There is no admin endpoint that advances, cancels or reassigns a ride. The
lifecycle belongs to the assigned driver, and Phase 2's row-locked service
functions enforce that. `POST /admin/rides/<id>/` returns **405**, and the ride
detail says so in the footer rather than hiding an absent capability.

Same for payments: **405** on the ledger. A payment reaches PAID only by
presenting a signature the server verifies with HMAC-SHA256, and no amount of
admin authority substitutes for one.

### Closing a complaint requires a response

`RESOLVED` or `DISMISSED` with an empty response is a 400. "Resolved" tells a
student nothing; the whole point of the SRS's complaint requirement is that
somebody answers.

`IN_REVIEW` does not require one — that is an acknowledgement, not an answer.

### Two more state machines, both independent of the ride's

```
verification  PENDING ──► VERIFIED
                  └────► REJECTED ──► PENDING     (resubmission)

complaint     OPEN ──► IN_REVIEW ──► RESOLVED
                 │           └─────► DISMISSED
                 └──► RESOLVED / DISMISSED
```

Both are in `packages/shared/domain.json` alongside the ride, SOS, payment and
subscription machines. Neither touches `Ride.state`: `accounts/verification.py`
does not import `rides.models`, and `engagement/complaints.py` never writes
`ride.state`. Tests assert the ride row is unchanged — `updated_at` included —
across a driver approval and across a complaint's whole lifecycle.

### A hash router instead of a routing library

The panel has eight screens and no nested layouts. `src/router.ts` is about forty
lines and has its own tests. The hash also means the built panel serves from any
static path without server rewrites. The admin panel still has **zero runtime
dependencies beyond React**.

### The revenue figures are strings, not floats

`RevenueSerializer` declares each amount as a `DecimalField`. The first version
left the revenue block as a plain `DictField`, and a test caught `259.08` arriving
at the panel as `259.07999999999998`. Money is rendered from the exact decimal
string the API sends; `rupees()` never re-rounds one.

Only PAID payments count as revenue. PENDING is not revenue, REFUNDED is reported
separately rather than netted silently, and `is_sandbox` is on the payload so the
dashboard can say **no real money has moved** instead of implying a bank balance.

## What changed outside the new code

Deliberately little. No existing endpoint changed its contract, and no migration
altered an existing column.

| File | Change |
|---|---|
| `packages/shared/domain.json` | **additive**: `verificationTransitions`, `complaintTransitions`; version 0.1.0 → 0.2.0 |
| `core/domain.py` | verification/complaint constants and transition helpers |
| `accounts/models.py` | two **new nullable/blank** columns + a verification state machine |
| `accounts/serializers.py`, `accounts/views.py` | driver profile and document submission, appended |
| `engagement/models.py` | complaint state machine + two indexes |
| `engagement/serializers.py`, `views.py`, `urls.py` | complaint shapes and the reporter's endpoints |
| `fleet/` | gained `serializers.py`, `views.py`, `urls.py` — it had only models |
| `config/settings.py`, `config/urls.py` | the `console` app, new routes, media served in DEBUG |
| `rides/management/commands/seed_demo.py` | a PENDING driver and two complaints, so the queues are never empty |
| `apps/admin/src/**` | rewritten around a shell, a session and eight screens |
| `apps/mobile/lib/features/verification/`, `complaints/` | new |
| `apps/mobile/.../driver_home.dart` | a verification card above the availability switch |
| `apps/mobile/.../student_home.dart`, `ride_details_screen.dart` | "Report a problem" |
| `apps/mobile/.../status_chip.dart` | verification and complaint pills, sharing one pill body |
| `tests/conftest.py` | `api` became a factory, so a test can hold two role sessions at once |

## Verification

| Check | Result |
|---|---|
| `manage.py check` · migration drift | clean · **no drift** |
| Backend tests | **554 passed** (413 → 554, +141) |
| `ruff check` (backend + scripts) · `ruff format --check` (backend) | clean |
| Admin typecheck · lint · tests · build | clean · clean · **70 passed** (6 → 70) · builds |
| `flutter analyze` | no issues |
| Flutter tests | **178 passed** (140 → 178, +38) |
| `gen_shared.py --check` | up to date |
| Scripted E2E (`make verify-phase5`) | **107/107 checks** |
| Direct PostgreSQL read | drivers, vehicles, complaints, alerts and schema confirmed |

**802 tests total** (554 backend + 70 admin + 178 mobile), up from 559.

Regression gate: the **413** Phase 0–4 backend tests, **140** Phase 0–4 Flutter
tests and **6** admin tests were run *before* any Phase 5 test was written, and
all passed. They were re-run after every change to the shared contract, the
driver model and the test harness. The ride lifecycle, tracking, guardian rules,
SOS machine and payment flow were not disturbed.

## Known limitations

- **The panel has not been rendered in a browser during this phase.** No browser
  automation was available in the environment. It typechecks, lints, builds
  (231 kB JS), and its API layer is covered by 70 unit tests; every endpoint it
  calls was exercised over HTTP by `verify_phase5.py`, and CORS plus a real
  sign-in were confirmed with `curl` from the panel's own origin. The *pixels*
  are unproven.
- **No document file upload from the mobile app.** A driver submits reference
  numbers. `POST /driver/documents/` accepts `multipart/form-data` and writes to
  `DriverProfile.licence_document` / `identity_document`, so a file picker plugin
  would light this up with no backend change — but nothing has uploaded a file
  yet, and the admin panel's "Open scan ↗" link is therefore untested against a
  real file.
- **Uploaded documents would be served by Django** in DEBUG only, with no access
  control beyond the URL. Fine for a prototype; wrong for real identity documents,
  which need signed URLs and a storage backend.
- **Google Static Maps in the panel has never rendered.** Same reason as Phase 4:
  no API key. The panel draws the SVG "Preview map" from the backend's normalised
  geometry and never uses Google's name on that path.
- **Nothing tells a driver they were approved except polling.** The notification
  row is written; `pushed_at` is still null. A driver finds out by pulling to
  refresh, and the app says the decision comes from an administrator.
- **The panel polls.** Dashboard 15 s, rides and SOS 10 s, verification 20 s.
  No websockets, so two admins working the same queue can each see a stale row
  for up to one interval. The backend refuses the second action, so the outcome
  is a clear error rather than a double-approve.
- **No pagination.** Every register is capped at 200 rows (`PAGE_LIMIT`), the same
  reasoning as the notification inbox. Fine for a prototype, wrong at scale — and
  a truncated list currently does not say it was truncated.
- **No admin-side edit of anything.** An admin cannot change a student's details,
  deactivate an account, reassign a ride or issue a refund. That is a scope
  decision, not an oversight: the panel is a monitoring and approval surface.
- **Student verification is not part of the review flow.** `StudentProfile`
  has a `verification_state` and the register shows it, but nothing moves it
  except `seed_demo`. The SRS anchors student verification to the university ID;
  approving those is not built.
- **`VERIFIED` is terminal**, so there is no way to suspend a driver through the
  API. The model's own `transition_verification_to` can do it (and a test uses it),
  but no endpoint reaches it.
- One deliberate `oxlint-disable` in `useEndpoint.ts`: the rule cannot see that
  every `setState` happens after an `await`. Lint exits 0 with no warnings.

## Next

The obvious three, in order of how much they add per unit of work:

1. **A file picker in the driver app.** The backend already accepts multipart; this
   is the last thing standing between the verification screen and a real document
   review.
2. **FCM.** The token store, the notification rows and `pushed_at` have been
   waiting since Phase 3. A driver would learn they were approved without polling.
3. **Refunds.** `REFUNDED` is a legal payment state with no endpoint reaching it,
   and the admin ledger is the natural place to start one.
