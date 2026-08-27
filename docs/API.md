# API reference

Base URL `/api/v1`. All ride endpoints require a bearer token
(`Authorization: Bearer <access>`). Interactive docs: `/api/docs`.

## Authentication

| Method | Path | Role | Purpose |
|---|---|---|---|
| POST | `/auth/register/` | — | Create a STUDENT, DRIVER or GUARDIAN account |
| POST | `/auth/token/` | — | Sign in (phone + password) → access/refresh |
| POST | `/auth/token/refresh/` | — | Refresh an access token |
| GET | `/auth/me/` | any | Current user, including `role` |

`ADMIN` cannot self-register; admins are created with `createsuperuser`.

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

| Method | Path | Purpose |
|---|---|---|
| GET | `/admin/sos/` | Open emergency alerts (the monitoring queue) |
| POST | `/sos/<id>/acknowledge/` | `TRIGGERED → ACKNOWLEDGED` |
| POST | `/sos/<id>/resolve/` | Close any alert |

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

## Notifications

Every ride lifecycle step writes a `Notification` for the student **and** for
their guardians who opted in — the guardian's copy is worded for a third party
("Sarah is on the way to…"). An SOS notifies guardians, admins and the raiser.

**No push is sent**: `pushed_at` stays null until Firebase Cloud Messaging is
integrated. `POST /notifications/devices/` stores a token for that phase and
enables nothing today. Clients poll.
