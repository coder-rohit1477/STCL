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

## Driver

| Method | Path | Purpose |
|---|---|---|
| GET | `/driver/availability/` | My ONLINE/OFFLINE state and eligibility |
| POST | `/driver/availability/` | Go online or offline |
| GET | `/driver/requests/` | Open ride requests I may accept |
| GET | `/rides/<id>/` | One open request, or a ride assigned to me |
| POST | `/driver/requests/<id>/accept/` | Accept: `REQUESTED → ACCEPTED` |
| GET | `/driver/rides/active/` | Rides assigned to me, still in flight |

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

## Notifications

Creating and accepting a ride each write a `Notification` row for the student.
**No push is sent** — `pushed_at` stays null until Firebase Cloud Messaging is
integrated in a later phase. Clients observe state changes by re-fetching.
