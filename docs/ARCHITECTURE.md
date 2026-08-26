# Architecture

## Overview

STCL follows the 3-tier client-server model described in the SRS.

```
┌─────────────────────┬──────────────────────┬─────────────────────┐
│  Flutter app        │  Flutter app         │  React admin panel  │
│  (Student)          │  (Driver / Guardian) │  (Admin)            │
│  ── one codebase, role-selected shell ──   │                     │
└──────────┬──────────┴───────────┬──────────┴──────────┬──────────┘
           │            HTTPS / JSON + JWT              │
           └────────────────────┬───────────────────────┘
                                ▼
                  ┌─────────────────────────────┐
                  │  Django + DRF (logic tier)  │
                  │  accounts  fleet  rides     │
                  │  payments  safety engagement│
                  └──────────────┬──────────────┘
                                 ▼
                  ┌─────────────────────────────┐
                  │  PostgreSQL (data tier)     │
                  └─────────────────────────────┘

        External: Google Maps · Razorpay · Firebase Cloud Messaging
                  (each optional — demo fallback when unconfigured)
```

## Presentation tier

**One Flutter codebase, not three apps.** `Session.role` drives a `switch` in
`_RoleGate` (`apps/mobile/lib/app.dart`) that selects the Student, Driver or
Guardian shell. Shared widgets live in `lib/shared/`, the API client in
`lib/core/api/`. Nothing about auth, networking or theming is duplicated per
role.

Admins are deliberately excluded from mobile: they sign in to the React panel.
The mobile app shows a redirect notice if an ADMIN token ever reaches it.

**React admin panel** (`apps/admin`) is a Vite SPA. It holds the JWT in
`localStorage` behind try/catch so private-mode browsers degrade to a
non-persistent session rather than crashing.

## Logic tier

Django apps are split by **domain**, not by technical layer:

| App | Owns |
|---|---|
| `core` | shared base model, the domain-contract loader, role permissions, health |
| `accounts` | `User`, `StudentProfile`, `DriverProfile`, `Guardian` |
| `fleet` | `Vehicle` |
| `rides` | `Ride`, `RideLocationPing`, `Geofence` |
| `payments` | `Payment`, `Subscription` |
| `safety` | `SOSEvent`, `SOSAlert`, `EmergencyContact` |
| `engagement` | `Notification`, `DeviceToken`, `Rating`, `Complaint` |

Dependencies flow one way: `core` ← `accounts` ← `fleet` ← `rides` ←
`payments` / `safety` / `engagement`. No cycles.

### Authentication and authorization

- **Identity:** one `User` table for all four roles, with a `role` column and
  role-specific data in profile tables. The SRS describes a single
  registration/verification system, so splitting users across four tables would
  have fought the requirements.
- **Login:** phone number is the `USERNAME_FIELD` — students and drivers sign in
  with a phone, not a username.
- **Tokens:** JWT access/refresh via `djangorestframework-simplejwt`.
- **Authorization:** `core/permissions.py` provides `IsStudent`, `IsDriver`,
  `IsGuardian`, `IsAdminRole`, `IsStudentOrGuardian` and `IsVerifiedDriver`.
  DRF defaults to `IsAuthenticated`, so an endpoint is closed unless it opts out.
- `IsVerifiedDriver` encodes a real SRS rule: a driver whose documents are still
  `PENDING` cannot act on rides, only an admin-approved one can.
- ADMIN accounts cannot self-register through the API; they are created with
  `createsuperuser` or from the Django admin.

## Data tier

PostgreSQL 18. Every entity inherits `TimeStampedModel`, which supplies:

- `public_id` (UUID) — the identifier exposed to clients, so ride and user IDs
  are not guessable sequential integers
- `created_at` / `updated_at`

Integrity is pushed into the database where it matters:

- `payment_amount_positive` — a payment cannot be zero or negative
- `cannot_rate_self` — a user cannot rate themselves
- `one_rating_per_rater_per_ride` — one rating per person per ride
- `unique_guardian_per_student` — no duplicate guardian links

## The shared domain contract

`packages/shared/domain.json` is the single source of truth for roles, ride
states and the legal transitions between them.

- The **backend** reads it at import time (`core/domain.py`) and builds Django
  `choices` from it.
- The **admin** and **mobile** apps use generated mirrors
  (`scripts/gen_shared.py`), each with its own test asserting the states and
  transitions match.

Three codebases, one definition. Adding a ride state is a one-line JSON edit plus
a regenerate, and the tests fail loudly if a mirror goes stale.

## The ride state machine

```
REQUESTED ──► ACCEPTED ──► DRIVER_ARRIVING ──► IN_PROGRESS ──► COMPLETED
    │             │               │
    └─────────────┴───────────────┴──────────► CANCELLED
```

Enforced by `Ride.transition_to()`:

- an unknown target raises `ValidationError`
- an illegal transition raises `InvalidStateTransition` → **HTTP 409**, and
  nothing is written
- timestamps (`accepted_at`, `started_at`, `completed_at`, `cancelled_at`) are
  stamped by the transition, not by callers

Consequences that matter for the demo: a ride in `IN_PROGRESS` cannot be
cancelled, a `COMPLETED` ride cannot be reopened, and no caller can skip
`REQUESTED → IN_PROGRESS`.

## External services and demo mode

Every third-party dependency is optional in this phase.
`GET /api/v1/health/` reports each as `configured` or `demo`:

```json
{
  "status": "ok",
  "database": "ok",
  "demo_mode": true,
  "contract_version": "0.1.0",
  "integrations": { "maps": "demo", "payments": "demo", "push": "demo" }
}
```

This is deliberate: a mentor demo must never die because a Razorpay key expired.
Live tracking will ship with a simulated driver-location feed
(`RideLocationPing.is_simulated`) whose payload shape is identical to a real
device's, so the UI behaves the same either way. Payments will use Razorpay
sandbox mode (`Payment.is_sandbox`).

## Deliberate non-goals for this phase

No Celery, no Redis, no Docker orchestration for the app tier, no WebSockets, no
CI pipeline. Live tracking will start as HTTP polling over `RideLocationPing`;
if that proves too coarse during the demo, it can be swapped for Channels later.
This is a prototype whose priority is a working end-to-end demo and an easy local
setup, so production infrastructure is out of scope until the flows exist.
