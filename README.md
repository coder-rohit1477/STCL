# STCL — Student Commute and Logistics

A student-focused ride-booking and commute-management platform: a shared Flutter
app for students and drivers, a Django REST backend, and a React admin panel.

Built as a university PBL prototype. The implementation tracks the project SRS at
[`docs/STCL-PBL-Report.pdf`](docs/STCL-PBL-Report.pdf).

> **Status: Phase 4 — Payments, Maps and Visual Live Tracking.**
> On top of the booking flow, ride lifecycle and guardian/SOS layer: a student
> pays a fixed fare through a sandbox gateway with **server-side signature
> verification**, or covers their commute with a monthly plan that only a
> verified payment can activate. Student, driver and guardian screens all show a
> map of the ride from one shared tracking feed, with an ETA and remaining
> distance.
>
> **No real money moves** — the gateway is a sandbox. **Google Maps is
> unproven**: with no API key available, what has been seen working is the
> labelled "Preview map" fallback. Real GPS, push delivery, recurring billing and
> refunds are still **not built**.
> See [`docs/PHASE-4.md`](docs/PHASE-4.md).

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
make setup      # create the venv, install deps, run migrations
make backend    # Django on http://127.0.0.1:8000
make admin      # admin panel on http://localhost:5173
make test       # backend + admin test suites
make test-all   # the above plus the Flutter suite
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
`delivered=false` with a reason, and `Notification.pushed_at` stays null.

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
- [`docs/DEMO.md`](docs/DEMO.md) — demo accounts and the flow to show
- [`docs/PHASE-0.md`](docs/PHASE-0.md) — foundation phase
- [`docs/PHASE-1.md`](docs/PHASE-1.md) — booking flow phase
- [`docs/PHASE-2.md`](docs/PHASE-2.md) — lifecycle and tracking phase
- [`docs/PHASE-3.md`](docs/PHASE-3.md) — guardian, SOS and notifications phase
- [`docs/PHASE-4.md`](docs/PHASE-4.md) — payments, maps and visual tracking phase
