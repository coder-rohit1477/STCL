# STCL — Student Commute and Logistics

A student-focused ride-booking and commute-management platform: a shared Flutter
app for students and drivers, a Django REST backend, and a React admin panel.

Built as a university PBL prototype. The implementation tracks the project SRS at
[`docs/STCL-PBL-Report.pdf`](docs/STCL-PBL-Report.pdf).

> **Status: Phase 2 — ride lifecycle and simulated live tracking.**
> A student books a ride; a driver accepts it and drives it through
> `DRIVER_ARRIVING → IN_PROGRESS → COMPLETED`, with a persisted location feed the
> student watches live. Cancellation is authorised per role and state. Google
> Maps, real GPS, payments, push notifications, subscriptions, guardian tracking
> and SOS are **not built yet**.
> See [`docs/PHASE-2.md`](docs/PHASE-2.md).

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
| Maps | Google Maps (demo fallback when no key) |
| Payments | Razorpay (sandbox) |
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

Fares are **fixed**: `max(base + distance_km × per_km_rate, minimum)`, computed
server-side from coordinates. No surge or dynamic pricing, per the SRS.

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
