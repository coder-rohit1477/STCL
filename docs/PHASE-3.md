# Phase 3 — Guardian, SOS and Notifications

Guardian tracking, emergency alerts and a notification inbox, integrated into the
existing ride lifecycle **without changing the ride state contract**.

## Verified — the acceptance chain

```
Student → Active Ride → SOS → backend creates SOS → PostgreSQL confirms SOS
       → Notification records created
       → Guardian accesses the authorised student's active ride
       → Guardian sees the current ride state and location
       → Admin sees the active SOS
```

Walked by hand against a running server. Evidence:

```
2  SOS created           state=TRIGGERED  student=Sarah Sharma (MUJ2427010101)
                         ride=DRIVER_ARRIVING  alerts=3
                         -> ADMIN             Asha Menon    via PUSH  delivered=False
                         -> GUARDIAN          Meera Sharma  via PUSH  delivered=False
                         -> EMERGENCY_CONTACT Meera Sharma  via SMS   delivered=False

3  psql confirms         public_id | TRIGGERED | Sarah Sharma | MUJ2427010101
                         ride_state=DRIVER_ARRIVING | 26.838500,75.552000

4  notifications         ADMIN    | Asha Menon   | SOS | Emergency alert      | no_push=t
                         GUARDIAN | Meera Sharma | SOS | Emergency alert      | no_push=t
                         STUDENT  | Sarah Sharma | SOS | Emergency alert sent | no_push=t

   INVARIANT             ride state = DRIVER_ARRIVING | started_at = NULL
                                    | cancelled_at = NULL   ← untouched by the SOS

5  guardian access       follows Sarah Sharma as Mother | live_location=True
                         active rides visible: 1 (DRIVER_ARRIVING, David Kumar, RJ14-CA-2026)

6  guardian tracking     state=DRIVER_ARRIVING  leg=APPROACH  progress=0.375
                         position=26.837874,75.551180  to_go=1.50 km  trail=3

7  admin queue           TRIGGERED  Sarah Sharma  ride=DRIVER_ARRIVING  alerts=3
```

A scripted 28-check run (`p3_verify.py`) additionally proves permission
revocation, re-authorisation, isolation, and that the ride payload is **byte-for-byte
identical** across an SOS.

## The design, and what it did not disturb

### What Phase 0 had already built but never wired

`Guardian`, `EmergencyContact`, `SOSEvent`, `SOSAlert`, `DeviceToken`,
`IsGuardian` and `IsStudentOrGuardian` all existed with **zero usages** outside
admin registration. Phase 3 is mostly activation, not new modelling.

### The one place existing code had to change

`RideDetailView` and `RideTrackView` were `[IsStudent | IsDriver]` — guardians
were locked out. Both now admit `IsGuardian`, scoped to an authorised link, and
tracking is additionally gated on `can_view_live_location`. Nothing else about
either view moved.

### The ride state contract is untouched

`test_ride_transitions_map_is_unchanged_by_phase_3` asserts the six states and
their transitions are exactly what Phase 0 locked in.
`test_sos_and_ride_state_machines_are_disjoint` asserts the two machines share no
state names. `safety/services.py` never imports `Ride.transition_to` and never
writes `ride.state`.

An SOS gets **its own three-state machine** in the contract
(`sosTransitions`), added alongside `rideTransitions` rather than into it:

```
TRIGGERED ──► ACKNOWLEDGED ──► RESOLVED
    └──────────────────────────────┘
```

### Reconciling the requested SOS shape

| Requested | Existing | Decision |
|---|---|---|
| `student` | `raised_by` (User) | **Added** a `student` FK — guardian fan-out and the admin queue filter on it directly. `raised_by` stays for audit. |
| `ride` | ✅ | kept, nullable — an alert can be raised outside a ride |
| `triggered_at` | `created_at` | exposed as `triggered_at`; **no second column**, so the two can never disagree |
| `status` | `state` | kept **`state`** — every other entity (ride, payment, subscription, complaint) uses `state`; renaming for SOS alone would fracture the convention |
| `resolved_at`, lat/lng, `id` | ✅ | kept |

### Guardian: one-to-many, and why

`Guardian.user` was a `OneToOneField`, which made its own
`UniqueConstraint(user, student)` **unreachable dead code** — the original intent
was clearly one guardian to many students. Changed to a `ForeignKey`, so a parent
with two children at the university is expressible and the constraint now does
real work. Safe: the `guardian_profile` accessor had no usages.

### Guardian authorisation flow

No new entities. Uses Phase 1 registration plus the student's own act:

1. the guardian registers themselves with role `GUARDIAN`
2. the **student** authorises them by phone, choosing what they may see
3. the student can adjust the permissions, or revoke entirely

`authorised_at` is what makes a link real — an unauthorised row confers nothing
anywhere (`test_an_unauthorised_link_confers_nothing`).

### Guardian access is read-only by construction

Every mutating ride endpoint requires `IsStudent`, `IsDriver` or
`IsVerifiedDriver`, none of which a guardian can satisfy. A parametrised test
fires a guardian token at **nine** mutating endpoints and asserts 403 plus an
unchanged ride state each time.

## Delivered

### Backend
- `engagement/services.py` — the single writer of `Notification` rows, with
  audience helpers (`guardians_of`, `admins`, `notify_guardians_of_ride`) and
  `pending_push_tokens` as the clean seam for FCM.
- `safety/services.py` — `raise_sos`, `_fan_out`, `acknowledge`, `resolve`, plus
  the visibility querysets.
- `accounts/services.py` — guardian authorise / update / revoke.
- `rides/services.py` — `notify_ride_parties` fans every lifecycle event out to
  the student *and* their guardians. The lifecycle code stays unaware of what a
  guardian is.
- 20 new endpoints (see [API.md](API.md)).
- Migrations `accounts/0002`, `safety/0002`.
- `seed_demo` now creates an authorised guardian and an emergency contact.

### Mobile
- **SOS button** on the student's active ride — prominent, one confirmation tap,
  and the confirmation dialog lists who the backend actually alerted.
- **Guardian home** — students, their granted permissions, and any ride under
  way; opens into a live tracking view that polls every 5s.
- **Notification inbox** for every role, with a badge in the shared app bar.

### Admin panel
- **Emergency queue** — open alerts with student, ride state, location and
  recipient count; acknowledge and resolve. Polls every 10s.

## Honesty about delivery

**No alert is actually delivered.** Every `SOSAlert` row is written
`delivered=False` with `failure_reason` explaining that no channel is integrated.
No SMS, no call, no push. `Notification.pushed_at` stays null everywhere —
asserted by `test_nothing_is_ever_pushed_in_this_phase` and
`test_alerts_are_honest_about_not_being_delivered`. Both the student's
confirmation dialog and the admin queue say so on screen.

## Verification

| Check | Result |
|---|---|
| `manage.py check` · migration drift | clean · **no drift** |
| Backend tests | **289 passed** |
| `ruff check` / `format --check` | clean |
| Admin typecheck / lint / tests / build | clean · **6 passed** · builds |
| `flutter analyze` | no issues |
| Flutter tests | **100 passed** |
| `gen_shared.py --check` · `make test-all` · `make lint` | pass |
| Scripted E2E (`p3_verify.py`) | **28/28 checks** |

**395 tests total** (289 backend + 6 admin + 100 mobile), up from 256.

Regression gate: the 173 pre-existing backend tests and 77 pre-existing Flutter
tests were run **before** any Phase 3 tests were written, and all passed — the
ride lifecycle was not disturbed.

## Known limitations

- **The admin SOS queue has no automated test.** The admin panel has no DOM test
  harness (no jsdom, no testing-library), and adding one is a dependency decision
  worth making deliberately rather than in passing. The endpoints it calls are
  covered by the backend suite and the E2E script; the panel itself is verified
  only by typecheck, build and manual use.
- **Admin sign-in does not exist**, so the queue takes a pasted access token. The
  panel says this on screen.
- **No emergency-contact UI.** The endpoints and tests exist; `seed_demo` creates
  one. A student cannot yet add contacts from the app.
- **No SOS location from a device.** The button sends the ride's last known
  tracked position, consistent with Phase 2 having no real GPS.
- One advisory oxlint warning (`set-state-in-effect`) on the queue's polling
  effect. The `setState` happens after an `await`, so the rule is being
  conservative; lint still exits 0.

## Next

Firebase Cloud Messaging is now a small, well-bounded change:
`engagement/services.pending_push_tokens` already returns the tokens, and
`pushed_at`/`push_error` are waiting to be filled in. After that, payments, then
Google Maps replacing `tracking.interpolate`.
