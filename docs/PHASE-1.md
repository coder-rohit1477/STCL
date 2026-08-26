# Phase 1 — end-to-end booking flow

The first complete vertical slice: a student books a ride, a driver sees and
accepts it, and the student sees the accepted state with driver details — all
through the real API and database.

## Verified

**Student creates ride → REQUESTED → driver sees request → driver accepts →
ACCEPTED → student sees driver.**

Confirmed twice: by the automated suite, and by hand against a running server
with a `psql` read in the middle to prove the database — not app state — is the
source of truth. Step-by-step evidence is in the Phase 1 report; the flow is
reproducible with the commands in [DEMO.md](DEMO.md).

## Delivered

### Backend
- `rides/fares.py` — deterministic fixed-fare calculation (haversine distance ×
  per-km rate, floored at a minimum). No surge, no time dependence.
- `rides/services.py` — `create_ride`, `accept_ride`, `available_rides_for`,
  `active_rides_for`, `validate_schedule`, and the notification hook. Business
  rules live here, not in views.
- `rides/serializers.py` — three distinct read shapes: student view (with
  driver/vehicle), driver view (with student), fare quote.
- `rides/views.py` + `rides/urls.py` — 9 endpoints, all role-guarded.
- `rides/management/commands/seed_demo.py` — idempotent demo seeding, refuses to
  run outside demo mode.
- Migration `rides/0002` — `ride_type` default `NOW`, plus indexes on
  `(driver, state)` and `(student, -created_at)`.
- `Ride.pickup_at` — effective pickup time, so clients need not branch on
  `ride_type`.

### Contract
`rideTypes.IMMEDIATE` renamed to **`NOW`** to match the Phase 1 specification,
regenerated into the TypeScript and Dart mirrors. Safe: no ride rows existed.

`scripts/gen_shared.py` now formats its Dart output through `dart format` inside
the mobile package, so `dart format` and `gen_shared.py --check` no longer
disagree.

### Mobile
- Models: `Ride`, `DriverSummary`, `VehicleSummary`, `StudentSummary`,
  `FareQuote`, `DriverAvailability`, `Place`.
- `RidesRepository` — every ride call in one place.
- `StudentRidesController` / `DriverRidesController` — loading and error state,
  with all errors mapped to user-facing sentences.
- `ApiClient` — added list GETs, `NetworkException`, and
  `ApiException.userMessage` (reads DRF `detail`/field errors, falls back per
  status code, never leaks a trace).
- Student screens: dashboard, book ride, confirmation, ride details, history.
- Driver screens: dashboard with availability switch, request queue, request
  details with Accept, active rides.
- Shared: `TripRoute`, `RideStateChip`, `ErrorPanel`, `EmptyState`, formatting.

### Docs
[API.md](API.md), [DEMO.md](DEMO.md), and this file.

## Not built (deliberately)

| Area | State |
|---|---|
| Google Maps | Not integrated. Locations are a curated coordinate list; the API already takes lat/long. |
| Live GPS tracking | `RideLocationPing` table exists; nothing writes to it. |
| Razorpay | Not integrated. Fare is calculated and stored; **no payment is taken**. |
| Firebase Cloud Messaging | Not integrated. `Notification` rows are written; `pushed_at` stays null. Clients re-fetch. |
| Monthly subscriptions | `SUBSCRIPTION` booking type is rejected with a 400. |
| Admin panel screens | Untouched; backend is compatible with future ride monitoring. |
| Later ride states | `DRIVER_ARRIVING`, `IN_PROGRESS`, `COMPLETED` and cancellation are defined and guarded, but have no endpoint or UI. |

## Verification

| Check | Result |
|---|---|
| `manage.py check` | no issues |
| `makemigrations --check` | no drift |
| Backend tests | **84 passed** |
| `ruff check` / `ruff format --check` | clean |
| Admin typecheck / lint / tests / build | clean, 6 passed, builds |
| `flutter analyze` | no issues |
| Flutter tests | **33 passed** |
| `gen_shared.py --check` | up to date |
| `make test-all` / `make lint` | pass |

**123 tests total** (84 backend + 6 admin + 33 mobile).

## Tests added

**Backend (50 new).** `tests/test_booking_flow.py` covers the full happy path,
ride creation and validation, driver eligibility, acceptance races and
authorization. `tests/test_fares.py` covers determinism, symmetry, the minimum
fare, monotonicity, and that the fare does not vary with time of day.

**Mobile (23 new).** `test/booking_flow_test.dart` and
`test/driver_flow_test.dart` drive the real `ApiClient`, repository and
controllers against a scripted HTTP layer (`test/support/fake_api.dart`), so the
screens are exercised through actual JSON rather than injected view models.

## Two fixes worth noting

**Errors were unreachable on the booking screen.** The action button is pinned to
the bottom but its error panel sat inside the lazily-built `ListView`, far above
the fold — a user could tap Book and see nothing happen. The panel now sits
directly above the button. Found by a widget test failing to locate text that a
real user also could not have seen.

**`require_trailing_commas` was removed** from the Flutter lint set: it
contradicts the Dart 3.7+ formatter, which owns comma placement. `dart format`
is now the sole authority on layout.

## Next

`ACCEPTED → DRIVER_ARRIVING → IN_PROGRESS → COMPLETED` plus cancellation rules,
reusing the same state machine and role guards. After that, live tracking over
`RideLocationPing` (simulated feed first), then payments, then push.
