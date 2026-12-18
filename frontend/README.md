# Breakpoint frontend

Next.js 16 (App Router) + React 19 + TypeScript + OpenUI (`@openuidev/lang-core`, `@openuidev/react-lang`).

The main product is the homepage `/` (`src/app/Investigation.tsx`): an evidence-first investigation page where OpenUI composes zero-prop instruments (`src/app/investigation-spec.ts`) and sliders recompute deterministically in the browser. The earlier dark analysis lab remains at `/lab` (`src/app/lab/page.tsx`, `src/components/`).

See the repository root for the full story:

- `../README.md` — product overview, evidence rules, architecture, tests, run instructions.
- `../FRONTEND_DESIGN.md` — frontend flow, state, OpenUI validation, instruments and math.
- `../SUBMISSION.md` — judge-facing pitch, demo script and checklist.

## Run locally

From the repository root, `./start-breakpoint.sh` provisions and starts both apps. To run only this frontend, the FastAPI backend must already be listening (default `http://127.0.0.1:8000`):

```bash
npm ci
npm run dev -- --hostname 127.0.0.1   # http://127.0.0.1:3000
```

Environment (`frontend/.env`, ignored by git; see `.env.example`):

| Variable | Side | Purpose |
| --- | --- | --- |
| `THESYS_API_KEY` | server only | OpenUI gateway key read by `src/app/api/investigation/route.ts`. Optional: without it the app shows its validated local OpenUI layout. |
| `OPENUI_MODEL`, `OPENUI_BASE_URL` | server only | Optional gateway model / base URL overrides. |
| `BACKEND_URL` | server only | Target for the `/api/backend/:path*` rewrite in `next.config.ts` (default `http://127.0.0.1:8000`). |

The frontend never reads or needs `MONID_API_KEY`; live evidence routes are proxied to the backend.

## Key files

| Path | Responsibility |
| --- | --- |
| `src/app/Investigation.tsx` | Homepage state, presets, evidence routing, review UI, provenance, OpenUI library/renderer, fallback logic. |
| `src/app/FootballInstruments.tsx`, `football-math.ts` | Football instruments, grid lookup, blend/tie math, formatting, intent detection. |
| `src/app/PlanInstruments.tsx`, `plan-math.ts` | Subscription instruments and integer-cent dynamic program. |
| `src/app/investigation-spec.ts` | Instrument descriptions, spec library, fallback programs, per-kind report validation. |
| `src/app/source-discovery.ts` | Query cleanup, source ranking, candidate inspection/dedupe, unmatched-table preview. |
| `src/app/api/investigation/route.ts` | Server-only OpenUI gateway streaming layout programs. |
| `src/app/investigation.module.css` | Homepage styles (light theme, responsive, reduced motion). |
| `src/app/sample.json` | Saved baseball evidence and receipts. |

## Checks

```bash
npx tsc --noEmit
npx eslint src/app/Investigation.tsx src/app/FootballInstruments.tsx \
  src/app/investigation-spec.ts src/app/football-math.ts src/app/source-discovery.ts \
  src/app/api/investigation/route.ts src/app/layout.tsx src/app/page.tsx
for t in scripts/test-football-math.mjs scripts/test-investigation.mjs \
         scripts/test-source-discovery.mjs scripts/test-plan-math.mjs \
         scripts/test-compose.mjs scripts/test-sim.mjs; do node "$t" || exit 1; done
npm run build   # production build (stop the dev server first if sharing .next)
```
