# STCL Admin Panel

React + TypeScript + Vite web panel for STCL administrators.

See the repository root [`README.md`](../../README.md) and
[`docs/SETUP.md`](../../docs/SETUP.md) for setup. Quick reference:

```bash
npm install
cp .env.example .env.local
npm run dev        # http://localhost:5173
```

| Command | Does |
|---|---|
| `npm run dev` | dev server with HMR |
| `npm run build` | typecheck + production build |
| `npm run typecheck` | `tsc` only |
| `npm test` | Vitest |
| `npm run lint` | oxlint |

`src/domain/generated.ts` is generated from `packages/shared/domain.json` — edit
the JSON and run `python3 scripts/gen_shared.py` from the repo root, never the
generated file.
