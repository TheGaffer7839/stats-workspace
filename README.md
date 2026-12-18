# Breakpoint

**Under what conditions does a claim stop being true?**

Breakpoint is an adversarial statistical workbench built for the OpenUI **Burn the Chat** hackathon (Application track). Ask a comparison question. Breakpoint retrieves real evidence, calculates every number deterministically, and uses OpenUI to compose an interactive workspace where the assumptions are sliders. Move a cutoff or a weighting and the answer updates in the browser — no chat, no LLM call, no model-written numbers.

## Public demo

- **Live:** <https://chapter-strategic-homeless-euro.trycloudflare.com> — production build served from a single Mac through a cloudflared quick tunnel (no uptime guarantee; the Mac must stay awake and connected).
- **Walkthrough video:** 64 seconds, committed at [`docs/demo.mp4`](docs/demo.mp4) (2.4 MB). The submitted video is published on YouTube/Loom.
- **Live search** needs `MONID_API_KEY` on the backend. On the public demo the key is set and the live flow is verified end to end (2026-12-18): Nintendo subscription search → human review gate (official Nintendo source) → $15.98 verdict, receipts USD 0.00. Without the key, the app states “Set MONID_API_KEY on the backend. Previous report retained.” and every non-live vertical (football, saved baseball, buy-vs-pay-per-use) remains fully interactive.
- **Limits while public:** `BREAKPOINT_PUBLIC_DEMO=1` — free local reads (`GET /healthz`, `GET /evidence/football`, `GET /catalogue`, `GET /datasets/{id}`) are always served; evidence search/fetch/prices, catalogue fetch/analyze/suggest, pasted-text and OpenUI composition POSTs share one 80/hour in-memory quota (≤16 KB bodies). Paid shopping stays disarmed.

## What is in the product

### 1. Football possession — flagship investigation

The football investigation at `/investigate` investigates: *“Does having more possession make a football team more likely to win?”*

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

Monid credentials stay in the backend environment. The default adapter permits only known free endpoints, re-checks price before running, rejects unexpected costs, and never automatically falls back to a paid endpoint. The UI shows the display → inspect → run receipt chain.

### 3. Existing analysis lab

`/lab` retains the original Stats Workspace: CSV upload, registered statistical methods, planning, integrity corrections and exploratory sweeps (see `backend/README.md`). It shares the FastAPI backend and SQLite store with the evidence routes.

### 4. The source catalogue — any comparison question, any dataset

The homepage opens with a **source catalogue**: free, no-key data sources that answer whole families of comparison questions with one fetch.

- **Currency exchange rates** (Frankfurter, live) — ECB daily reference rates between two currencies.
- **Weather** (Open-Meteo, live) — archived daily temperatures for a named place or a coordinate.
- **Wikipedia pageviews** (live) — daily views of any page.
- **Premier League 2015/16** (pinned snapshot) — the flagship football pack as catalogue entry #1; its source page links to the full `/investigate` workbench, which is unchanged.

Flow: a question (or a card's *Ask this* example) goes to deterministic rules in `backend/sources/select.py`, which match an entry and pre-fill a parameter form with everything they parsed (currencies, dates, place). Only questions no rule covers are sent to the LLM as a structured multiple-choice over the catalogue, validated by the same code that runs the fetch; with no LLM configured the answer degrades honestly to `matched:"none"` plus fallbacks — Monid web search or the user's own pasted table. The user confirms the parameters; the backend fetches with stdlib `urllib`, stores the dataset with units and full provenance, and computes the threshold grid server-side.

The `/source?ds=…` page renders the generic instrument: the same cutoff semantics as the football deep bench (server-computed 49-point grid, linear blending between the neighboring exact points, flip-point marker, Wilson confidence intervals, side-by-side group bars, a verdict card with five honest outcomes), plus a provenance card and a sufficiency banner when rows fall below the entry's minimum.

**Bring your own data (`/text`).** Clean comma/tab/semicolon-separated tables are read by a deterministic parser in `backend/textdata/` with no model call and no key; every conversion is shown for confirmation before the dataset is stored. The user then picks the threshold column, an optional group column and an optional 0/1 outcome column, and the server builds the same grid (`build_grid`), surfacing its 422 messages verbatim when a column fails a check. Messier text still routes through the language model when `LLM_*` is configured — otherwise the endpoint returns a 502 that says exactly that, and that clean tables read without it.

**Advanced mode.** Every answer page (`/source`) has an *Advanced* toggle that opens the full method registry on the same dataset. `POST /datasets/{id}/advanced/suggest` types each column (number, count, category, yes/no, date/time, duration, money, place, rank, text) from the catalogue schema, the text-entry units and the values, names the data's shape (over time, entities with attributes, events, counts by category, rankings) and offers only methods whose registry roles fit **and** whose dry run on the real rows is not blocked — trend over time (`linear_trend`), group comparisons (Welch, Mann-Whitney, ANOVA, Kruskal-Wallis, two-way ANOVA), correlation and regression, chi-square/Fisher on a server-computed crosstab, and the three threshold-probability methods. Rules only; no model phrases or ranks them. Anything that cannot run becomes a plain *what's missing* card (for example "Saturday has 1 row; at least 5 per group are needed. Add more Saturdays, or compare weekdays vs weekends."). A click goes through `POST /datasets/{id}/advanced/plan` and the existing `POST /plan/{id}/confirm`, so multiple-testing corrections, assumptions and run history apply. The card is also the `AdvancedCard` OpenUI component.

**Offline demo.** *Offline demo: 120 students, no network* on the homepage (or `/demo`) stores `demo/students.csv` via `POST /demo/students`, shows the threshold answer and opens Advanced mode — no model call and no external request.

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

No key is required to see the football investigation, the saved examples or the source catalogue (its pasted-text path reads clean tables deterministically). The backend serves the pinned pack, and a missing or failed OpenUI gateway falls back to the validated local layout. Live Monid evidence needs `MONID_API_KEY`.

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
# backend: 244 tests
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

Automated coverage includes the football pack shape and provenance digests, final table and tiers, exact T=50%, T=60% and T=64% calculations, non-empty tier cells across the full grid, malformed-pack rejection, boundary inclusion, spec acceptance/rejection per report kind, candidate deduplication, blend/tie/clamp math, formatting, the deterministic text parser (separators, column kinds, truncation with an honest `needs_review` note, prose refusal), and the catalogue API (entry listing, rule matching, keyless degradation, grid building, 422 messages, CSV export and the public-demo guard). Browser checks were run with Playwright (slider recomputation with zero network requests, presets, mobile width, live Monid flows). A production `next build` was verified in a clean copy; without gateway keys it serves the validated local OpenUI layout.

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
| `backend/sources/` | The source catalogue: entry registry (4 entries), stdlib-urllib fetchers, `build_grid` (49-point threshold grid, exact fractions), `headline`, sufficiency checks, `public()` and deterministic fast-path selection (`select.py`) with LLM fallback. |
| `backend/textdata/__init__.py` | Deterministic delimited-table parser (comma/tab/semicolon, no model, no key) used by `POST /datasets/from-text` before any LLM is tried. |
| `backend/api/__init__.py` | FastAPI app; `/evidence/search`, `/evidence/fetch`, `/evidence/football`, `/catalogue*`, `GET /datasets/{id}`, public-demo guard; existing lab routes unchanged. |
| `backend/scripts/build_football_data.py` | Reproducible pack builder from the pinned `hudl/open-data` commit (match list + 380 event files). |
| `frontend/src/app/Investigation.tsx` | Homepage state, presets, NL/source flow, report header/insight/provenance, OpenUI renderer and fallback. |
| `frontend/src/app/FootballInstruments.tsx`, `football-math.ts` | OpenUI football instruments; pure blend/tie/format helpers checked by node tests. |
| `frontend/src/app/PlanInstruments.tsx`, `plan-math.ts` | OpenUI subscription instruments; integer-cent DP. |
| `frontend/src/app/investigation-spec.ts` | OpenUI component catalogue (`reportSpec`) and strict per-kind `validReport` gate. |
| `frontend/src/app/api/investigation/route.ts` | Server-side Thesys/OpenUI gateway; streams a layout program, never statistics. |
| `frontend/src/lib/catalogue.ts` | Catalogue client, server-grid blending (snap-to-step, clamp, linear blend), verdict bands (supported / weaker / disappears / reverses / insufficient) and the sessionStorage snapshot receipt that deep-links `/source?ds=…`. |
| `frontend/src/app/Start.tsx` | Homepage: question form with catalogue suggestion panel, editable parameter form, fallback cards (Monid search / paste data), live source cards. |
| `frontend/src/app/SourcePage.tsx`, `SourceInstrument.tsx` | The generic threshold workbench at `/source` for any catalogue or pasted dataset. |
| `frontend/src/app/TextPage.tsx` | `/text`: paste → deterministic read → confirm → column picker → server grid. |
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

### Live decision investigation (current product)

Start in the investigation workspace and choose **Subscription costs**, or enter a
comparison question. The free Monid search tool discovers candidate sources and
the fetch tool extracts supported table formats. Before the report is generated, the
user selects the actual dataset and can inspect more sources. Different matching
table shapes are flagged for review rather than silently merged.

OpenUI composes a question-specific report from the allowed instruments, including
explicit two-column Pair groups, price/usage sensitivity, and the evidence audit.
All calculation inputs come from validated source tables, not the model. The
budget planner and integer-cent price-stress test are separate from the verified
source prices. The original statistical lab remains available at /lab.

- Live flow: discover → inspect free pricing and input schema → run → review evidence
  → generate OpenUI → modify assumptions locally.
- Monid catalog candidates, selected tool price, run ID and reported cost remain
  visible. Successful free evidence responses are cached for five minutes (32
  entries in memory); cached receipts are explicitly labelled.
- Saved investigations are local to the browser (up to eight). Reopen without
  external calls, copy a finding with its source, or export the evidence and
  validated OpenUI program. A saved report is not a fresh price quote.
- The football dataset is a labelled saved case, not a substitute for arbitrary
  football questions. Typed questions initiate source discovery.
- Supported live evidence is deliberately limited to compatible HTML tables:
  same-tier USD subscription periods and two-group segmented count comparisons.
  Arbitrary webpages, sports leagues or product pricing are not guaranteed.

**Verified live demo:** US Nintendo Switch Online Individual membership. Official
source returned $3.99 monthly, $7.99 quarterly, $19.99 annual. At six months,
the cheapest schedule is two quarterly purchases ($15.98); at eight months,
the annual term wins ($19.99). The six-month hypothetical annual price ceiling
is $15.97 (one cent higher is a tie). A $20 budget covers 12 months. Monid search
and fetch reported $0.00. Prices may change on future fetches.


### Purchase vs pay-per-use workspace

Open `/decision` to find price mentions through the free TinyFish search and markdown fetch tools, review the literal source context, or enter an explicitly labelled user assumption. Historical prices and current price mentions are distinguished where identifiable; recommendations sections and obvious shipping thresholds are filtered. These are not guaranteed checkout prices. The confirmed scenario drives exact integer-cent ownership and recurring-cost calculations, an interactive timeline, and the minimum monthly usage needed to change the outcome. The separate OpenUI `Decision` specification enables a layout selected for this decision type, with validated fallback and local scenario saving.

The experimental LiteScrape structured-shopping adapter is disabled by default and requires both an operator-created one-use marker and explicit UI confirmation. Its quoted price was $0.00015 in one live inspection, but the live execution's billing telemetry did not verify. Do not market it as a working live paid provider; no second charge was attempted. Automated tests use a fake transport only.

### Production rehearsal

Stop the development launcher before running:

```bash
./start-breakpoint.sh --production
```

This builds the Next.js frontend, starts FastAPI without reload, and runs the production frontend bound to localhost. Keep the same server-only environment files. On 2026-12-18 the production build was verified end to end: served with `BREAKPOINT_PUBLIC_DEMO=1` behind a cloudflared quick tunnel, with `/`, `/investigate`, `/decision` and proxied `/api/backend/evidence/football` all returning 200 and the production-mode Chromium smoke passing (see `SUBMISSION.md` §6). Do not expose the unrestricted backend rewrite publicly without authentication and a budgeted Monid workspace. Paid shopping must remain disarmed.

Additional check: `cd frontend && node scripts/test-decision.mjs` (4,356 ownership scenarios plus OpenUI validation checks).


### Public demo mode (single instance)

The homepage is now a zero-network introductory screen: two explicit question types, a deterministic illustrative crossover, and one-click examples. `/investigate` is the full comparison workspace; `/decision` is the ownership workspace. The subscription shortcut opens live Monid discovery without first loading a football report. The offline baseball shortcut performs no Monid call.

To rehearse deployment without exposing the advanced lab:

```bash
BREAKPOINT_PUBLIC_DEMO=1 ./start-breakpoint.sh --production
```

Set the flag in **both** backend and frontend environments at build and run time. Public demo mode permits only `GET /healthz`, `GET /evidence/football` and POST search/fetch/prices on the backend; all other backend routes (including data uploads, private lab data and paid shopping) are denied. The Next gateway blocks the lab composition endpoint. The evidence API is capped globally at 80 requests/hour and the investigation OpenUI endpoint at 60/hour; override using `BREAKPOINT_EVIDENCE_HOURLY` and `BREAKPOINT_COMPOSE_HOURLY` respectively. These are in-memory, process-local quotas, not distributed protection: use a single instance and a reverse proxy with HTTPS, request size/IP rate limits, and configure provider workspace-level budgets before public deployment. Limits reset when the process restarts. The server stays bound to loopback; the only public surface is the cloudflared quick tunnel to the frontend (see **Public demo** above), and the backend still needs authentication before any broader exposure.

`node frontend/scripts/test-entry.mjs` tests question routing and quota behaviour. Backend tests cover the public-mode route allowlist and exhausted quota. Paid shopping is explicitly unavailable in this mode.
