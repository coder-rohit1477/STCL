# STCL — Student Commute and Logistics

A student-focused ride-booking and commute-management platform: a shared Flutter
app for students and drivers, a Django REST backend, and a React admin panel.

Built as a university PBL prototype. The implementation tracks the project SRS at
[`docs/STCL-PBL-Report.pdf`](docs/STCL-PBL-Report.pdf).

> **Status: Phase 6 — Final Demo Readiness.** Feature work finished in Phase 5;
> this phase made the prototype demonstrable and honest about what has actually
> been seen working.
>
> The **admin panel is now verified in a real browser** — 157 checks across all
> eight screens, light and dark, desktop and mobile widths, plus induced API
> failures — which every earlier phase had to disclaim. `seed_demo` produces a
> full demonstration dataset so no screen is ever empty, and
> [`docs/MENTOR_DEMO.md`](docs/MENTOR_DEMO.md) is an 8-minute script that creates
> nothing by hand.
>
> **Not proven:** the Flutter app has never been launched — this machine has no
> Android SDK, no Java runtime and an incomplete Xcode, so **no APK exists**.
> Google Maps and Razorpay have never been contacted (no keys); push, SMS and
> calls are not implemented; GPS is a labelled server-side simulation.
> See [`docs/PHASE-6.md`](docs/PHASE-6.md) and
> [`docs/SRS_IMPLEMENTATION_MATRIX.md`](docs/SRS_IMPLEMENTATION_MATRIX.md).

## Repository layout

```
apps/
  mobile/          Flutter app — Student, Driver and Guardian experiences (one codebase)
  admin/           React + TypeScript + Vite admin web panel
backend/
  api/             Django + Django REST Framework, PostgreSQL
packages/
  shared/          domain.json — the canonical roles / ride-state contract
docs/              architecture, setup and domain notes
scripts/           setup and code-generation helpers
```

## Technology

| Concern | Choice |
|---|---|
| Mobile | Flutter 3.47, Dart 3.13 (single codebase, role-based experiences) |
| Backend | Python, Django 6.1, Django REST Framework |
| Database | PostgreSQL 18 |
| Admin | React 19, TypeScript, Vite |
| Auth | JWT (`djangorestframework-simplejwt`) |
| Maps | Google Static Maps (labelled "Preview map" fallback when no key) |
| Payments | Razorpay sandbox — HMAC-SHA256 verified server-side, no real money |
| Push | Firebase Cloud Messaging (demo fallback when no key) |

External services are **optional** in this phase. With no API keys set the
backend runs in demo mode and `GET /api/v1/health/` reports which integrations
are live — nothing fails to boot because a production credential is missing.

## Quick start

Prerequisites: Python 3.12+, Node 20+, PostgreSQL 18, and the Flutter SDK for the
mobile app.

```bash
make setup       # create the venv, install deps, run migrations
make demo-reset  # build the demonstration dataset
make backend     # Django on http://127.0.0.1:8000
make admin       # admin panel on http://localhost:5175
```

Sign in to the panel as `+919000000303` / `demo-pass-1234`.

```bash
make test-all    # every test suite: 812 tests
make lint        # ruff, oxlint, tsc, flutter analyze
make verify-all  # every end-to-end acceptance script: 358 HTTP checks
```

Full instructions, including the Flutter app and the database options, are in
[`docs/SETUP.md`](docs/SETUP.md).

## The shared domain contract

Roles and the ride state machine are defined **once**, in
[`packages/shared/domain.json`](packages/shared/domain.json). The Django backend
reads that file directly; the TypeScript and Dart mirrors are generated:

```bash
python3 scripts/gen_shared.py           # regenerate
python3 scripts/gen_shared.py --check   # fail if stale (CI-friendly)
```

This is what stops the three codebases from disagreeing about what
`DRIVER_ARRIVING` means.

## Ride state machine

```
REQUESTED ──► ACCEPTED ──► DRIVER_ARRIVING ──► IN_PROGRESS ──► COMPLETED
    │             │               │
    └─────────────┴───────────────┴──────────► CANCELLED
```

`COMPLETED` and `CANCELLED` are terminal. Transitions go through
`Ride.transition_to()`, which raises HTTP 409 on an illegal move rather than
persisting a bad state — an in-progress ride cannot be cancelled, and a
completed ride cannot be reopened.

## Ride booking

The implemented slice, end to end:

```
REQUESTED ──► ACCEPTED ──► DRIVER_ARRIVING ──► IN_PROGRESS ──► COMPLETED
    │             │         (+ arrived_at)
    └─────────────┴──────────────┘ ──► CANCELLED
```

Marking arrival stamps `arrived_at` and leaves the ride in `DRIVER_ARRIVING` —
the contract has six states and no `ARRIVED`. Illegal transitions return **409**
and write nothing.

While a ride is under way the driver's location is persisted as
`RideLocationPing` rows and the student app polls `GET /rides/<id>/track/`. The
feed is a **controlled server-side simulation** in this phase, deterministic and
clearly labelled as simulated in both apps; the real-device endpoint exists
alongside it.

Student, driver and guardian screens all draw that one feed on a map, with an ETA
and the remaining distance. The map is a projection of data the feed already
carried — it adds no facts of its own. With `GOOGLE_MAPS_API_KEY` set the backend
builds real Google Static Maps URLs; without one, every client draws a route from
normalised geometry and badges it **"Preview map"**, never Google's name. The ETA
is `distance / 22 km/h` and says so: it is not traffic-aware.

## Driver verification

The SRS requires that an administrator approve a driver's documents before that
driver can access the platform. That is a gate, not a flag:

```
driver registers ──► submits documents ──► PENDING
                                             │
                              admin reviews  │  licence · government ID · vehicle RC
                                             ▼
                            APPROVE ──► VERIFIED ──► driver may go ONLINE
                            REJECT  ──► REJECTED ──► resubmit ──► PENDING
```

Submitting always lands a driver in PENDING **and takes them offline** — a
submission nobody has reviewed must not leave them in the dispatch pool. There is
no field on the request that could set a verification state, so a driver cannot
verify themselves; `VERIFIED` is terminal, so a verified driver cannot swap the
licence an admin approved. Approving verifies the driver's active vehicle in the
same move (the admin reviewed all three documents together) but does **not** put
them online — that stays their decision.

Every ride endpoint has checked `can_accept_rides` (verified **and** online) since
Phase 1. Phase 5 only added the two ends of the flow.

The mobile app submits document **reference numbers**; the API accepts multipart
uploads too, and each document reports `has_file` honestly. Where no scan is
attached, the admin panel says *"Number declared, no scan attached"* rather than
showing an empty frame.

## The admin panel

```
Admin ──► login ──► JWT ──► Admin panel
```

`POST /api/v1/admin/login/` is a wrapper around the shared token endpoint — the
same `RefreshToken.for_user`, so `/auth/token/refresh/` still works — that adds a
role gate **at issue time**: a student's correct password returns 403 and no
token. Checking the role in the panel's JavaScript would have been advice; the
token would still exist and still work against the API.

| Screen | Shows |
|---|---|
| Dashboard | live counts: students, drivers, verified, pending, active rides, completed, revenue, active SOS, open complaints |
| Driver Verification | the queue, the three documents, approve / reject with a reason |
| Students | the register, searchable |
| Drivers | every driver, at every verification state |
| Rides | requested · active · completed · cancelled, plus a ride detail with both parties, the vehicle, the map and an ETA |
| SOS | the emergency queue — acknowledge and resolve |
| Complaints | Open · In review · Resolved, with an admin response the reporter reads |
| Payments | a **read-only** ledger |

Every figure is a live aggregate — there is not a hardcoded number in the panel.

**What an admin cannot do.** Move a ride (`POST /admin/rides/<id>/` → 405), write
a payment (`POST /admin/payments/` → 405), or edit any student or driver record.
The lifecycle belongs to the assigned driver and a payment reaches PAID only by
presenting a signature the server verifies; no amount of admin authority
substitutes for either. The panel is a monitoring and approval surface, and its
three write endpoints delegate to the owning app's service so there is one writer
per concern.

The ride detail's map, ETA and remaining distance come from the *same* functions
the student and guardian screens use, over the same persisted pings — so the
admin view cannot disagree with the student's about where a driver is.

## Complaints

```
OPEN ──► IN_REVIEW ──► RESOLVED
   │           └─────► DISMISSED
   └──► RESOLVED / DISMISSED
```

Any role can file one, optionally against a ride they were party to — anyone else
gets 404. Only an admin moves one on, and closing it **requires** a response,
because "Resolved" with no explanation tells the student nothing. The response
appears on the reporter's own copy.

Resolving a complaint never moves the ride it is about, the same way an SOS never
does: the state machines are independent by construction, and tests assert the
ride row is unchanged across a complaint's whole lifecycle.

## Safety

An **SOS** has its own state machine, deliberately independent of the ride's —
raising or resolving an alert never moves a ride:

```
TRIGGERED ──► ACKNOWLEDGED ──► RESOLVED
    └──────────────────────────────┘
```

Pressing it records the alert and fans out to the student's emergency contacts,
their authorised **guardians**, and every admin — each as an auditable row.
A guardian's access is granted by the student, revocable at any time, and
**read-only**: no guardian token can reach any ride-changing endpoint.

Nothing is actually delivered in this phase: every alert row is written
`delivered=false` with a reason, and `Notification.pushed_at` stays null. An
admin sees an open alert in the panel's SOS queue within ten seconds and can
acknowledge or resolve it there.

## Payments

Fares are **fixed**: `max(base + distance_km × per_km_rate, minimum)`, computed
server-side from coordinates. No surge, dynamic or AI pricing, per the SRS.

No request in this API accepts an amount. A payment reaches `PAID` only by
presenting a signature the server verifies with HMAC-SHA256 — a client-side
"success" callback is not trusted and there is no field it could set to claim one.
A rejected signature is recorded as `FAILED` and that record is committed before
the 400 is returned.

```
payment       PENDING ──► PAID ──► REFUNDED
                  └──► FAILED

subscription  PENDING ──► ACTIVE ──► EXPIRED
                  │           └────► CANCELLED
                  └──► CANCELLED
```

Both are separate from the ride's state machine on purpose: **no payment outcome
ever moves a ride.** Card numbers, CVVs and raw credentials are never stored —
the payment table holds an order id, a payment id, a signature and an outcome.

A **monthly plan** is created `PENDING` and activated by the server when its
payment verifies. It covers rides on its route (matched by coordinates within
250 m) while it has rides left. Billing is not automatic: one test payment
activates one month.

Try it with the seeded demo accounts — see [`docs/DEMO.md`](docs/DEMO.md):

```bash
cd backend/api && ./.venv/bin/python manage.py seed_demo
```

## Documentation

- [`docs/SETUP.md`](docs/SETUP.md) — development setup, per-app commands
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — layers, request flow, decisions
- [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) — the 12 core entities and how they relate
- [`docs/API.md`](docs/API.md) — endpoints, payloads, authorization rules
- [`docs/DEMO.md`](docs/DEMO.md) — prerequisites, startup, accounts, reset, limitations
- [`docs/MENTOR_DEMO.md`](docs/MENTOR_DEMO.md) — the 8-minute presentation script
- [`docs/SRS_IMPLEMENTATION_MATRIX.md`](docs/SRS_IMPLEMENTATION_MATRIX.md) — every SRS requirement, mapped and status-marked
- [`docs/PHASE-0.md`](docs/PHASE-0.md) — foundation phase
- [`docs/PHASE-1.md`](docs/PHASE-1.md) — booking flow phase
- [`docs/PHASE-2.md`](docs/PHASE-2.md) — lifecycle and tracking phase
- [`docs/PHASE-3.md`](docs/PHASE-3.md) — guardian, SOS and notifications phase
- [`docs/PHASE-4.md`](docs/PHASE-4.md) — payments, maps and visual tracking phase
- [`docs/PHASE-5.md`](docs/PHASE-5.md) — admin panel, admin auth and driver verification
- [`docs/PHASE-6.md`](docs/PHASE-6.md) — final demo readiness, browser verification
