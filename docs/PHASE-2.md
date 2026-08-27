# Phase 2 — ride lifecycle and simulated live tracking

The full ride lifecycle, driven by the driver and observed by the student, with
live driver location. Every state change and every location update is persisted
by the backend before any client shows it.

## Verified

```
ACCEPTED ──► DRIVER_ARRIVING ──► IN_PROGRESS ──► COMPLETED
                (+ arrived_at)

student's view, polled from GET /rides/<id>/track/ throughout:
  ACCEPTED         leg=None      prog=0.000   pos=—                    to_go=—
  DRIVER_ARRIVING  leg=APPROACH  prog=0.375   pos=26.837874,75.551180  to_go=1.50 km
  IN_PROGRESS      leg=TRIP      prog=0.500   pos=26.868075,75.631625  to_go=11.93 km
  COMPLETED        leg=None                   (trail retained as history)
```

Confirmed by the automated suite and by hand against a running server, with a
`psql` read afterwards showing all five lifecycle timestamps, seven persisted
location pings, and six notification rows with `pushed_at` still null.

## The "mark arrived" decision

Your four driver actions map to **three state transitions plus one milestone**:

| Action | Effect |
|---|---|
| Mark arriving | `ACCEPTED → DRIVER_ARRIVING` |
| **Mark arrived** | **stamps `arrived_at`; state stays `DRIVER_ARRIVING`** |
| Start trip | `DRIVER_ARRIVING → IN_PROGRESS` |
| Complete trip | `IN_PROGRESS → COMPLETED` |

The ride state machine was locked to six states in Phase 0 and re-stated in
Phase 1, and none of them is `ARRIVED`. Rather than invent a seventh state, "the
driver is here and waiting" is a timestamped milestone inside the approach — a
real backend fact with its own endpoint, notification and UI treatment
("Waiting at pickup"), but not a new phase of the ride. `test_arrived_is_a_
milestone_not_a_state` asserts this, including that no `ARRIVED` state has crept
into the contract.

Starting the trip does **not** require marking arrival — arrival is bookkeeping,
not a gate.

## Delivered

### Backend
- `rides/tracking.py` — deterministic route geometry: `interpolate`,
  `approach_origin`, `distance_km`, `leg_for_state`, `next_simulated_point`.
- `rides/services.py` — `mark_arriving`, `mark_arrived`, `start_trip`,
  `complete_trip`, `cancel_ride`, `record_location`, `simulate_next_location`,
  `latest_location`, `location_trail`. Every state change re-reads the row under
  `SELECT … FOR UPDATE` and re-checks ownership and state inside the transaction.
- Transitions always go through `Ride.transition_to`; no service writes `state`
  directly, so the contract stays the single authority.
- `Ride.arrived_at`, `arriving_at`, `cancelled_by`, `has_arrived`, `is_trackable`,
  plus `Ride.TRANSITION_FIELDS` so callers persisting extra columns cannot forget
  a timestamp.
- Migration `rides/0003` — the new columns and an index on
  `(ride, -recorded_at)` for the trail query.
- `manage.py simulate_ride` — walks a ride through the whole lifecycle with a
  location trail, hands-free, through the same services the API uses.

### Cancellation rules

| Actor | May cancel from | May not |
|---|---|---|
| Student | `REQUESTED`, `ACCEPTED`, `DRIVER_ARRIVING` | `IN_PROGRESS` (no such edge in the contract) |
| Driver | `ACCEPTED`, `DRIVER_ARRIVING` | an unassigned `REQUESTED` ride — not theirs |
| Anyone | — | a ride already terminal |

Authorization is by **relationship**, not just role: a student may cancel only
their own ride, a driver only one assigned to them, and anyone else gets 404 so
they cannot probe for ride ids. `cancelled_by` records who did it, and the other
party is notified.

### Location: two feeds, one table

1. **Real device** — `POST /driver/rides/<id>/location/`, stored with
   `is_simulated=False`.
2. **Controlled simulation** — `POST /driver/rides/<id>/location/simulate/`. The
   server computes the next point from the ride's route and how many simulated
   pings that leg already has, then persists it with `is_simulated=True`.

The simulation is deterministic, not random: same ride, same state, same
sequence, every run (`test_simulation_is_deterministic`). Legs are separated by
`arriving_at`/`started_at`, so approach pings do not inflate trip progress —
`test_the_trip_leg_restarts_from_the_pickup` pins that down. Location is refused
outside `DRIVER_ARRIVING`/`IN_PROGRESS`.

### Mobile
- `RideTrack`, `LocationPing`, `TrackLeg` models.
- `RideTrackingController` — polls `GET /rides/<id>/track/` every 4s, stops
  itself when the ride reaches a terminal state, and stops on screen dispose.
  Its only job is deciding *when* to ask; it never moves a driver.
- `DriverActiveRideScreen` — exactly one lifecycle action offered at a time,
  derived from the ride's state, plus the location feed and a timeline of backend
  timestamps.
- `LiveTrackingCard` — driver coordinates, leg progress bar, distance remaining,
  update count, and an explicit "feed is simulated" disclosure.
- Cancellation from both sides, each behind a confirmation dialog.

## Honesty about what this is

- **No Google Maps.** The student sees coordinates, a progress bar and distance,
  not a map. The card says so.
- **No real GPS.** The driver's location control is labelled `SIMULATED`, and the
  student is told the feed is simulated. The real-device endpoint exists and is
  tested, but nothing on the phone reads a GPS sensor.
- **No FCM.** Six notification rows are written per completed ride; `pushed_at`
  stays null. Clients see changes by polling.
- **No Razorpay.** The fare is shown and stored; no payment is taken.

## Verification

| Check | Result |
|---|---|
| `manage.py check` | no issues |
| `makemigrations --check` | no drift |
| Backend tests | **173 passed** |
| `ruff check` / `format --check` | clean |
| Admin typecheck / lint / tests / build | clean · **6 passed** · builds |
| `flutter analyze` | no issues |
| Flutter tests | **77 passed** |
| `gen_shared.py --check` | up to date |
| `make test-all` / `make lint` | pass |

**256 tests total** (173 backend + 6 admin + 77 mobile).

### Tests added — 123

**Backend (+89).** `tests/test_ride_lifecycle.py` covers the full path, each
timestamp, monotonicity, the arrived-milestone rules, an invalid-transition
matrix, a loop cross-checking the API against the contract state by state,
unauthorized attempts from every angle, and all the cancellation rules.
`tests/test_tracking.py` covers the pure geometry, location persistence and its
refusals, simulation determinism and convergence, leg separation, retrieval
authorization, and the `simulate_ride` command.

**Mobile (+44).** `test/lifecycle_flow_test.dart` and `test/tracking_test.dart`
drive the real client stack against a scripted HTTP layer.

## Three bugs found while building this

**`FOR UPDATE cannot be applied to the nullable side of an outer join.**
`select_for_update()` with `select_related` on the nullable `driver` FK produced
a LEFT OUTER JOIN that PostgreSQL refuses to lock — every lifecycle endpoint
returned 500. Fixed with `select_for_update(of=("self",))`, which locks only
`rides_ride`. Phase 1's `accept_ride` had not hit this because it only
select_related the non-nullable `student`.

**Polling timer leaked on navigation.** `RideDetailsScreen.dispose()` called
`context.read<RideTrackingController>()`, but looking up an inherited widget from
a deactivated element throws — so `stop()` never ran and the timer outlived the
screen. The controller is now captured in `didChangeDependencies`.

**A test that verified nothing.** `test_unverified_driver_cannot_drive_the_
lifecycle` used the `driver` fixture, which is the *same user* as
`verified_online_driver` — requesting the ride fixture verified them, so the
"unverified" driver was verified. Replaced with a test that revokes verification
mid-ride, which isolates the verification gate from the ownership gate.

Two UI layout fixes also came out of tests failing to find widgets a real user
could not have seen either: the driver's location feed and error panel now sit
above the reference cards, and the student's live tracking card sits directly
under the status banner.

## Next

Guardian tracking (the `Guardian` model and its permission flags already exist),
then payments, then FCM, then Google Maps replacing `tracking.interpolate`.
