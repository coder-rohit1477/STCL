# Phase 6 — Final Demo Readiness

No new features. The goal was to make the prototype actually demonstrable, and
to be able to say honestly which parts have been *seen* working.

The headline: **the admin panel has now been verified in a real browser** — the
one thing every earlier phase had to disclaim.

## Verified — in a real browser

Playwright driving headless Chromium against `make backend` + `make admin`.
**157/157 checks**, and the screenshots were reviewed by eye.

```
1  login screen           renders, titled, no admin nav before sign-in
2  rejected sign-in       a student's credentials -> "That account is not an
                          administrator", no session, no exception
3  admin sign-in          sidebar appears, top bar names Asha Menon, 8 sections
4  Dashboard              904 chars, 18 stat tiles, live figures, sandbox note
5  Driver Verification    2687 chars, 3 documents per driver, approve/reject
6  Students               771 chars, register with university IDs
7  Drivers                1947 chars, all three verification states
8  Rides                  425 chars, five state tabs
9  SOS                    548 chars, the open alert
10 Complaints             571 chars, Open/In review/Resolved
11 Payments               3070 chars, read-only ledger
12 Ride detail            Ride #D29AA628, all six blocks, map drawn 640x321,
                          "PREVIEW MAP" badge, back link returns
13 Deep link + history    #/complaints direct, session survives reload,
                          browser Back and Forward both work
14 Narrow (390px)         no sideways scroll, wide table scrolls in its own box
15 Dark mode              bg luminance 18, fg 234 — real contrast
16 API failure            unreachable -> message + retry; 500 -> reported;
                          retry recovers the screen
17 Failed poll tick       18 tiles survive, staleness disclosed  (regression)
18 Expired session        unrecoverable 401 -> back to sign-in, token cleared
19 Logout                 returns to sign-in, token cleared, survives reload
```

Every screen was additionally checked for: rendered text length (a blank screen
has almost none), horizontal page overflow, unclipped element overflow, console
errors, uncaught page exceptions, and failed API requests. **All zero.**

## The bug the browser found

A failed **background poll tick** replaced the whole screen with an error panel.

```
before:  18 stat tiles  ->  one failed 15s poll  ->  0 tiles, error panel
after:   18 stat tiles  ->  one failed 15s poll  ->  18 tiles + a banner
```

Mid-demo, a single network blip would have wiped the dashboard, the rides
register or the SOS queue. The fix is one pure function:

```ts
export function reduceFailure<T>(previous: Load<T>, message: string) {
  // Data already being read is not thrown away because a later read failed.
  if (previous.status === "ready") return { load: previous, staleError: message };
  return { load: { status: "error", message }, staleError: null };
}
```

`useEndpoint` now keeps one atomic state object (`load`, `lastRead`,
`staleError`) so the two can never disagree, and the four polling screens show a
`StaleBanner` — *"Showing the last successful read. Could not reach the
backend."* — with a **Retry now** button. A successful re-read clears it.

Split out as a pure function on purpose: it encodes a judgement, and it is
testable without adding a React testing dependency. Ten tests cover it.

## Two visual issues, found by looking at the screenshots

| Observed | Fix |
|---|---|
| In the ride detail's four-column grid, a 9rem label left ~110px for the value, so `MUJ2427010101` rendered as `MUJ242701 0101` and `RJ14-CZ-9d54` split across lines | `.detail-grid .fact` stacks the label above the value, giving it the panel's full width. Verified: zero single-token values on more than one line. |
| At 390px the nav scrolled horizontally, hiding **Rides, SOS and Complaints** with nothing on screen to suggest they existed | `flex-wrap: wrap` instead of `overflow-x: auto`. Verified: 8 of 8 nav items in view, no hidden scroll. |

Both are CSS-only, four lines each, and were re-verified in the browser.

## A third fix: the port clash

Another project on this machine took port 5173 mid-session. Vite fell back — but
the backend's CORS list only allowed 5173, so the panel showed "cannot reach the
backend" with no explanation. That is exactly the failure that ruins a live demo.

`DJANGO_CORS_ALLOWED_ORIGINS` now defaults to 5173, 5174 **and** 5175, on both
`localhost` and `127.0.0.1` — the ports Vite actually falls back through.

## The environment problem this phase started with

A Django server from a previous session was still holding port 8000, serving
**contract 0.1.0** — every Phase 5 route returned 404:

```
POST /api/v1/admin/login/      -> 404
POST /api/v1/admin/dashboard/  -> 404
POST /api/v1/driver/profile/   -> 404
```

It was an orphan (PPID 1). Stopped, and the current build started on the
configured port. `DEMO.md` §5 and §13 now tell you how to spot and fix this,
because it will happen again.

## Demo data — no screen is empty

`seed_demo` was extended from "accounts" to a full demonstration dataset, and
gained `--reset`, `--accounts-only` and a cleaner report.

```
Rides:         3 COMPLETED, 1 IN_PROGRESS (4 pings), 1 REQUESTED, 1 CANCELLED
Payments:      3 PAID (INR 8290.56), 1 PENDING
Monthly plans: 1 ACTIVE
Open SOS:      1
Complaints:    1 OPEN, 1 IN_REVIEW, 1 RESOLVED
Notifications: 52   (0 pushed)
Drivers:       1 VERIFIED+ONLINE, 1 PENDING awaiting review, 1 REJECTED
Students:      3, one with a guardian and an emergency contact
```

Two decisions worth defending:

**Every row goes through the real service functions.** `_rides` calls
`services.accept_ride`, `mark_arriving`, `mark_arrived`, `start_trip`,
`complete_trip` in order; `_payments` settles through `verify_payment` with a
sandbox signature; `_subscription` lets `verify_payment` activate the plan. No
state is written directly. A seeded ride has therefore passed the same state
machine a real one does, and **the dataset cannot contain a state the API would
refuse to produce**. Writing `state="COMPLETED"` directly would have been three
lines and would have made the seed a fiction.

**`--reset` prunes non-demo accounts.** The verification scripts register
throwaway drivers on every run; after a few runs the review queue held six
mystery names and the dashboard read "13 drivers, 6 awaiting review". A demo
needs a legible clean state, so `--reset` removes any account outside the
documented set. It is unreachable outside `STCL_DEMO_MODE`.

One self-inflicted bug, caught immediately: resolving "the first OPEN complaint"
emptied the *Open* tab the Complaints screen opens on. The seeder now names the
complaint it resolves and seeds a third one.

## `verify_phase6.py` — 145 checks

The earlier scripts each prove one phase's feature. This one proves the
**demonstration** works: that a freshly seeded database can be walked through the
`MENTOR_DEMO.md` sequence with nothing created by hand.

```
 1 Environment      health, all six state machines present, contract >= 0.2.0
 2 Seed data        16 readiness assertions + 8 "this screen has rows" checks
 3 Student          login, dashboard, fare quote, book, REQUESTED, stored fare
 4 Driver           verified vs pending, availability, queue, accept, double-accept
 5 Student again    driver revealed, fresh session re-reads the DB, tracking live
 6 Guardian         student, ride, driver, vehicle, state, map; 4 refusals;
                    revoke -> 403 -> re-grant -> 200
 7 SOS              raise, 3 recipients, every row undelivered with a reason,
                    guardian record, admin queue, ride untouched
 8 Lifecycle        start, cancel refused, complete; plan-covered ride refuses a
                    gateway order and settles by plan instead
8b Gateway path     a ride outside the plan: forged signature -> FAILED (and the
                    row survives), sandbox completion -> PAID, amount == fare
 9 Plan             seeded plan, quote, create PENDING, settle, server activates
10 Honesty          sandbox, nothing pushed, no Google URL without a key,
                    rideTransitions byte-for-byte as Phase 0 locked
```

It is a hard gate: if the seed is incomplete it exits with the reseed command
rather than producing confusing failures.

## A documentation error this phase corrected

`docs/API.md` claimed a plan-settled payment is written with **amount `0.00`**.
It is not, and it cannot be: `settle_ride_with_subscription` records
`amount=fare_for(ride)`, and the `payment_amount_positive` check constraint makes
a zero-amount payment **impossible** at the database level.

Found by writing the assertion from the documentation and watching it fail. The
doc was wrong; the code was right. Corrected in `API.md` with the reason —
recording the absorbed fare is what lets reporting show what a plan is worth.

No Phase 4 code was touched.

## Read back out of PostgreSQL

```
payments_payment
  e6e0b044 | INR   259.08 | PAID    | UPI          | SANDBOX      | ride COMPLETED
  a7cf102b | INR   259.08 | PENDING | UPI          | SANDBOX      | ride COMPLETED
  63fe94c9 | INR  7772.40 | PAID    | UPI          | SANDBOX      | subscription
  5a1447dc | INR   259.08 | PAID    | SUBSCRIPTION | SUBSCRIPTION | ride COMPLETED
  028f1967 | INR   315.00 | FAILED  | UPI          | SANDBOX      | ride COMPLETED
                                      ^ the forged attempt survived its own 400

payments_subscription
  3c99eae8 | ACTIVE | 7772.40 | 1/40 used | 2026-08-27..2026-09-26 | activated=True
           MUJ - Main Gate -> Vaishali Nagar   MON, TUE, WED, THU, FRI at 08:30

safety_sos_event    2 events, 3 alert rows each, 0 delivered
notifications       82 rows, 0 pushed
schema              0 columns matching %card% / %cvv% / %pan% / %secret%
```

## APK — not built, and why

**No APK exists.** Two independent blockers on this machine:

```
$ flutter build apk --debug
[!] No Android SDK found. Try setting the ANDROID_HOME environment variable.

$ java -version
The operation couldn't be completed. Unable to locate a Java Runtime.
```

`flutter doctor` also reports Xcode incomplete and no CocoaPods, and Chrome is
absent — so `flutter devices` offers only `macOS (desktop)`, which itself needs a
complete Xcode. **The Flutter app has not been launched on any target.**

Checked and absent: `~/Library/Android/sdk`, `$ANDROID_HOME`,
`$ANDROID_SDK_ROOT`, `/usr/local/share/android-sdk`,
`/opt/homebrew/share/android-commandlinetools`.

To build one once the tooling exists:

```bash
# 1. a JDK (Android's Gradle needs 17+)
brew install --cask temurin@17

# 2. the Android SDK — either Android Studio, or command-line only:
brew install --cask android-commandlinetools
export ANDROID_HOME="/opt/homebrew/share/android-commandlinetools"
sdkmanager --install "platform-tools" "platforms;android-35" "build-tools;35.0.0"
sdkmanager --licenses          # must be accepted

# 3. point Flutter at it and confirm
flutter config --android-sdk "$ANDROID_HOME"
flutter doctor -v              # expect [✓] Android toolchain

# 4. build
cd apps/mobile
flutter build apk --debug      # build/app/outputs/flutter-apk/app-debug.apk
flutter build apk --release    # needs a signing config for distribution
```

Roughly 5–6 GB of tooling, which is why it was not installed automatically.

**A browser alternative was considered and not taken.** `flutter create
--platforms=web .` would make the student and driver UIs runnable in a browser
with no Android SDK. It was rejected for this phase: it adds a platform target
(new surface, not demo preparation), and shipping a web build without verifying
`shared_preferences`, layout and the map on that target would be worse than
documenting the gap honestly.

## Verification

| Check | Result |
|---|---|
| `make test-all` | **exit 0** — backend **554**, admin **80**, mobile **178** = **812** |
| `make lint` | **exit 0** — ruff, ruff-format, oxlint, `tsc --noEmit`, `flutter analyze` |
| `manage.py check` · migration drift | clean · **no drift** |
| `gen_shared.py --check` | up to date |
| Browser (Playwright + Chromium) | **157/157** across 8 screens, 2 themes, 2 viewports |
| `make verify-phase3` | **28/28** |
| `make verify-phase4` | **78/78** |
| `make verify-phase5` | **107/107** |
| `make verify-phase6` | **145/145** |
| Direct PostgreSQL read | payments, plans, alerts, notifications, schema confirmed |

**812 automated tests** (up from 802) plus **358 end-to-end HTTP checks** and
**157 browser checks**.

No existing test was weakened. The 554 backend and 178 Flutter tests are the same
suites Phase 5 shipped; the 10 new tests are all additions.

## Honest status after Phase 6

| | |
|---|---|
| Admin panel rendered and driven in a real browser | **YES** — 157 checks, screenshots reviewed |
| Backend flows verified over real HTTP | **YES** — 358 checks across four scripts |
| Flutter app launched on a device or emulator | **NO** — no Android SDK, no JDK, incomplete Xcode |
| APK built | **NO** — see above |
| Google Maps rendered | **NO** — no API key; only the labelled "Preview map" fallback |
| Razorpay contacted | **NO** — sandbox provider only; the HMAC check is real |
| Push / SMS / calls delivered | **NO** — records written, every one marked undelivered |
| Real device GPS | **NO** — server-side deterministic simulation, labelled |
| Deployed anywhere | **NO** — local only |

## Known limitations added or confirmed this phase

- **The mobile app is unproven at runtime.** 178 widget tests render the real
  screens and assert on them, and every flow they perform was exercised over
  HTTP — but nobody has seen the app running.
- **No pagination.** Every admin register caps at 200 rows and a truncated list
  does not say it was truncated.
- **The panel polls** (10–20 s). Two admins on one queue can each see a stale row
  for up to one interval; the backend refuses the second action, so the outcome
  is a clear error rather than a double-approve.
- **`verify_phase6.py` mutates the database** — it books rides and raises an
  alert. Always `make demo-reset` before presenting. The script says so on exit.
- Playwright's Chromium (~196 MB headless shell) was installed into the user's
  `~/Library/Caches/ms-playwright` to do the browser verification. It is not a
  project dependency, nothing in the repo references it, and it can be removed
  with `npx playwright uninstall --all`.

## Next

1. **A JDK and the Android SDK**, then an APK. Everything else is ready for it.
2. **OTP authentication** — the highest-value missing SRS requirement
   (`docs/SRS_IMPLEMENTATION_MATRIX.md` lists all five).
3. **FCM** — the token store, the notification rows and `pushed_at` have been
   waiting since Phase 3.
4. **Nearest-driver matching** — currently drivers pull from a shared queue with
   no proximity logic at all.
