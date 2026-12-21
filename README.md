# STCL — Student Commute and Logistics

[![CI](https://github.com/coder-rohit1477/STCL/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/coder-rohit1477/STCL/actions/workflows/ci.yml)

A student-focused ride-booking and commute-management platform: a shared Flutter
app for students, drivers and guardians, a Django REST backend, and a React web
panel carrying both the administrator screens and the student portal.

Built as a university PBL prototype. The implementation tracks the project SRS at
[`docs/STCL-PBL-Report.pdf`](docs/STCL-PBL-Report.pdf).

> **Status: demo-ready prototype.** Phases 0–6 built the ride-booking product
> and made it demonstrable. A following arc added the other half of STCL — the
> **monthly commute**: pickup grouping, shared-cab rosters, the monthly fee
> engine, a student portal and post-ride driver ratings.
>
> The **admin panel is verified in a real browser** — 157 checks across all eight
> screens, light and dark, desktop and mobile widths, plus induced API failures.
> `make demo-reset` builds a complete demonstration dataset so no screen is ever
> empty, and [`docs/MENTOR_DEMO.md`](docs/MENTOR_DEMO.md) is an 8-minute script
> that creates nothing by hand.
>
> **Not proven, stated rather than implied.** The Flutter app runs as a **web
> build** (`make mobile-web`), checked in a real browser for the driver, student
> and guardian roles, but it has never run on a phone or emulator: the
> development machine has no Android SDK, no Java runtime and an incomplete
> Xcode. CI builds a release **APK on every pull request** (artifact
> `stcl-android-apk`), which proves the native build compiles; nobody has yet
> installed it on a device. On a phone the app keeps its tokens in the OS
> keychain; that code path is unit-tested but unrun on hardware (see
> [Staying signed in](#staying-signed-in)). Google Maps
> and Razorpay have never been contacted, because no keys are configured. Push,
> SMS and calls are not implemented, and GPS is a labelled server-side
> simulation. Monthly fees can be paid in the student portal through the
> sandbox; the Razorpay checkout is wired but **unverified** until test keys
> exist. See
> [`docs/PHASE-6.md`](docs/PHASE-6.md) and
> [`docs/SRS_IMPLEMENTATION_MATRIX.md`](docs/SRS_IMPLEMENTATION_MATRIX.md).

## Repository layout

```
apps/
  mobile/          Flutter app — Student, Driver and Guardian experiences (one codebase)
  admin/           React + TypeScript + Vite web panel — admin screens + student portal
backend/
  api/             Django + Django REST Framework, PostgreSQL
    core/          the one geodesic module, the shared-contract loader, health
    accounts/      users, roles, student / driver / guardian profiles
    fleet/         vehicles and cabs
    rides/         booking, the ride state machine, tracking, fares
    commute/       pickup clustering, cab rosters, the monthly fee engine
    payments/      Razorpay-sandbox payments and monthly plans
    safety/        SOS and the emergency fan-out
    engagement/    complaints, notifications, post-ride ratings
    console/       the admin panel's read and approval endpoints
    tests/         the backend test suite
packages/
  shared/          domain.json — the canonical roles / ride-state contract
docs/              architecture, API, domain model, setup and demo documentation
scripts/           code generation and end-to-end acceptance checks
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
| Serving | gunicorn + WhiteNoise in Docker; nginx for the panel image |
| CI / deploy | GitHub Actions; Render (API + panel) with Neon Postgres |

External services are **optional** in this phase. With no API keys set the
backend runs in demo mode and `GET /api/v1/health/` reports which integrations
are live — nothing fails to boot because a production credential is missing.

## Quick start

Prerequisites: Python 3.12+, Node 20+, PostgreSQL 18, and the Flutter SDK if you
want to run the mobile app's tests. `make help` lists every target.

```bash
make setup       # create the venv, install deps, copy .env files, run migrations
make demo-reset  # build the demonstration dataset
make backend     # Django on http://127.0.0.1:8000
make admin       # web panel on http://localhost:5175
```

`make setup` copies `backend/api/.env.example` to `backend/api/.env` and
`apps/admin/.env.example` to `apps/admin/.env.local`. Neither example file
contains a real credential — the defaults are local development values, and
every external integration is left blank so the backend boots in demo mode.

Sign in to the panel as `+919000000303` / `demo-pass-1234` for the admin
screens, or `+919000000101` / `demo-pass-1234` for the student portal. These are
seeded development accounts; the password comes from `STCL_DEMO_PASSWORD` and
`seed_demo` refuses to run unless `STCL_DEMO_MODE=True`.

Full instructions, including the Flutter app and the database options, are in
[`docs/SETUP.md`](docs/SETUP.md).

### Or: everything in Docker

```bash
make docker-up && make docker-seed   # db + API + panel, production images
```

## Deployment

The API ships as a Docker image (gunicorn, WhiteNoise, migrations on start) and
the panel as a static build; Postgres is any `DATABASE_URL`. `render.yaml`
deploys both to Render, and Render waits for CI to pass before it deploys a
commit. With `DJANGO_DEBUG` off the backend refuses the development secret key
and enforces HTTPS, HSTS and secure cookies; CI builds the image and checks each
of those on every PR. Setup, settings and known limits:
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

**Operating it.** Every response carries an `X-Request-ID` that also appears on
its JSON access-log line and its Sentry report (optional, off without a DSN), so
a single failed request can be traced end to end. Sign-in is rate limited per
client IP **and** per account, registration and token refresh per IP, with
counters shared across workers in the database cache.

### Ports

| Service | URL |
|---|---|
| Backend (Django) | <http://127.0.0.1:8000> — API under `/api/v1/` |
| Web panel (Vite) | <http://localhost:5175> |
| PostgreSQL | `localhost:5432` |

The panel's port is **pinned to 5175** with `strictPort: true` in
[`apps/admin/vite.config.ts`](apps/admin/vite.config.ts), so a clash fails
loudly instead of silently drifting onto another port and breaking CORS
mid-demo. `DJANGO_CORS_ALLOWED_ORIGINS` already allows it on both `localhost`
and `127.0.0.1`.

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
`RideLocationPing` rows. The feed is a **controlled server-side simulation** in
this phase, deterministic and clearly labelled as simulated in both apps; the
real-device endpoint exists alongside it.

### Live updates: pushed, with polling as the fallback

Student and guardian screens open a WebSocket to
`/api/v1/rides/<id>/track/live/` (Django Channels). Every location ping and
every state change is announced **after its transaction commits**, and each
open socket then re-reads the ride through the same access check and the same
serializer as `GET /rides/<id>/track/`. A push therefore can never show more
than the HTTP endpoint would: revoke a guardian's live location mid-ride and
their socket closes with 4403 before the next position is sent.

The app shows which route it is on: **Live** (pushed), **Updating** (polling
every few seconds because the socket is down) or **Paused** (ride over). While
live it still polls every 30 s as a safety net, because a broadcast is best
effort. A dropped socket falls back to fast polling and reconnects with backoff
(2 s → 30 s); an expired token (close 4401) is renewed and the socket reopened
at once. Measured in the browser: a new position reached both screens in
**≤ 0.3 s**, with no `/track/` request in between.

Across several server processes the announcements travel through Redis
(`REDIS_URL`). Without it, an in-memory layer is used and the container runs
**one** worker, so a push always reaches every socket.

Student, driver and guardian screens all draw that one feed on a map, with an ETA
and the remaining distance. The map is a projection of data the feed already
carried — it adds no facts of its own. With `GOOGLE_MAPS_API_KEY` set the backend
builds real Google Static Maps URLs; without one, every client draws a route from
normalised geometry and badges it **"Preview map"**, never Google's name. The ETA
is `distance / 22 km/h` and says so: it is not traffic-aware.

## Driver verification

The SRS requires that an administrator approve a driver's documents before that
driver can access the platform. That is a gate, not a flag:

```
driver registers ──► submits documents ──► PENDING
                                             │
                              admin reviews  │  licence · government ID · vehicle RC
                                             ▼
                            APPROVE ──► VERIFIED ──► driver may go ONLINE
                            REJECT  ──► REJECTED ──► resubmit ──► PENDING
```

Submitting always lands a driver in PENDING **and takes them offline** — a
submission nobody has reviewed must not leave them in the dispatch pool. There is
no field on the request that could set a verification state, so a driver cannot
verify themselves; `VERIFIED` is terminal, so a verified driver cannot swap the
licence an admin approved. Approving verifies the driver's active vehicle in the
same move (the admin reviewed all three documents together) but does **not** put
them online — that stays their decision.

Every ride endpoint has checked `can_accept_rides` (verified **and** online) since
Phase 1. Phase 5 only added the two ends of the flow.

The mobile app submits document **reference numbers**; the API accepts multipart
uploads too, and each document reports `has_file` honestly. Where no scan is
attached, the admin panel says *"Number declared, no scan attached"* rather than
showing an empty frame.

## The admin panel

```
Admin ──► login ──► JWT ──► Admin panel
```

`POST /api/v1/admin/login/` is a wrapper around the shared token endpoint — the
same `RefreshToken.for_user`, so `/auth/token/refresh/` still works — that adds a
role gate **at issue time**: a student's correct password returns 403 and no
token. Checking the role in the panel's JavaScript would have been advice; the
token would still exist and still work against the API.

| Screen | Shows |
|---|---|
| Dashboard | live counts: students, drivers, verified, pending, active rides, completed, revenue, active SOS, open complaints |
| Driver Verification | the queue, the three documents, approve / reject with a reason |
| Students | the register, searchable |
| Drivers | every driver, at every verification state |
| Rides | requested · active · completed · cancelled, plus a ride detail with both parties, the vehicle, the map and an ETA |
| SOS | the emergency queue — acknowledge and resolve |
| Complaints | Open · In review · Resolved, with an admin response the reporter reads |
| Payments | a **read-only** ledger |

Every figure is a live aggregate — there is not a hardcoded number in the panel.

**What an admin cannot do.** Move a ride (`POST /admin/rides/<id>/` → 405), write
a payment (`POST /admin/payments/` → 405), or edit any student or driver record.
The lifecycle belongs to the assigned driver and a payment reaches PAID only by
presenting a signature the server verifies; no amount of admin authority
substitutes for either. The panel is a monitoring and approval surface, and its
three write endpoints delegate to the owning app's service so there is one writer
per concern.

The ride detail's map, ETA and remaining distance come from the *same* functions
the student and guardian screens use, over the same persisted pings — so the
admin view cannot disagree with the student's about where a driver is.

## Complaints

```
OPEN ──► IN_REVIEW ──► RESOLVED
   │           └─────► DISMISSED
   └──► RESOLVED / DISMISSED
```

Any role can file one, optionally against a ride they were party to — anyone else
gets 404. Only an admin moves one on, and closing it **requires** a response,
because "Resolved" with no explanation tells the student nothing. The response
appears on the reporter's own copy.

Resolving a complaint never moves the ride it is about, the same way an SOS never
does: the state machines are independent by construction, and tests assert the
ride row is unchanged across a complaint's whole lifecycle.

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
`delivered=false` with a reason, and `Notification.pushed_at` stays null. An
admin sees an open alert in the panel's SOS queue within ten seconds and can
acknowledge or resolve it there.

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

## The monthly commute

STCL is not only a taxi app. Students who commute daily are grouped by where
they live, each group is given a shared cab, and each student is billed monthly
for the seat.

**The grouping rule is complete linkage:** two students may share a cab only if
**every** pair in that cab is within `STCL_CLUSTER_MAX_PAIRWISE_KM` (6 km by
default) of each other — not if they sit within 6 km of some centre. The
difference matters:

```
A ──3.5 km── B ──3.5 km── C

centroid radius    = 3.5 km   -> a "radius <= 6 km" rule accepts this
nearest neighbour  = 3.5 km   -> a nearest-neighbour rule accepts this
max pairwise A<->C = 7.0 km   -> only complete linkage refuses it
```

Because the distance between two groups is the *largest* distance between their
members, a merge can never produce a group wider than the threshold. The
invariant holds by construction, not by a check afterwards.

Each group is then offered the **smallest cab that fits**, so large vehicles
stay free for the groups that need them. Pickup order starts at the student
furthest from campus and works inward, ending at the campus geofence.

Grouping optimises for **proximity, not seat utilisation** — it can need more
cabs than an optimal packing would, and no claim of optimal packing is made
anywhere. A student who cannot be seated is reported by name with a reason
(`NO_VEHICLE_WITH_SUFFICIENT_CAPACITY`, `NO_COORDINATES`) rather than forced
into a cab that is too far away or over capacity.

[`commute/clustering.py`](backend/api/commute/clustering.py) imports no Django
and no models — coordinates in, groups out — so its tests run without a
database. Every result is deterministic: members are sorted by university id
before anything runs and ties resolve to the lowest id, so the same input always
produces the same groups.

```bash
cd backend/api && ./.venv/bin/python manage.py recompute_clusters --dry-run
```

## The monthly fee

The fee is a **monthly charge for a seat being available**, not a tally of rides
taken. Three rules are evaluated against the student's absences and the college
calendar:

| Rule | Condition | Reduction |
|---|---|---|
| `PERSONAL_SHORT_HOLIDAY` | longest absence of 1–7 scheduled commute days | 0% |
| `EXTENDED_ABSENCE` | longest absence over 7 scheduled commute days | 50% |
| `COLLEGE_HOLIDAY` | over 14 calendar days of shutdown in the month | 50% |

`PERSONAL_SHORT_HOLIDAY` is a rule, not the absence of one — it is evaluated,
recorded and explained in every breakdown, so *"a short holiday does not reduce
the fee"* is something the system **states** rather than something a reader
infers from silence.

When several rules fire the engine takes the **maximum** rate, never the sum. No
rule exceeds 50%, so a reduction can never exceed half and a bill can never
reach zero.

[`commute/fees.py`](backend/api/commute/fees.py) has no Django, no database and
no clock: `compute()` is a function of its arguments. Statements are calculated
once and **stored with their reasoning**, so the student's screen reads back
what they were actually charged — if the engine changed tomorrow, an old
statement would still say what it said. Thresholds, the base fee, the commute
weekdays and whether unassigned students are billed are all settings; see
[`backend/api/.env.example`](backend/api/.env.example).

```bash
cd backend/api && ./.venv/bin/python manage.py recompute_fees
```

## Staying signed in

An access token lasts **5 minutes**; a refresh token lasts **1 day** and is
**single use**. Both clients, the web panel and the Flutter app, follow the
same rule:

```
call ──► 401 ──► POST /auth/token/refresh/ (once) ──► 200 ──► retry the call
                                    │
                                    └─► 401 ──► session over: back to sign-in, saying why
```

- Every refresh returns a **new pair** and retires the refresh token it was
  given, so a copied token stops working the next time the real client
  refreshes.
- Calls that expire together **share one refresh**. Two panel tabs that
  refresh at the same instant are both answered (checked in a real browser:
  0.00 s apart, both accepted, both still signed in).
- A network failure or a server error during refresh does **not** end the
  session; nothing says the token is invalid.
- The app saves its tokens, so a restart or reload resumes the sign-in. If the
  backend is unreachable at launch, it offers **Retry** and keeps the sign-in.
- **Signing out revokes the session on the server** (`POST /auth/logout/`),
  then removes the saved tokens. The device forgets them first, so signing
  out never waits on the network. Each sign-in starts with fresh screen
  state, so the next user on a shared device never sees the last one's cab,
  rides or payments while their own load.
- `POST /auth/logout/all/` signs a user out of **every** device (a lost phone).
- Lifetimes come from `STCL_JWT_ACCESS_SECONDS` and `STCL_JWT_REFRESH_SECONDS`
  (defaults 300 and 86400); an access token outliving its refresh token is
  refused at start. The grace window is `STCL_JWT_REUSE_GRACE_SECONDS`
  (default 30).

### A stolen refresh token

A retired refresh token that comes back means two parties hold it, and the
server cannot tell the user from the thief. So it **revokes every session
that user has**, answers `401 token_reused`, and logs
`refresh token reused: revoked N session(s) for user …` (the account, never
the token). Within **30 s** of a rotation the same token is answered with a
fresh pair instead: two tabs refreshing together, or a phone whose network
dropped the reply, must not sign anyone out. Only a rotation opens that
window; a signed-out token never does. Rotation is decided under a row lock,
so simultaneous refreshes are handled one after the other.

**Where tokens live.** On Android and iOS, in the OS keychain
(`flutter_secure_storage`: Android Keystore, iOS Keychain with
`unlocked_this_device`, so tokens never leave the phone in a backup). An
update moves tokens saved by an earlier version out of plain storage, and a
reinstall starts signed out even though iOS keeps Keychain items. In a
browser, both clients use `localStorage`: "secure storage" on the web keeps
its key in the same place, and needs WebCrypto, which browsers withhold from
plain-http LAN addresses like the Windows demo. There the protection is the
server's: single-use, revocable tokens.

**Stated limits.** Access tokens are not tracked: revocation reaches them
when they expire, within 5 minutes. The keychain path is unit-tested and
compiles in CI's APK build, but has not run on a real phone.

## Ratings and driver standing

A student rates a driver **after a completed ride**, with an overall score and
optional breakdowns across `punctuality`, `behaviour`, `safety` and
`driving_quality`.

The request carries scores and a comment — it does **not** carry who is being
rated. `rated_user` is resolved server-side from `ride.driver.user`, so a client
cannot aim a rating at a driver who did not drive them, and a database
constraint makes self-rating impossible rather than merely forbidden.

Every figure on a driver's profile is **recomputed from every rating**, never
incremented: an incremental counter drifts the first time a transaction rolls
back, and a recomputation cannot disagree with the rows it summarises.
`performance_points` (0–100) derives from the *stored, quantised* average, so
the number the system acts on is the number it shows — a driver displaying 4.63
always scores 93.

A rating never moves a ride.

In the app, a student opens a **completed ride** from their history (or sees
the card on the ride screen as it finishes) and rates the driver: a required
overall score, four optional aspects that stay *unrated* when skipped, and an
optional comment. A rated ride shows the rating and offers no second one; a
double tap sends once. The driver sees it on **My ratings**, without the
student's name. The history marks each completed ride **Rate** or with the
score given, from a `my_rating_score` the list already carries (one query,
however long the history).

Rating goes both ways. When a driver finishes a trip, the screen offers
**Rate your passenger**: an overall score, optional *on time* and *behaviour*,
and a comment (`POST /driver/rides/<id>/rating/`). A driver who skips it rates
later from **Trip history** (`GET /driver/rides/history/`, the last 100
finished trips with the driver's own score, in one query). The student never
reads it; each `GET` returns only the caller's own rating. The admin **Students** page
shows how drivers rate each student, as an average with its count.

## The student portal

The same web app carries a student-facing portal alongside the admin screens,
with its own role-gated shell:

| Screen | Shows |
|---|---|
| Dashboard | the student's own commute and fee summary |
| My commute | their pickup group, driver, cab plate and stop number on the run |
| Monthly fees | every statement, each with the rules that fired and why, and a **Pay** button on an unpaid one |
| Profile | their own record |

Every student and driver commute endpoint is a view of **the caller**. None
carries an identifier and none reads a query parameter, which is what makes
another student's commute or fee statement *unreachable* rather than merely
forbidden. A student sees `8 / 8 seats taken` as a number — who the other seven
are is their business, and there is no field on the endpoint that could name
them.

### Paying a monthly fee

```
Pay ──► POST /student/fees/<id>/pay/ ──► order (amount from the statement)
          │
          ├─ sandbox:  "Test payment, no money moves" ──► demo-complete ──► verify
          └─ Razorpay: Razorpay's checkout window ──► /fee-payments/<id>/verify/
                                                          │
                                       signature checked server-side ──► PAID
```

The request carries **no amount**: the statement decides it. Paying twice
resumes the open order instead of opening another, and a paid statement refuses
a new one. PAID needs a signature the server verifies; a forged one is recorded
as FAILED. These paths do take an id, but each is resolved inside the caller's
own statements, so another student's id is a 404 like one that does not exist.

The portal records a failure **only** when the student closed the checkout or
the gateway declined. If the gateway said yes but the verification call got no
answer, it says the payment may have gone through, shows the reference, and
offers no second payment. Admins see every attempt in **Payments → Monthly
fees**, read-only.

### The driver's commute, in the app

A driver's home screen opens **My commute** and **My ratings**, built on the
four read-only driver endpoints:

| Screen | Shows | From |
|---|---|---|
| My commute | cab, vehicle, pickup area, seats filled; the morning run in pickup order, each stop with its student, university id and distance from the last | `/driver/dashboard/`, `/driver/route/`, `/driver/roster/` |
| My ratings | average, points, each aspect (null stays *Not rated yet*), the spread of scores, anonymous comments | `/driver/performance/` |

A driver with no cab yet gets a 200 and an explanation, not an error. The
roster carries no student phone number and no coordinates, so neither screen
can show one.

## The demo dataset

`make demo-reset` rebuilds the full demonstration dataset from scratch. It is
**deterministic** — every coordinate, name, identifier, score and date offset is
a literal or a pure function of one, so two runs produce the same clustering
fingerprint and the same fee amounts, and a test asserts exactly that.

| | |
|---|---|
| Students | 46 |
| Drivers | 9 (6 of them cab drivers) |
| Cabs | 6, seating 6 / 7 / 7 / 8 / 10 / 12 |
| Seated | 44 across 6 pickup groups |
| Unassigned | 2, each with a stated reason |
| Also seeded | rides across every state, commute assignments, fee statements with breakdowns, ratings, payments, SOS alerts and complaints |

The seeder writes **no** roster or statement row directly. It places students
and cabs, then asks the real pipeline — the same functions the management
commands call — what the answer is, and runs `assignment.verify()` afterwards,
so a fixture that would break the 6 km rule or overfill a cab fails the seed
loudly instead of shipping a wrong demo.

Two students are deliberately left unseated, one for each reason the pipeline
can give: a resident 25 km from anyone else whose group of one finds every cab
already busy, and a student whose address was never geocoded.

The live database is **not** in this repository — only the code that rebuilds
it:

```bash
make demo-reset                                  # the full dataset
cd backend/api && ./.venv/bin/python manage.py seed_demo --reset --accounts-only
```

## Testing and verification

```bash
make test-all    # backend (pytest), admin (vitest), mobile (flutter test)
make lint        # ruff, oxlint, tsc, flutter analyze
make gen-check   # fail if the generated domain constants are stale
```

| Suite | Command | Tests |
|---|---|---|
| Backend | `make test-backend` | 1437 |
| Admin + student portal | `make test-admin` | 161 |
| Mobile widget tests | `make test-mobile` | 274 |

The backend suite needs a reachable PostgreSQL; the other two do not.

The end-to-end acceptance scripts in [`scripts/`](scripts) drive a **running**
backend over HTTP rather than mocking it. `make verify-all` runs all four, each
against the seed state it expects, and leaves the demo dataset clean:

```bash
make backend     # in one terminal
make verify-all  # in another
```

## Development notes

- **The shared contract is generated, not copied.** Never hand-edit
  `apps/admin/src/domain/generated.ts` or the Dart mirror — change
  `packages/shared/domain.json` and run `make gen`. `make gen-check` fails a
  stale checkout.
- **The ride state machine has six states and no `ARRIVED`.** Marking arrival
  stamps `arrived_at` and leaves the ride in `DRIVER_ARRIVING`.
- **One geodesic implementation.** All distance maths goes through
  [`core/geo.py`](backend/api/core/geo.py) so the panel, the apps and the
  clustering engine cannot disagree about how far apart two points are.
- **No request in this API accepts an amount.** Fares and fees are computed
  server-side; a payment reaches `PAID` only against a signature the server
  verifies.
- **The Makefile assumes Homebrew PostgreSQL 18 on Apple Silicon.** On another
  layout, override it per invocation:
  `make PG_BIN=/usr/local/opt/postgresql@18/bin backend`.
- **`seed_demo` refuses to run unless `STCL_DEMO_MODE=True`**, and the backend
  refuses to start with a live Razorpay key. The demo accounts are development
  credentials and are not valid anywhere else.

## Documentation

- [`docs/SETUP.md`](docs/SETUP.md) — development setup, per-app commands
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — layers, request flow, decisions
- [`docs/DOMAIN_MODEL.md`](docs/DOMAIN_MODEL.md) — the 12 core entities and how they relate
- [`docs/API.md`](docs/API.md) — endpoints, payloads, authorization rules
- [`docs/DEMO.md`](docs/DEMO.md) — prerequisites, startup, accounts, reset, limitations
- [`docs/MENTOR_DEMO.md`](docs/MENTOR_DEMO.md) — the 8-minute presentation script
- [`docs/SRS_IMPLEMENTATION_MATRIX.md`](docs/SRS_IMPLEMENTATION_MATRIX.md) — every SRS requirement, mapped and status-marked
- [`docs/PHASE-0.md`](docs/PHASE-0.md) — foundation phase
- [`docs/PHASE-1.md`](docs/PHASE-1.md) — booking flow phase
- [`docs/PHASE-2.md`](docs/PHASE-2.md) — lifecycle and tracking phase
- [`docs/PHASE-3.md`](docs/PHASE-3.md) — guardian, SOS and notifications phase
- [`docs/PHASE-4.md`](docs/PHASE-4.md) — payments, maps and visual tracking phase
- [`docs/PHASE-5.md`](docs/PHASE-5.md) — admin panel, admin auth and driver verification
- [`docs/PHASE-6.md`](docs/PHASE-6.md) — final demo readiness, browser verification
