# STCL Admin Panel

React + TypeScript + Vite web panel for STCL administrators.

## Screens

| Screen | Does |
|---|---|
| **Dashboard** | live counts of users, rides, revenue, open alerts and complaints |
| **Driver Verification** | the review queue: licence, government ID, vehicle RC → approve or reject |
| **Students** | the student register, searchable |
| **Drivers** | every driver, at every verification state |
| **Rides** | requested · active · completed · cancelled, plus a ride detail with map, ETA and both parties |
| **SOS** | the emergency queue — acknowledge and resolve |
| **Complaints** | Open · In review · Resolved, with an admin response |
| **Payments** | a read-only ledger. There is no write path to a payment. |

Sign in with an **ADMIN** account (`+919000000303` after `seed_demo`). The backend
refuses a non-admin at `/admin/login/` before issuing a token, so a student's
credentials produce no session at all.

## Running it

See the repository root [`README.md`](../../README.md) and
[`docs/SETUP.md`](../../docs/SETUP.md). Quick reference:

```bash
npm install
cp .env.example .env.local
npm run dev        # http://localhost:5175
```

The backend must be running (`make backend`) and must allow this origin —
`DJANGO_CORS_ALLOWED_ORIGINS` in `backend/api/.env` already lists 5175.
The dev port is pinned in `vite.config.ts` (`port: 5175`, `strictPort: true`)
so the panel never drifts onto a port another local project is using.

| Command | Does |
|---|---|
| `npm run dev` | dev server with HMR |
| `npm run build` | typecheck + production build |
| `npm run typecheck` | `tsc` only |
| `npm test` | Vitest |
| `npm run lint` | oxlint |

## How it is put together

Zero runtime dependencies beyond React.

```
src/
  api/        client.ts    fetch wrapper, stored session, refresh-on-401
              admin.ts     one function per admin endpoint
              sos.ts       the Phase 3 emergency calls
  auth/       the signed-in session (provider + context)
  ui/         four primitives, one fetch/poll hook, the map, formatting
  screens/    one file per screen
  router.ts   a forty-line hash router
  App.tsx     the shell: nav, top bar, backend-status footer
```

- **Routing** is `#/rides/<id>`-style hashes, so the built panel serves from any
  static path without server rewrites.
- **`useEndpoint`** owns fetching, polling and the loading/ready/error triple, so
  no screen writes its own. A poll tick never blanks the table being read.
- **No authorisation logic lives here.** A screen's buttons come from what the
  backend allows; hiding one is a courtesy, not a control.
- **Maps** render the backend's own geometry. With a Google key the panel shows a
  Static Maps image; without one it draws an SVG badged **"Preview map"** and
  never uses Google's name.

`src/domain/generated.ts` is generated from `packages/shared/domain.json` — edit
the JSON and run `python3 scripts/gen_shared.py` from the repo root, never the
generated file.
