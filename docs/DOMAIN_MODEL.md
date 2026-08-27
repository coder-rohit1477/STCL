# Domain model

The 12 core entities required by the SRS, plus five supporting tables. All exist
in PostgreSQL as of Phase 0; later phases have only ever **added** nullable or
blank columns to them.

## Entity relationships

```
                            ┌──────┐
                            │ User │  role: STUDENT | DRIVER | ADMIN | GUARDIAN
                            └───┬──┘
        ┌───────────────────────┼───────────────────────┐
        │ 1:1                   │ 1:1                   │ 1:1
        ▼                       ▼                       ▼
┌────────────────┐      ┌───────────────┐        ┌──────────┐
│ StudentProfile │      │ DriverProfile │        │ Guardian │
└───┬────────────┘      └───┬───────────┘        └────┬─────┘
    │                       │ 1:N                     │
    │                       ▼                         │ N:1
    │                  ┌─────────┐                    │
    │                  │ Vehicle │                    │
    │                  └────┬────┘                    │
    │                       │                         │
    │  ┌────────────────────┴─────┐                   │
    │  │                          │                   │
    ▼  ▼                          ▼                   │
┌──────────────────────────────────────┐              │
│              Ride                    │◄─────────────┘
│  state machine: REQUESTED … COMPLETED│   guardian tracks the
└───┬─────────┬──────────┬─────────┬───┘   student's rides
    │         │          │         │
    ▼         ▼          ▼         ▼
┌────────┐ ┌────────┐ ┌──────┐ ┌──────────┐
│Payment │ │ Rating │ │ SOS  │ │Complaint │
└───┬────┘ └────────┘ │Event │ └──────────┘
    │ N:1              └──┬───┘
    ▼                     │ 1:N
┌──────────────┐          ▼
│ Subscription │      ┌──────────┐
└──────────────┘      │ SOSAlert │
                      └──────────┘

Notification ──► recipient User (+ optional Ride)
RideLocationPing ──► Ride        Geofence (standalone zones)
EmergencyContact ──► User        DeviceToken ──► User
```

## Entities

### Identity — `accounts`

**`User`** — one account table for all roles. Sign-in is by `phone`
(`USERNAME_FIELD`). Carries `role`, `is_phone_verified` (OTP), `is_active`.

**`StudentProfile`** — `university_id` (unique, the verification anchor),
`college_name`, `home_address`, `verification_state`.

**`DriverProfile`** — `licence_number`, `licence_document`, `identity_number`,
`identity_document`, `documents_submitted_at`, `verification_state`,
`rejection_reason`, `verified_by` (an ADMIN), `verified_at`, `is_online`,
`average_rating`. `can_accept_rides` is true only when verified **and** online —
that property is where the SRS's "an administrator must approve a driver" rule is
actually enforced.

`documents_submitted_at` is what separates *"waiting on the admin"* from *"waiting
on the driver"*: null means nothing has been handed in, so the driver is not in
anyone's queue. `verification_state` moves only through
`transition_verification_to()`, which refuses anything
`verificationTransitions` forbids — see
[ARCHITECTURE.md](ARCHITECTURE.md#six-state-machines-one-of-them-privileged).

**`Guardian`** — links a guardian's own `User` account to a `StudentProfile`.
A first-class entity, not a field: it carries its own permissions
(`can_view_live_location`, `receives_ride_notifications`, `receives_sos_alerts`)
because the SRS gives guardians their own portal and their own alerts. Unique per
(guardian, student) pair.

### Fleet — `fleet`

**`Vehicle`** — belongs to a `DriverProfile`. `registration_number` (unique),
make, model, colour, `seat_capacity`, `registration_document`,
`verification_state`, `is_active` (the driver's currently selected vehicle).

The RC is **not** approved separately: an admin reviews the licence, the ID and
the RC together, so `accounts.verification.approve` verifies the driver's active
vehicle in the same move. Registering a different vehicle deactivates the
previous one, which keeps `Ride.vehicle` unambiguous.

### Rides — `rides`

**`Ride`** — the central entity. Student (required), driver and vehicle
(nullable until accepted), `ride_type` (IMMEDIATE / SCHEDULED / SUBSCRIPTION),
`state`, pickup and drop-off address + lat/long, `scheduled_for`, `fare_amount`
(fixed — no surge pricing per the SRS), and lifecycle timestamps.

State changes must go through `transition_to()`. See
[ARCHITECTURE.md](ARCHITECTURE.md#the-ride-state-machine).

**`RideLocationPing`** — driver location samples for live tracking.
`is_simulated` marks demo-feed pings; the payload shape matches a real device.

**`Geofence`** — a named centre + radius zone, for constraining pickup and
drop-off points.

### Payments — `payments`

**`Subscription`** — a monthly commute plan: `period_start`, `period_end`,
`rides_included` (0 = unlimited), `rides_used`, `amount`, `state`.

**`Payment`** — one transaction, against a ride **or** a subscription. Carries
`method`, `state`, nullable Razorpay identifiers, and `is_sandbox`. A DB
constraint enforces `amount > 0`.

### Safety — `safety`

**`SOSEvent`** — one activation. Captures `latitude`/`longitude` and the ride
context at trigger time (ride is nullable — SOS can be raised outside a ride).
Tracks `state`, `acknowledged_by` (an ADMIN), `acknowledged_at`, `resolved_at`.

**`SOSAlert`** — per-recipient delivery record for one event: which contact or
user, which `channel` (PUSH / SMS / CALL), whether `delivered`. This is the audit
trail that proves an alert actually went out.

**`EmergencyContact`** — a user's contacts, ordered by `priority`.

### Engagement — `engagement`

**`Notification`** — a persisted, addressed message: `recipient`, `kind`,
`title`, `body`, optional `ride`, `is_read`, `pushed_at`, `push_error`.
Persisted rather than transient because the SRS requires ride and payment
reminders plus an admin-visible history — none of which survive if notifications
only live on the device.

**`DeviceToken`** — FCM registration tokens per user device.

**`Rating`** — post-ride, bidirectional (students rate drivers and vice-versa),
score 1–5. Constraints: one rating per rater per ride, and nobody can rate
themselves.

**`Complaint`** — user-reported issue: `raised_by` (any role), optional `ride`,
`subject`, `description`, `state`, `resolution_note` (the admin's response, which
the reporter reads), `handled_by` (an ADMIN) and `resolved_at`. Indexed on
`(state, -created_at)` for the admin queue and `(raised_by, -created_at)` for the
reporter's own list.

It carries its own four-state machine through `transition_to()`. Closing one
requires a response, and **nothing here touches `Ride.state`** — a resolved
complaint about a cancelled ride leaves that ride cancelled.

## SRS gaps this closes

The PBL report's class diagram omitted Guardian, SOS and Notification even though
all three are named functional requirements, and the ER diagram contained stray
entities from an unrelated banking diagram (`Customer` with a "Transaction/Loan"
flow, and `ZonalHeadOffice`). This implementation:

- models **Guardian**, **SOSEvent** and **Notification** as real tables with real
  relationships and permissions
- adds **SOSAlert** so alert delivery is auditable rather than assumed
- drops the unrelated banking entities entirely
- keeps fixed pricing (`fare_amount` on `Ride`, no surge model), matching the
  SRS's explicit exclusion of AI-based dynamic pricing
- makes the SRS's driver-approval requirement a real gate rather than a field: a
  `DriverProfile` reaches VERIFIED only through an admin-authenticated endpoint,
  the decision is attributed (`verified_by`), a rejection carries a reason the
  driver can act on, and `IsVerifiedDriver` refuses every ride endpoint until then
- gives `Complaint` an actual lifecycle and an admin response, so the report's
  complaint-handling requirement is a workflow rather than a table

The report should be corrected to match — see the notes in the project review.
