# Phase 0 — foundation and architecture

## Delivered

### Repository
- Monorepo: `apps/mobile`, `apps/admin`, `backend/api`, `packages/shared`, `docs`, `scripts`
- Git initialised on `main`, `.gitignore` covering Python, Node, Flutter and secrets
- `Makefile` for one-command setup and per-app tasks

### Shared contract
- `packages/shared/domain.json` — canonical roles, ride states, transitions and
  eight further enum groups
- `scripts/gen_shared.py` generates the TypeScript and Dart mirrors; `--check`
  fails when they are stale
- Contract tests in all three codebases

### Backend (Django 6.1 + DRF 3.18, PostgreSQL 18)
- Seven domain apps: `core`, `accounts`, `fleet`, `rides`, `payments`, `safety`, `engagement`
- All 12 required entities plus `RideLocationPing`, `Geofence`, `SOSAlert`,
  `EmergencyContact`, `DeviceToken` — migrated into PostgreSQL
- Custom phone-based `User` with the four roles
- JWT auth: `POST /auth/token/`, `/auth/token/refresh/`, `/auth/register/`, `GET /auth/me/`
- Six role permission classes, including `IsVerifiedDriver`
- Ride state machine with transition guard returning HTTP 409
- `GET /health/` (DB + integration status) and `GET /domain/` (shared contract)
- OpenAPI schema and Swagger UI
- All 17 models registered in Django admin
- Environment handling via `python-dotenv` + `.env.example`
- Ruff lint + format, pytest suite

### Admin panel (React 19 + TypeScript 6 + Vite 8)
- Typed API client with JWT injection and storage-failure tolerance
- App shell showing live backend health, roles and the ride state machine
- Light/dark theming
- Vitest contract tests, oxlint, `tsc` typecheck

### Mobile app (Flutter 3.47.1 / Dart 3.13.1)
- Single codebase with role-selected shells: Student, Driver, Guardian
- Sign-in against the backend, `Session` state, typed API client
- Generated Dart domain contract with tests
- Strict analysis options, `--dart-define` config
- `android/` and `ios/` platform folders generated (org `dev.stcl`)

## Not built (later phases, by design)

- Booking logic — request, match, dispatch, cancel
- Payment gateway — Razorpay order creation, webhooks, subscription billing
- Maps — Google Maps rendering, routing, ETA, geofence enforcement
- Push — FCM delivery
- Live tracking — the polling/streaming loop over `RideLocationPing`
- SOS workflow — trigger, fan-out, acknowledgement
- Admin feature screens — verification queue, ride monitoring, complaint handling
- OTP verification flow

The **models and permissions** for these exist; the **behaviour** does not.

## Verification performed

| Check | Command | Result |
|---|---|---|
| Django system checks | `manage.py check` | no issues |
| Migrations | `manage.py migrate` | 19 tables created in PostgreSQL |
| Backend tests | `pytest` | 34 passed |
| Backend lint | `ruff check .` | passed |
| Backend server | `runserver` + curl | `/health/` 200, `/auth/me/` 401, `/api/schema/` 200, `/django-admin/` 200 |
| Admin typecheck | `npm run typecheck` | passed |
| Admin tests | `npm test` | 6 passed |
| Admin lint | `npm run lint` | passed |
| Admin build | `npm run build` | built, 193 kB JS |
| Admin dev server | `npm run dev` + curl | 200 on `localhost:5173` [^port] |
| Mobile analyze | `flutter analyze` | **no issues found** |
| Mobile tests | `flutter test` | **10 passed** |

[^port]: Vite's default at the time. The panel was later **pinned to 5175**
    (`strictPort`) after a port clash — see [PHASE-6](PHASE-6.md#a-third-fix-the-port-clash).
    **5175 is the STCL frontend port**; 5173 appears here only as a record of
    what Phase 0 actually observed.

The mobile widget tests build the real widget tree: `StclApp` renders, the role
gate falls through to `SignInScreen` when signed out, and submitting an empty
form produces validation errors without routing to a role shell.

## Known limitation

**No mobile binary has been built.** `flutter analyze` and `flutter test` pass,
but this machine has no toolchain capable of producing an installable app:

| Toolchain | State |
|---|---|
| Android SDK | not installed |
| Xcode | incomplete (and CocoaPods absent) |
| Chrome | not found |
| Connected devices | macOS desktop only — needs full Xcode to build |

So the Dart code is analysed and tested, and the widget tree is exercised in the
test harness, but nothing has been compiled to an APK or `.app`. To close that
gap, install Android Studio and run:

```bash
cd apps/mobile
flutter build apk --debug
```

This is a toolchain gap on the machine, not a defect in the project.

## Next phase

Phase 1 should implement the booking flow end to end: student requests a ride →
driver receives and accepts it → ride advances through the state machine →
student sees the change. That exercises the state machine, role permissions and
all three clients without needing maps, payments or push.
