# Frontend design — Breakpoint

**In one line:** a light, evidence-first investigation page where a claim becomes a set of deterministic calculations, OpenUI composes the report from a fixed instrument catalogue, and every assumption is a slider that recomputes in the browser.

This document describes the homepage shipped for the OpenUI **Burn the Chat** hackathon. The original dark "Instrument Lab" workspace still exists at `/lab` for CSV uploads and registered statistical methods; it is linked from the top bar and is not needed for the main experience.

---

## 1. Product flow

```
claim / preset / URL
        │
        ▼
 resolve evidence ──────────────► curated football pack (StatsBomb Open Data, pinned)
        │                        or saved baseball example (sample.json)
        │                        or Monid: search → fetch batch → inspect → review/candidate
        ▼
 ask OpenUI gateway for a layout program (metadata only, never statistics)
        │
        ▼
 validate program against the kind's allowed + required instruments
        │  invalid / gateway down → validated local fallback program
        ▼
 render one <Renderer>; instruments read numbers from React contexts
        │
        ▼
 sliders and presets update context state → pure functions recompute → no network, no LLM
```

The workspace is **not a chat**. There is a single claim box and a report composed of instruments. The generated layout program can reorder and choose instruments; it cannot change the numbers, add raw HTML/Markdown, invent components or call tools.

### Claim routing (`Investigation.tsx`)

1. **Boot (once, guarded by `bootRef` for React strict mode).** `openFootball(footballQuestion, true)` loads `GET /api/backend/evidence/football`, renders the football report, and asks `/api/investigation` for a `kind: "football"` layout. If the pack cannot be loaded, the saved baseball report (`sample.json`) is shown and the status explains the fallback.
2. **Sidebar presets.** `Football possession`, `Subscription costs` (Nintendo Support US pricing page), `Baseball` (saved page), `Airline punctuality` (course page with a multi-city AA/AW table) and `Load saved example` (local reset, no network). Presets fill the claim box and run the URL flow, so they exercise the same discovery and extraction path as a user-supplied URL.
3. **Football question.** With no URL or batch, `isFootballQuestion(claim)` routes claims containing possession/pass-share terms plus football/win terms to the curated pack. The header always says `Curated open data · StatsBomb Open Data · Premier League 2015/16 · 380 matches`; it is never labelled live.
4. **Free-text question.** Search via `POST /api/backend/evidence/search` (Monid free TinyFish endpoints), rank readable HTML sources, fetch the top three with `POST /api/backend/evidence/fetch`, and inspect returned tables in the browser. If no source has compatible data, the first rows of the first table-bearing document are shown for inspection only. Searches and source-row **Inspect/Retry** clicks show **Review the evidence** cards (even when only one candidate remains); the question and a preset or URL-form source compose directly when exactly one candidate is found.
5. **Dedicated URL.** The `Use a specific source` disclosure adds a URL form paired with the current claim; the URL is fetched and inspected directly, so a single compatible candidate composes without an extra click.

Until a new report is composed, the previous report stays on screen under the warning *“Previous report · Results below are not an answer to the new investigation.”*

---

## 2. Visual system

- **Canvas:** warm light page (`#f7f7f5`) with white cards, 1 px `#e3e5e9` borders and 15 px radii. The page is a full-height scroll container (`.page`); the top bar is sticky.
- **Accent:** indigo `#4f5bd5` for actions, links, slider thumbs and the breakpoint header. The verdict card is dark navy `#20283b` with white numerals. Green is reserved for provenance/`sourceState` checks, amber for review/previous-report warnings.
- **Type:** Geist Sans for everything, Geist Mono for the numeric badges, `code` and tabular figures (`font-variant-numeric: tabular-nums`). Hero 30–47 px; card titles 20 px; body 13–15 px; eyebrow labels 10 px uppercase.
- **Layout:** 218 px sidebar + fluid workspace capped at 1600 px with a 1130 px report column. Report rows are `.split` (two columns, later children full width) or stacked. Under 1000 px the sidebar becomes a horizontal preset strip inside the shell; under 690 px cards use one column, the header breakpoint stacks above the title, the tier table wraps, and the wide cutoff chart scrolls sideways inside its card with a visible hint.
- **Icons:** `lucide-react` only.
- **Motion:** short CSS transitions for buttons and bars, a spinner for busy states, and a global `prefers-reduced-motion` rule that disables animation and transitions. No chart library on the homepage — instruments use inline SVG so they stay crisp and instantly reactive.
- **Legacy lab:** `globals.css` still defines the dark Instrument Lab tokens used by `/lab`; `.page` overrides `color-scheme: light` and its own tokens for the homepage.

---

## 3. OpenUI integration

### Catalogue and validation

`investigation-spec.ts` defines the zero-prop instruments and exports `reportSpec` (the OpenUI component spec sent to the gateway). `validReport(text, kind)` parses a candidate program and accepts it only when all of these hold:

- root is `Report`, with an array of inline component calls and an optional `"split"` / `"stack"` layout;
- no parser errors, unresolved refs, incomplete output, query/mutation statements or state declarations;
- every child is an allowed instrument for that report kind;
- no duplicate instruments, and every required instrument is present.

| Kind | Allowed instruments | Required |
| --- | --- | --- |
| `rates` | `Verdict`, `Weighting`, `Records`, `SeasonBars`, `Exposure` | `Verdict`, `Weighting` |
| `plans` | `PlanVerdict`, `Duration`, `CostCurve`, `PlanPrices`, `Schedule` | `PlanVerdict`, `Duration`, `PlanPrices`, `Schedule` |
| `football` | `FootballVerdict`, `CutoffCurve`, `AdjustmentControl`, `TierTable`, `OpponentMix` | `FootballVerdict`, `CutoffCurve`, `AdjustmentControl` |

### Fallback programs

```ts
defaultProgram  = 'root = Report([Verdict(), Weighting(), Records()], "split")'
planProgram     = 'root = Report([PlanVerdict(), Duration(), CostCurve(), Schedule(), PlanPrices()], "split")'
footballProgram = 'root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), TierTable(), OpponentMix()], "split")'
```

`streamLayout()` posts to `/api/investigation`, reads the plain-text stream, and caps the response at 4000 characters. While streaming it tries to parse partial content; it commits a layout only when it is complete and valid. On success the status reads **“AI-generated OpenUI report”**. On any failure it keeps the kind's fallback and reports **“Default OpenUI layout · …”** without blocking the investigation.

### What the gateway sees

`src/app/api/investigation/route.ts` (server only) validates the body with zod and sends the OpenUI system prompt plus non-statistical metadata to an OpenAI-compatible chat-completions endpoint (`OPENUI_BASE_URL ?? https://api.thesys.dev/v1`, model `OPENUI_MODEL ?? google/gemini-3.6-flash-free`, key `THESYS_API_KEY`). The payload contains only the claim, kind, and counts/flags such as `reversal`, `periods`, `segment` and `metric` — never extracted tables, calculations or evidence rows. The route streams model text back as `text/plain`; the browser validates it. If the gateway is not configured or unreachable, the route returns 502/503 and the client shows the fallback layout.

### Rendering

One `library` (created with `createLibrary`) and one `<Renderer>` render the program. Instruments are thin views over three contexts:

- `FootballContext`: `{ data, threshold, weight, changeThreshold, changeWeight }`
- `PlanContext`: `{ data, months, change }`
- `Context` (rates): `{ c: comparison, t, change }`

No instrument fetches data or holds numeric state of its own; slider moves only update the relevant state in `Investigation.tsx`. That keeps the OpenUI-composed layout visually generative while every displayed number remains deterministic.

---

## 4. Instruments

### Rates (`PlanInstruments.tsx` is plans; rates views live in `Investigation.tsx`)

| Instrument | Content |
| --- | --- |
| `Verdict` | Dark card: current leader, both pooled → equal-weight blended rates, difference. |
| `Weighting` | SVG slope chart from pooled to equal weighting with a `t` slider and presets (`All attempts`, `Tie at x%` when a crossing exists, `Equal …`). |
| `Records` | Source counts per segment and total, with rates. |
| `SeasonBars` | Per-segment bar comparison. |
| `Exposure` | Per-group composition of attempts across segments, blended toward equal shares as `t` moves. |

For rates, blending is `pooled[i] + t * (equal[i] - pooled[i])` with a `1e-12` tie threshold. The tie weight comes from the backend (`comparison.crossing`).

### Plans (`PlanInstruments.tsx`, `plan-math.ts`)

| Instrument | Content |
| --- | --- |
| `PlanVerdict` | Cheapest total, purchase combination, access covered, savings vs monthly-only, unused prepaid time. |
| `Duration` | 1–24 month slider (step 1) and presets 1/3/6/12/24. |
| `CostCurve` | Clickable month-by-month cost bars comparing the optimal schedule with monthly-only purchases. |
| `PlanPrices` | Source price per individual term, effective monthly cost, and cost of covering the horizon with that term alone. |
| `Schedule` | Exact purchase counts, payment total, unused-time sentence and assumptions. |

`optimize(plans, months)` uses integer cents and counts purchases. It allows coverage up to `months + longestTerm - 1` (never optimal to buy more), breaking cost ties by fewer payments. `firstLongTermSwitch(plans)` returns the first horizon (1–24) where the optimal schedule using all terms is strictly cheaper than the optimal schedule using shorter terms only; the header offers a jump button to that month. Prices come from the source table; nothing is fetched on interaction.

### Football (`FootballInstruments.tsx`, `football-math.ts`)

| Instrument | Content |
| --- | --- |
| `FootballVerdict` | Dark card: headline (`More possession, more wins` / `Less possession, more wins` / `Win rates are tied`), mode chip, sample sizes, blended rates, gap. |
| `CutoffCurve` | 40–64% SVG chart of raw and tier-adjusted win-rate gaps across all 49 grid cutoffs, current setting marker, 0.5 pp range slider, presets 40% / 50% majority / 60%. |
| `AdjustmentControl` | Slope chart from as-played to equal-tier weighting at the current cutoff, 0–1 weight slider (step 0.001), presets `As played`, `Tie at x%` (when raw and equal gaps have opposite signs), `Equal tiers`. |
| `TierTable` | Per-opponent-tier win rates above/below the cutoff with W/N counts and gaps, equal-tier summary row and raw row. |
| `OpponentMix` | Stacked bars and legends showing each possession group's opponent-tier mix. |

All values are looked up from the backend grid; the browser never recomputes a group statistic:

- `gridPoint(grid, threshold)` requires `threshold` to lie on the grid (`round((threshold - min) / step)`, verified within `1e-9`).
- `blend(point, weight)` clamps the weight to `[0, 1]` and linearly interpolates each side's rate between the raw rate (`weight = 0`) and the equal-tier rate (`weight = 1`). Leader is decided with `1e-12` tolerance.
- At the `weight = 1` endpoint, the equal-tier value is the unweighted mean of the three tier win rates, computed with `Fraction` in Python.
- `tierMix(point, side)` returns tier counts and shares; `OpponentMix` derives the Bottom 6 share sentence from those counts.
- Formatting helpers: `formatPct` (1 decimal), `formatPp` (signed, 1 decimal, true minus), `formatCutoff` (1 decimal), `weightLabel` (integer when within 0.05 of an integer, otherwise 1 decimal).

The displayed metric is always **“completed-pass share as a possession proxy”**. It is not described as exact time of possession. See the root `README.md` for the definitions, verified values and limits.

---

## 5. Evidence, provenance and honesty UI

- **Header state.** Football: `Curated open data · StatsBomb Open Data · Premier League 2015/16 · 380 matches`. Plans: `Live evidence · N subscription terms`. Rates: `Live evidence` or `Saved evidence` plus the number of segments. A visible breakpoint badge appears only when a crossing exists (or `No tier-adjustment tie here` for football cutoffs without one).
- **Insight strip.** A one-sentence summary derived in code from the current state: rates use initial vs equal-weight leaders; football compares raw and adjusted leaders (reversal, both-agree or tie). It is deliberately plain React, not model output.
- **Football provenance disclosure.** `Dataset, method and limits` lists evidence attribution with links to the StatsBomb repository and media pack, coverage, pinned commit with source files and SHA-256 digests, metric definition, outcome definition, opponent-tier definition, limits and build command/timestamp. Data comes from the backend pack metadata, not hard-coded prose.
- **Live evidence disclosure.** `Evidence and Monid costs` lists the source URL and receipts (provider/endpoint, reported cost, completion time, run ID, and the discover → inspect → run selections when present).
- **Review and previews.** Candidate cards show group/tier names, segment count, a match hint, the source link, and an optional preview of the first five rows. Unmatched tables are shown only as first rows for inspection and never converted into numbers.
- **Football empty-state guard.** If the pack fails on boot, the app falls back to the saved baseball report with an explicit status message. In-report failures (for example fetching a user URL) keep the previous report, with the status text appended with `. Previous report retained.`

---

## 6. Source discovery (`source-discovery.ts`)

Pure TypeScript, unit-tested without a browser or network:

- `discoveryQuery(claim)` strips common question/plan boilerplate for plan questions and appends `official support membership pricing table monthly annual` to steer discovery.
- `rankSources(claim, sources)` drops non-HTTP links, YouTube/TikTok, file downloads and duplicate canonical URLs, then scores by term coverage in title/snippet/URL, table/price clues, support/docs domains, and original rank. The top three are fetched automatically; the rest stay available via **Inspect next**.
- `inspectCandidates(claim, sources, docs, errors)` maps backend documents to sources. Each extracted table can yield either a `comparison` (rates/Simpson's-paradox shape) or one or more `plan` price sets. Candidates are deduplicated **within each source and globally** by their data fingerprint (plan: region, tier, currency, terms and cents; rates: metric, segment label, groups and every period count). The highest-scoring copy is kept; the rest are dropped before the review screen. Sources with no compatible table get a `matched` / `no-match` / `unreadable` check with detail text.
- `previewTable(docs)` returns the first five rows of the first document that has a table, so table-less leading documents do not hide usable evidence.

Candidate scoring rewards group names appearing in the claim, plan candidates for plan-like questions, region mentions (US/USA maps to United States), and text coverage. Scores affect ordering and dedupe only, never a calculation.

---

## 7. File map

| File | Responsibility |
| --- | --- |
| `src/app/page.tsx`, `layout.tsx` | Homepage entry; metadata (`Breakpoint — Under what conditions does a claim stop being true?`); Geist fonts. |
| `src/app/Investigation.tsx` | All homepage state, presets, boot, Monid flow, URL flow, review UI, headers, provenance details, OpenUI library + renderer, fallback logic. |
| `src/app/FootballInstruments.tsx` | Five football OpenUI instruments and `FootballContext`. |
| `src/app/football-math.ts` | Football types, grid lookup, blend/tie math, tier mix, intent detection and formatters. |
| `src/app/PlanInstruments.tsx`, `plan-math.ts` | Subscription instruments, integer-cent DP and switch horizon. |
| `src/app/investigation-spec.ts` | Descriptions, zero-prop catalogue, spec library, fallback programs, per-kind `validReport`. |
| `src/app/source-discovery.ts` | Discovery query construction, source ranking, candidate extraction/dedupe, preview fallback. |
| `src/app/api/investigation/route.ts` | Server-only OpenUI gateway with zod input validation, streaming output, model/prompt selection per kind. |
| `src/app/investigation.module.css` | All homepage styles, including responsive and reduced-motion rules. |
| `src/app/sample.json` | Saved baseball evidence and receipts for the offline example. |
| `src/app/lab/page.tsx`, `src/components/` | Existing dark analysis lab at `/lab`; unchanged by the homepage. |
| `public/breakpoint.html`, `public/preview.html` | Standalone static offline preview from the earlier replay step. |

---

## 8. Verification

Run from `frontend/`:

```sh
npx tsc --noEmit
npx eslint src/app/Investigation.tsx src/app/FootballInstruments.tsx \
  src/app/investigation-spec.ts src/app/football-math.ts src/app/source-discovery.ts \
  src/app/api/investigation/route.ts src/app/layout.tsx src/app/page.tsx
node scripts/test-football-math.mjs
node scripts/test-investigation.mjs
node scripts/test-source-discovery.mjs
node scripts/test-plan-math.mjs
node scripts/test-compose.mjs
node scripts/test-sim.mjs
```

Browser checks were run against the running app with Playwright (Chromium):

- Homepage boots the football report through `GET /api/backend/evidence/football` plus a single `POST /api/investigation`; status becomes **AI-generated OpenUI report**.
- Slider and preset interactions (cutoff 40 / 42.5 / 50 / 55 / 60 / 64, adjustment 0 / tie / 1, tier presets) update all five instruments with **zero network requests** after the initial load.
- Desktop (1440 px) and mobile (390 px) renders have no console or page errors and no horizontal document overflow; the wide cutoff chart scrolls inside its own card.
- Live regressions: subscription preset (DP and switch month), airline preset, saved baseball reset, a Monid free-text Nintendo query that dedupes to one candidate and composes a plan report, and an unsupported generic HTML table URL that returns no candidates, shows the first-rows preview and retains the previous football report.
- Production build: `next build` succeeds in a clean copy (no env files) and `next start` serves the page with the validated fallback layout when no gateway key is configured; no gateway key names or values appear in the static bundle.

The football numbers, pack validation and endpoint behavior are covered by the backend suite (`backend/tests/test_football.py` and related tests; see root `README.md`).
