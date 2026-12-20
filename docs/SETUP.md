# Development setup

## Prerequisites

| Tool | Version used | Notes |
|---|---|---|
| Python | 3.12+ (verified on 3.14.6) | backend |
| Node.js | 20+ (verified on 26.7.0) | admin panel |
| PostgreSQL | 18 (verified on 18.6) | database |
| Flutter SDK | 3.24+ | mobile app only |

## 1. Database

Either a local PostgreSQL install or Docker works.

### Option A — local PostgreSQL (macOS / Homebrew)

```bash
brew install postgresql@18
brew services start postgresql@18
export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"

psql -d postgres -c "CREATE ROLE stcl LOGIN PASSWORD 'stcl' CREATEDB;"
createdb -O stcl stcl_dev
```

### Option B — Docker

```bash
docker compose up -d db
```

Both produce the same database (`stcl_dev`, user `stcl`), so `backend/api/.env`
needs no changes either way. The Docker database uses trust auth and is bound to
`127.0.0.1` only, so the password in `.env` is accepted and ignored.

> If you used this compose file before December 2026, its volume was mounted at
> a path Postgres 18 refuses. Run `docker compose down -v` once; the demo data
> comes back with `make demo-reset`.

### Option C — the whole stack in Docker

```bash
make docker-up      # db + backend + web panel, production images
make docker-seed    # the demonstration dataset
```

Panel on <http://localhost:5175>, API on <http://localhost:8000/api/v1/>.
Nothing else needs installing. `make docker-down` stops it.

## 2. Backend

```bash
cd backend/api
cp .env.example .env

python3 -m venv .venv
./.venv/bin/pip install -r requirements-dev.txt   # runtime + pinned dev tools

./.venv/bin/python manage.py migrate
./.venv/bin/python manage.py createsuperuser        # phone + full name + password
./.venv/bin/python manage.py runserver
```

Then check:

| URL | What it is |
|---|---|
| http://127.0.0.1:8000/api/v1/health/ | health + which integrations are live |
| http://127.0.0.1:8000/api/v1/domain/ | the shared enum contract |
| http://127.0.0.1:8000/api/docs/ | Swagger UI |
| http://127.0.0.1:8000/django-admin/ | Django admin (all 12 entities registered) |

### Backend commands

```bash
./.venv/bin/python -m pytest        # tests
./.venv/bin/ruff check .            # lint
./.venv/bin/ruff format .           # format
./.venv/bin/python manage.py check  # Django system checks
```

## 3. Admin panel

```bash
cd apps/admin
cp .env.example .env.local
npm install
npm run dev          # http://localhost:5175
```

> Vite binds to `localhost`. On some systems `127.0.0.1` will not resolve —
> use `http://localhost:5175`, or `npm run dev -- --host` to bind all interfaces.

Sign in with an **ADMIN** account. After `manage.py seed_demo` that is
`+919000000303` / `demo-pass-1234`. A student's or driver's credentials are
refused by the backend before a token is issued, so they cannot open the panel.

The panel is pinned to 5175 (`server.port` in `apps/admin/vite.config.ts`).
If you move it to another port, add that origin to
`DJANGO_CORS_ALLOWED_ORIGINS` in `backend/api/.env` — otherwise every call fails
CORS and the panel reports it cannot reach the backend.

### Admin commands

```bash
npm run dev          # dev server with HMR
npm run build        # typecheck + production build
npm run typecheck    # tsc only
npm test             # Vitest
npm run lint         # oxlint
```

## 4. Mobile app

The Flutter SDK is required. Install it from
https://docs.flutter.dev/get-started/install, then:

```bash
cd apps/mobile

# One-time: generate the android/ and ios/ platform folders.
# This does NOT overwrite lib/, test/, or pubspec.yaml.
flutter create --platforms=android,ios --org dev.stcl .

flutter pub get
flutter analyze
flutter test
```

Run it against the backend, choosing the host address for your target:

```bash
# Android emulator
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1

# iOS simulator
flutter run --dart-define=API_BASE_URL=http://127.0.0.1:8000/api/v1

# Physical device on the same network
flutter run --dart-define=API_BASE_URL=http://<your-LAN-ip>:8000/api/v1
```

See `apps/mobile/.env.example` for every supported define.

### In a browser, with no Android or iOS toolchain

```bash
make backend        # in one terminal
make mobile-web     # in another: builds the app and serves it on :5180
```

Open <http://localhost:5180>. Any demo account signs in, and each role gets its
own app, exactly as on a phone. Point it at another backend with
`API_BASE_URL=http://127.0.0.1:8001/api/v1 make mobile-web`. The backend allows
`:5180` by default (`DJANGO_CORS_ALLOWED_ORIGINS`).

The build serves Flutter's engine from this machine, not a CDN, so it works
offline. A sign-in is remembered across reloads and lasts a day (see the
README's "Staying signed in").

## 5. Regenerating the shared contract

After editing `packages/shared/domain.json`:

```bash
python3 scripts/gen_shared.py
```

The backend reads `domain.json` at runtime, so only the TypeScript and Dart
mirrors need regenerating. `--check` exits non-zero when they are stale.

## Environment variables

Nothing secret is committed. Each app ships a `.env.example`:

| File | Consumed by |
|---|---|
| `backend/api/.env.example` | Django (via `python-dotenv`) |
| `apps/admin/.env.example` | Vite (`VITE_`-prefixed only) |
| `apps/mobile/.env.example` | Flutter (`--dart-define`) |

All third-party keys (`GOOGLE_MAPS_API_KEY`, `RAZORPAY_KEY_ID`,
`RAZORPAY_KEY_SECRET`, `FCM_SERVER_KEY`) may be left blank. The backend then runs
in demo mode and reports `"demo"` for that integration at `/api/v1/health/`.

## Troubleshooting

**`psql: command not found`** — add Postgres to `PATH`:
`export PATH="/opt/homebrew/opt/postgresql@18/bin:$PATH"`

**Backend cannot connect to the database** — confirm the server is up with
`pg_isready`, and that `POSTGRES_*` in `backend/api/.env` matches your setup.

**Admin panel shows "Could not reach the backend"** — start Django, and check
`VITE_API_BASE_URL` in `apps/admin/.env.local`. CORS origins are set by
`DJANGO_CORS_ALLOWED_ORIGINS` in the backend `.env`.

**Admin panel returns 404 on `/admin/…`** — a Django server started before these
routes existed is still running. Restart `make backend`; the contract version at
`/api/v1/health/` should read `0.2.0`.

**"That account is not an administrator"** — you signed in with a student or
driver phone number. Use an ADMIN account; `manage.py createsuperuser` makes one.

**Mobile app cannot reach the backend** — `localhost` on an emulator is the
emulator, not your machine. Use `10.0.2.2` on Android, or your LAN IP on a real
device.
