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
                  │  console (admin HTTP only)  │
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

**React admin panel** (`apps/admin`) is a Vite SPA with eight screens behind a
sign-in: Dashboard, Driver Verification, Students, Drivers, Rides, SOS,
Complaints, and a read-only Payments ledger. It holds the JWT in `localStorage`
behind try/catch so private-mode browsers degrade to a non-persistent session
rather than crashing, and retries once through `/auth/token/refresh/` on a 401 so
a panel left open over a long demo does not bounce the admin to sign-in. Refresh
tokens are single use (accounts/tokens.py), so the panel refreshes once for all
the calls that expired together, keeps the rotated token, and, if another tab
rotated first, uses the pair that tab stored.

Zero runtime dependencies beyond React: routing is a forty-line hash router
(`src/router.ts`), and every screen is built from four shared primitives in
`src/ui/`. One hook, `useEndpoint`, owns fetching, polling and the
loading/ready/error triple, so no screen reinvents them.

The panel holds **no authorisation logic**. A screen's buttons come from what the
backend allows; hiding one is a courtesy, not a control.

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
| `console` | **no models** — the admin panel's HTTP surface, mounted at `/api/v1/admin/` |

Dependencies flow one way: `core` ← `accounts` ← `fleet` ← `rides` ←
`payments` / `safety` / `engagement` ← `console`. No cycles.

`console` is last on purpose. It reads across every other app and owns none of
their rules: its three write endpoints delegate to
`accounts.verification` (approve/reject a driver),
`engagement.complaints` (move a complaint) and `safety.services`
(acknowledge/resolve an alert). One writer per concern, so the panel cannot become
a second place where the rules live. A schema read confirms zero `console_*`
columns.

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
- **Admin panel sign-in** is `POST /api/v1/admin/login/`. It is a wrapper around
  the shared token endpoint — tokens are minted with the same
  `RefreshToken.for_user`, so `/auth/token/refresh/` works on them — that adds a
  role gate **at issue time**: a student's correct password returns 403 and no
  token. Checking the role in the panel's JavaScript would have been advice; the
  token would still exist and still work against the API.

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
- `payment_settles_exactly_one` — a payment settles a ride or a plan, never both

## The shared domain contract

`packages/shared/domain.json` is the single source of truth for roles and for
every state machine in the system — ride, SOS, payment, subscription, document
verification and complaint — together with the legal transitions of each.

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

## Six state machines, one of them privileged

The ride machine is the only one that describes a trip. The other five run
alongside it and **none of them may move it**:

```
ride          REQUESTED → ACCEPTED → DRIVER_ARRIVING → IN_PROGRESS → COMPLETED
                                                                  ↘ CANCELLED
sos           TRIGGERED → ACKNOWLEDGED → RESOLVED
payment       PENDING → PAID → REFUNDED          ↘ FAILED
subscription  PENDING → ACTIVE → EXPIRED         ↘ CANCELLED
verification  PENDING → VERIFIED    ·  PENDING → REJECTED → PENDING
complaint     OPEN → IN_REVIEW → RESOLVED / DISMISSED
```

The rule is enforced structurally, not by convention: `safety/services.py`,
`accounts/verification.py` and `engagement/complaints.py` never import
`Ride.transition_to` and never write `ride.state`. Tests assert the ride row —
`updated_at` included — is byte-for-byte unchanged across an SOS, a payment, a
driver approval and a complaint's whole lifecycle.

Each machine has an identical guard: a `transition_to` (or
`transition_verification_to`) on the model that raises `InvalidStateTransition`
→ **409** rather than persisting a state the shared contract forbids. Approving a
driver twice, resolving an alert twice and reopening a complaint all fail for the
same reason, in the same way.

## External services and demo mode

Every third-party dependency is optional in this phase.
`GET /api/v1/health/` reports each as `configured` or `demo`:

```json
{
  "status": "ok",
  "database": "ok",
  "demo_mode": true,
  "contract_version": "0.2.0",
  "integrations": { "maps": "demo", "payments": "demo", "push": "demo" }
}
```

This is deliberate: a mentor demo must never die because a Razorpay key expired.
Live tracking uses a simulated driver-location feed
(`RideLocationPing.is_simulated`) whose payload shape is identical to a real
device's, so the UI behaves the same either way. Payments run in Razorpay sandbox
mode (`Payment.is_sandbox`), and every client that shows a map badges the
key-less fallback **"Preview map"** rather than borrowing Google's name.

Uploaded driver documents are served by Django in `DEBUG` only
(`config/urls.py`), with no access control beyond the URL. That is acceptable for
a local prototype and wrong for real identity documents, which need signed URLs
and a storage backend.

## Deliberate non-goals for this phase

*(Written at Phase 0, kept for the record.)* No Celery, no Redis, no Docker
orchestration for the app tier, no WebSockets, no CI pipeline. Live tracking
will start as HTTP polling over `RideLocationPing`; if that proves too coarse
during the demo, it can be swapped for Channels later. This is a prototype whose
priority is a working end-to-end demo and an easy local setup, so production
infrastructure is out of scope until the flows exist.

Since then CI, Docker and live push have arrived. Live tracking runs on Django
Channels: the API serves ASGI (gunicorn with uvicorn workers in the image,
daphne behind `runserver` locally, Windows included). Writes announce "ride
changed" after commit through a channel layer (Redis in production, in-memory
otherwise), and each socket rebuilds its snapshot with the exact code behind
`GET /rides/<id>/track/`. Polling stayed, as the fallback and a 30 s safety
net. Celery is still absent: nothing needs a job queue yet.
