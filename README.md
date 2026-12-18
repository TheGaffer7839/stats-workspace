# Breakpoint

**Under what conditions does a claim stop being true?**

Breakpoint is an adversarial statistical workbench built for the OpenUI **Burn the Chat** hackathon (Application track). Ask a comparison question. Breakpoint retrieves real evidence, calculates every number deterministically, and uses OpenUI to compose an interactive workspace where the assumptions are sliders. Move a cutoff or a weighting and the answer updates in the browser — no chat, no LLM call, no model-written numbers.

## What is in the product

### 1. Football possession — flagship investigation

The default screen investigates: *“Does having more possession make a football team more likely to win?”*

- **Evidence.** A curated, versioned **StatsBomb Open Data** pack for the Premier League 2015/16: 380 matches, 760 team-match rows, built from a pinned `hudl/open-data` commit (`4b73468fc5b0f1950f9f66fada70ad3a4f9327cb`). The pack records SHA-256 digests of the matches file and all 380 event files. Data source: StatsBomb; the repository terms require attribution and a link to the [media pack](https://statsbomb.com/media-pack/), both shown in the report's *Dataset, method and limits* panel.
- **Metric.** **Completed-pass share**: a team's completed passes divided by both teams' completed passes in a match, expressed in percent and labelled as a **possession proxy**. A completed pass is a StatsBomb `Pass` event with no `pass.outcome` (282,379 of 368,619 pass events).
- **Outcome.** A win is `goals_for > goals_against`; draws are not wins.
- **Confounder.** Opponent strength is the opponent's final 2015/16 league-table tier: Top 6 (ranks 1–6), Middle 8 (7–14), Bottom 6 (15–20). The tier-adjusted rate weights each tier equally (the mean of the three tier win rates). The confounding is the point: the above-cutoff group plays weaker opponents more often.
- **What the default 50% cutoff shows.** Raw (“as played”): 37.2% win rate above the cutoff (142/382) vs 34.7% below (131/378), a +2.5 pp gap for more possession. Weight opponent tiers equally and it reverses: 33.3% vs 37.2%, −4.0 pp; the two settings tie at a 38.7% tier-adjustment weight. Mechanism: Bottom 6 opponents make up 39.5% of the above-cutoff group vs 20.4% of the below group.
- **Not everything breaks.** At a 60% cutoff, the raw comparison flips by itself (35.0% vs 36.2%, −1.2 pp) and both weightings agree. At 42.5%, more possession leads under both raw and equal-tier weighting (+4.0 pp and +0.1 pp). The product reports whichever of these is true at the current setting.
- **Interaction.** Cutoff slider from 40.0% to 64.0% in 0.5 pp steps (49 grid points, every opponent-tier cell non-empty), plus a 0–100% adjustment slider and tie/equal/as-played presets. The grid is computed server-side with exact fractions; the browser only looks up a cutoff and linearly blends the two endpoint rates. Sliders never call the LLM or the network.
- **OpenUI.** `FootballVerdict`, `AdjustmentControl`, `CutoffCurve`, `TierTable` and `OpponentMix` are composed by the gateway into one `Report`; the app validates the generated program and falls back to a local OpenUI layout if the gateway is unavailable.
- **Limits.** One season, descriptive not causal; completed-pass share is a proxy for possession, not time of possession; final-table tiers are a season-long summary that partly reflects these same matches; venue, red cards, game state and score effects are not adjusted; no confidence intervals are shown. These limits are repeated in the UI.

### 2. Live evidence investigations (Monid)

The same workspace handles two other families, with evidence fetched live through Monid's **free TinyFish endpoints**:

- **Subscription costs.** Reads an explicit USD membership-pricing table (for example the US Nintendo Switch Online page), confirms the free endpoint price before running, and returns a receipt. Client-side integer-cent dynamic programming finds the cheapest combination of terms for any 1–24 month horizon; OpenUI composes `PlanVerdict`, `Duration`, `CostCurve`, `Schedule` and `PlanPrices`. At 6 months the example is 2 × quarterly at $15.98; the first horizon where the annual plan wins is 8 months.
- **Simpson's-paradox rate comparisons.** Segment-level count tables (for example Derek Jeter vs David Justice batting averages 1995–1997) become a pooled → equal-weight slider. The saved example shows the lead flipping at 8.78% equal weighting. A live airline punctuality table (AA vs AW across cities) shows a flip at 26.55%.
- **Question routing.** A question about football possession opens the curated pack with its provenance. A source URL supplied through *Use a specific source* goes straight to inspection; a free-text question searches through Monid, ranks sources, fetches a batch, shows every compatible table for review (deduplicating identical comparisons), and only then composes a report `POST /api/investigation` with non-statistical metadata. An unrecognized table is never turned into numbers; the UI may show its first rows for inspection.

Monid credentials stay in the backend environment. The adapter only permits known free endpoints, re-checks price before running, rejects unexpected costs, and never falls back to a paid endpoint. The UI shows the display → inspect → run receipt chain.

### 3. Existing analysis lab

`/lab` retains the original Stats Workspace: CSV upload, registered statistical methods, planning, integrity corrections and exploratory sweeps (see `backend/README.md`). It shares the FastAPI backend and SQLite store with the evidence routes.

## Run it locally

Requirements: Python 3.11 with [uv](https://docs.astral.sh/uv/) and Node 20+.

```bash
./start-breakpoint.sh
```

The script installs locked dependencies when needed, starts FastAPI on `127.0.0.1:8000`, waits for `/docs`, and starts Next.js on `127.0.0.1:3000`.

Environment files (never commit them):

| File | Variable | Purpose |
| --- | --- | --- |
| `backend/.env` | `MONID_API_KEY` | Server-side Monid key for live evidence routes. |
| `backend/.env` | `LLM_*` | Optional provider for the `/lab` planner/interpreter. |
| `frontend/.env` (or `.env.local`) | `THESYS_API_KEY` | Server-side OpenUI gateway key for AI composition. |
| `frontend/.env` | `OPENUI_MODEL`, `OPENUI_BASE_URL` | Optional composition model/endpoint overrides. |
| `frontend/.env` | `BACKEND_URL` | Backend target for the `/api/backend/:path*` rewrite (default `http://127.0.0.1:8000`). |

No key is required to see the football investigation or the saved examples: the backend serves the pinned pack, and a missing or failed OpenUI gateway falls back to the validated local layout. Live Monid evidence needs `MONID_API_KEY`.

Manual start:

```bash
# terminal 1
cd backend
uv sync --locked
cp .env.example .env   # add MONID_API_KEY if you have one
uv run uvicorn api.main:app --reload --reload-dir evidence --reload-dir api --host 127.0.0.1

# terminal 2
cd frontend
npm ci
cp .env.example .env   # add THESYS_API_KEY if you have one
npm run dev -- --hostname 127.0.0.1
```

Open http://127.0.0.1:3000. API docs: http://127.0.0.1:8000/docs.

## Tests

```bash
# backend: 146 tests
cd backend && .venv/bin/python -m pytest -q

# frontend typecheck + lint
cd frontend && npx tsc --noEmit
cd frontend && npx eslint src/app/Investigation.tsx src/app/FootballInstruments.tsx \
  src/app/investigation-spec.ts src/app/football-math.ts src/app/source-discovery.ts \
  src/app/api/investigation/route.ts src/app/layout.tsx src/app/page.tsx

# pure calculation / OpenUI spec / discovery tests (no network)
cd frontend
for t in scripts/test-football-math.mjs scripts/test-investigation.mjs \
         scripts/test-source-discovery.mjs scripts/test-plan-math.mjs \
         scripts/test-compose.mjs scripts/test-sim.mjs; do node "$t" || exit 1; done
```

Automated coverage includes the football pack shape and provenance digests, final table and tiers, exact T=50%, T=60% and T=64% calculations, non-empty tier cells across the full grid, malformed-pack rejection, boundary inclusion, spec acceptance/rejection per report kind, candidate deduplication, blend/tie/clamp math, and formatting. Browser checks were run with Playwright (slider recomputation with zero network requests, presets, mobile width, live Monid flows). A production `next build` was verified in a clean copy; without gateway keys it serves the validated local OpenUI layout.

Rebuild the football pack from the pinned public commit (about 1.1 GB of raw event JSON is downloaded to a cache directory; it is not committed):

```bash
cd backend
.venv/bin/python scripts/build_football_data.py --cache-dir var/football-cache
```

The checked-in `evidence/data/pl_2015_16_football.json` is the output of that script.

## Architecture

| Path | Responsibility |
| --- | --- |
| `backend/evidence/monid.py` | Free-endpoint-only Monid adapter: discover → inspect → run, price recheck, receipts. |
| `backend/evidence/tables.py`, `comparison.py`, `plans.py` | Untrusted-table extraction, rate comparison with crossing weight, explicit USD term-plan parsing. |
| `backend/evidence/football.py` | Validates the StatsBomb pack and precomputes the 49-point cutoff grid with `fractions.Fraction`; exposes `football_evidence()`. |
| `backend/api/__init__.py` | FastAPI app; `/evidence/search`, `/evidence/fetch`, `/evidence/football`; existing lab routes unchanged. |
| `backend/scripts/build_football_data.py` | Reproducible pack builder from the pinned `hudl/open-data` commit (match list + 380 event files). |
| `frontend/src/app/Investigation.tsx` | Homepage state, presets, NL/source flow, report header/insight/provenance, OpenUI renderer and fallback. |
| `frontend/src/app/FootballInstruments.tsx`, `football-math.ts` | OpenUI football instruments; pure blend/tie/format helpers checked by node tests. |
| `frontend/src/app/PlanInstruments.tsx`, `plan-math.ts` | OpenUI subscription instruments; integer-cent DP. |
| `frontend/src/app/investigation-spec.ts` | OpenUI component catalogue (`reportSpec`) and strict per-kind `validReport` gate. |
| `frontend/src/app/api/investigation/route.ts` | Server-side Thesys/OpenUI gateway; streams a layout program, never statistics. |
| `frontend/src/app/source-discovery.ts` | Query cleanup, source ranking, candidate inspection/deduplication, unmatched-table preview. |
| `frontend/src/app/lab/page.tsx` + `frontend/src/components/` | Existing analysis lab (old workspace) at `/lab`. |
| `frontend/src/app/sample.json` | Saved baseball evidence + receipts used by “Load saved example”. |

Separation of responsibilities is deliberate: the LLM sees non-statistical metadata and chooses an OpenUI layout; deterministic Python/TypeScript owns evidence parsing, statistical definitions, calculations and threshold analysis. No model output is ever parsed as a number.

## Evidence and honesty rules

- Every displayed rate comes from counted records; no missing values, sources or confidence claims are invented.
- Different leagues, seasons, membership tiers or statistical definitions are never mixed. The football pack is a single competition and season; subscription terms must be one market and one tier.
- “Curated open data” is labelled as such with source, commit, metric, outcome and tier definitions, definitions of units, and limits. It is not called live evidence.
- Monid-sourced evidence shows receipts and cost; live tables are inspected for column semantics before any report is composed.
- The football investigation is a descriptive analysis of one season, not a causal claim.

## Deployment notes

- **Backend:** run `uvicorn api.main:app --host 0.0.0.0 --port 8000` from `backend/` with `MONID_API_KEY` in the environment. The football pack lives at `evidence/data/pl_2015_16_football.json` inside the package. Evidence routes are unauthenticated development endpoints: add authentication and rate limits before exposing the backend directly to the public.
- **Frontend:** build with `npm run build` and run `npm start` (or Vercel). Set `BACKEND_URL` to the reachable backend URL before building/starting so `/api/backend/*` rewrites resolve, and set `THESYS_API_KEY` server-side. No Monid key belongs in the frontend.
- **Secrets:** `.env*` files are ignored; only `.env.example` templates belong in version control.
- **Submission:** see `SUBMISSION.md` for the judge-facing pitch, demo script and checklist.
