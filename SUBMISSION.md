# Breakpoint — submission notes

**OpenUI “Burn the Chat” hackathon · Application track**

> **Under what conditions does a claim stop being true?**

Breakpoint is an adversarial statistical workbench. Ask a comparison question; it retrieves real evidence, calculates every number deterministically, and uses OpenUI to compose an interactive report where the assumptions are sliders. Move a slider and the conclusion updates in the browser — no chat turn, no LLM call, no model-written numbers.

---

## Current release gate — 2026-12-19 (IST)

**Current integration baseline:** `main` at `23befff` (verified pushed). The release candidate is not yet approved for public deployment. The December 18 deployment, video and metrics below are historical; do not represent them as validation of the new homepage, Brain or Adjust.

- **Adjust:** browser-verified on isolated port 3100: synthetic student demo starts with 120 rows and a −6.54 point score difference. Change the measure to study hours, then keep cohort 2024: 62 rows, −0.371 h, confidence interval includes zero. Undo restores the original 120-row score answer. Original-source charts and advanced analyses are labelled separately.
- **Evidence:** the weather question and nonexistent-entity handling worked in preview. The TV episode comparison returned no answer; the Portugal/Greece population values require upstream verification. These are open release gates, not verified factual examples.
- **Monid and Nebius:** credentials remain server-side. Paid probes are development-only; public preview uses free-only Monid. Nebius smoke passed previously; that is not a guarantee of live question coverage.
- **Production:** existing public tunnel and video are older than this integration; stable HTTPS hosting, fresh production build, public smoke and updated video remain unverified for this release.

See [release checklist](docs/release-checklist.md) for commands and go/no-go criteria. Do not use an old video or a new deployment URL without confirming it is the one intended for submission.

## 0. Historical submission state (2026-12-18)

| Item | State |
| --- | --- |
| **Repository** | `https://github.com/TheGaffer7839/stats-workspace` — **`main` = `57f1b29` plus this docs-note commit**: fast-forward `29de32d → 21b7e2c` (public-demo guard + source catalogue) then `57f1b29` (test-environment fix so 244/244 holds on any machine, including ones with an LLM-configured `.env`); branch `breakpoint/claim-investigation` kept in sync and remains the working branch. Raw video fallback: `https://raw.githubusercontent.com/TheGaffer7839/stats-workspace/breakpoint/claim-investigation/docs/demo.mp4`. |
| **Live demo** | <https://chapter-strategic-homeless-euro.trycloudflare.com> — production build, single Mac, cloudflared quick tunnel. No uptime guarantee; the Mac stays awake until voting closes (Dec 21, 11:59 PM PT). |
| **Demo video** | 64 seconds, committed at `docs/demo.mp4` (2.4 MB). Sites shown, in order: Start → football flip (weight sweep → “Lower pass share leads”, cutoff 60 → −1.2 pp raw / −6.2 pp adjusted) → **live Monid** Nintendo subscription search → $15.98 · 2×quarterly verdict → baseball flip (8.78%, “David Justice leads”) → buy-vs-pay-per-use crossover sweep → airline verdict (flip at 26.55%). YouTube/Loom link: ⟨paste after upload⟩. |
| **Monid budget** | Free endpoints only (`/free/search`, `/free/fetch`). ~5 free-tier calls consumed in development/QA (live searches plus one table fetch; every receipt reported USD 0.00, well under the $1.00 budget). The public demo's live subscription flow was re-verified end to end on 2026-12-18 after the key was restored: review gate showing the official Nintendo source → `$15.98 = 2 × quarterly` verdict, 0 page errors. Public quota: 80 evidence POSTs/hour, 16 KB bodies, no paid fallback. |
| **Tracks** | Application (flagship) + **Best Use of Monid** checkbox ($1,500). |
| **Social** | X/LinkedIn post tagging `@openuidev` with the build link: ⟨post text in handoff⟩. |

**Three products, one principle.** The same architecture composes three different workspaces from three different questions: a football threshold workbench (curated, pinned StatsBomb 2015/16 — provenance, definitions and limits in the UI), a subscription plan optimizer (live Monid discovery → human review → integer-cent DP over terms), and a buy-vs-pay-per-use decision map (`/decision`, live price discovery with labelled assumptions). In each, the LLM only picks the layout; every number is counted, looked up or blended in tested code, and every slider recomputes in-browser with zero network calls.

---

## 1. The 30-second pitch

Most analytics chat ends with one confident sentence and a number nobody can inspect. Breakpoint does the opposite: it shows the number, then lets you move the conditions underneath it until the conclusion weakens, disappears or reverses.

The default investigation asks *“Does having more possession make a football team more likely to win?”* on a pinned StatsBomb Premier League 2015/16 pack (380 matches, 760 team-match rows).

- At a **50% completed-pass share** cutoff, *as played*, more possession leads: **37.2% wins vs 34.7%**, a **+2.5 pp** gap.
- Weight opponent tiers equally (Top 6 / Middle 8 / Bottom 6) and the conclusion **reverses**: **33.3% vs 37.2%**, **−4.0 pp**. The two settings tie at a **38.7%** tier-adjustment weight.
- The mechanism is visible: Bottom 6 opponents make up **39.5%** of the above-cutoff group versus **20.4%** of the below-cutoff group.
- Not every condition breaks the claim. At a **42.5%** cutoff, more possession still leads under both raw and equal-tier comparisons (**+4.0 pp** and **+0.1 pp**). At **60%**, the *raw* comparison reverses by itself (**35.0% vs 36.2%**, **−1.2 pp**). Breakpoint reports whichever of these is true at the current setting instead of forcing a dramatic story.

The same workspace handles **subscription cost plans** (cheapest combination of terms for any 1–24 months, e.g. Nintendo Switch Online US) and **Simpson’s-paradox rate comparisons** (saved baseball example, live airline punctuality).

---

## 2. Why OpenUI is fundamental, not decorative

- **A typed instrument catalogue, not free-form chat.** `investigation-spec.ts` defines 15 zero-prop components across three report kinds (`rates`, `plans`, `football`). The LLM receives the OpenUI spec and the claim plus non-statistical metadata (counts, segment label, metric name, whether a crossing exists) — never the evidence rows or computed statistics.
- **The model writes layout only.** `POST /api/investigation` asks the gateway for a single OpenUI Lang program, e.g. `root = Report([FootballVerdict(), AdjustmentControl(), CutoffCurve(), TierTable(), OpponentMix()], "split")`. The question determines which kind of interface is composed: a rate comparison, a subscription optimizer, or the football threshold workbench.
- **Strict validation with a safe fallback.** `validReport()` checks the root, allowed and required components per kind, uniqueness, layout and absence of parser errors/unresolved refs/state/statements. Invalid or unavailable generation falls back to a validated local OpenUI program, so the product never blocks on the model.
- **State lives outside the model.** Instruments read from React contexts (`FootballContext`, `PlanContext`, rates `Context`). Sliders and presets update state in `Investigation.tsx`; pure functions recompute and re-render instantly. No slider interaction touches the network or an LLM.
- **Different questions produce different workspaces.** The catalogue is intentionally split by evidence type, and within each kind the model chooses instruments and layout. `/lab` keeps the earlier CSV analysis environment as a separate link.

---

## 3. Demo script (about 3 minutes)

Run locally with `./start-breakpoint.sh` and open http://127.0.0.1:3000 (see §5).

1. **Football case at /investigate opens the football report** — header *“Curated open data · StatsBomb Open Data · Premier League 2015/16 · 380 matches”*, breakpoint badge **“Tier adjustment flips it at 38.7%”**, verdict **“More possession, more wins”**: 37.2% (142/382) vs 34.7% (131/378), gap **+2.5 pp**. Point out the insight strip: as played more possession leads by 2.5 pp; weight opponent tiers equally and less possession leads by 4.0 pp.
2. **Click “Tie at 38.7%”** (or drag the adjustment slider) — verdict becomes **“Win rates are tied”**, tier-adjusted chip, gap 0.0 pp. Then click **“Equal tiers”** — **“Less possession, more wins”**, 33.3% vs 37.2%, **−4.0 pp**. No network requests, no spinner.
3. **Click “60%”** — with *As played* selected: **“Less possession, more wins”**, 35.0% (64/183) vs 36.2% (209/577), **−1.2 pp**; the insight notes both raw and tier-adjusted comparisons agree (−1.2 pp raw, −6.2 pp adjusted). The tier chart now has no tie point and the header reads **“No tier-adjustment tie here”**.
4. **Drag the cutoff slider to 42.5%** — back to **“More possession, more wins”** at **+4.0 pp** raw. Click **“Equal tiers”** — still more possession, **35.2% vs 35.1%**, **+0.1 pp**. This is the honesty check: not every claim breaks.
5. **Show the cutoff curve** — raw and tier-adjusted gap lines over the full 40–64% range; at **64%** (adjustment 100%) the **“Tie at 19%”** preset exists and gives **36.0% vs 36.0%**.
6. **Open “Dataset, method and limits”** — StatsBomb attribution and media-pack link, pinned `hudl/open-data` commit `4b73468fc5b0f1950f9f66fada70ad3a4f9327cb`, coverage, definitions of completed-pass share (a possession proxy), win, opponent tier, and explicit limits (one season, descriptive not causal, no confidence intervals).
7. **Click “Subscription costs”** — live evidence via Monid’s free TinyFish endpoints. At 6 months: **$15.98**, **2 × quarterly**, **$7.96 saved vs monthly**, 0 unused months. The header offers **“First longest-term win — 8 mo”**; click it to jump there. Move the duration slider or click months to see the cost curve and schedule update instantly; open *Evidence and Monid costs* to show the discover → inspect → run receipts (reported cost USD 0.00).
8. **Click “Load saved example”** — offline baseball example (Derek Jeter vs David Justice, 1995–1997). Badge **“Ranking flips at 8.78%”**: Jeter leads pooled, Justice leads with years weighted equally. No network call on reset.
9. *(Optional)* **Click “Airline punctuality”** — live table where AW leads pooled (89.107% vs 86.728%) but AA leads when each city is weighted equally; ranking flips at **26.55%**.
10. *(Optional)* **Type a free-text question** such as “When is a Nintendo Switch Online annual membership cheaper than monthly in the United States?” and press **Investigate** — shows source discovery, candidate cards under **Review the evidence** (duplicates collapsed to one), preview tables, and only then composes a plan report.

---

## 4. What is actually built

| Area | Summary |
| --- | --- |
| Flagship evidence | StatsBomb Open Data, Premier League 2015/16, competition 2 / season 27, 380 matches → 760 team-matches. Pack stores provenance and per-file SHA-256 digests; rebuilt by `backend/scripts/build_football_data.py` from a pinned commit. |
| Deterministic football math | `backend/evidence/football.py`: validates the pack, expands team-matches, evaluates every 0.5 pp cutoff in 40–64% (49 points) with exact `Fraction` arithmetic, tier cells, equal-tier rates and crossing weight; rejects any grid with an empty tier cell. Exposed at `GET /evidence/football`. |
| Browser math | `football-math.ts`: grid lookup, linear raw→equal blend, tie epsilon, tier mix shares, formatters. `plan-math.ts`: integer-cent DP up to 24 months, fixed-cost helper, first longest-term switch. Rate blending: `pooled + t × (equal − pooled)`. |
| OpenUI layer | `investigation-spec.ts` catalogue + `reportSpec` + per-kind validator; `api/investigation/route.ts` server-side gateway; three fallback layout programs; one `Renderer`; 15 instruments. |
| Evidence pipeline | Monid adapter in `backend/evidence/monid.py` uses only verified free TinyFish endpoints (`/free/search`, `/free/fetch`), rechecks pricing before running, rejects unexpected costs, never falls back to paid endpoints. `source-discovery.ts` ranks sources, inspects tables, deduplicates candidates by data fingerprint, previews unmatched tables. |
| Honest UI | “AI-generated OpenUI report” vs “Default OpenUI layout” status; curated vs live vs saved labels; breakpoint badge only when a crossing exists; insight computed in code; “Previous report” warning while a new investigation is pending; review step before composing from search; receipts and costs disclosed. |

Root `README.md` has the full architecture table and evidence rules; `FRONTEND_DESIGN.md` has the frontend state/flow/component details.

---

## 5. Run it locally

Requirements: Python 3.11 with `uv`, Node 20+, and (for live evidence and AI composition) the keys below. The football report and saved examples work **without any key** — the OpenUI gateway falls back to a validated local layout and the status line says so.

```bash
# backend/.env      → MONID_API_KEY=...        (live Monid evidence only)
# frontend/.env     → THESYS_API_KEY=...       (OpenUI gateway composition)
# optionally: OPENUI_MODEL, OPENUI_BASE_URL, BACKEND_URL

./start-breakpoint.sh
# frontend: http://127.0.0.1:3000
# backend:  http://127.0.0.1:8000/docs
```

Or start manually:

```bash
cd backend  && uv sync --locked && uv run uvicorn api.main:app --reload --reload-dir evidence --reload-dir api --host 127.0.0.1
cd frontend && npm ci && npm run dev -- --hostname 127.0.0.1
```

Secrets stay server-side (`THESYS_API_KEY` is only read in the Next.js route handler; `MONID_API_KEY` only in the FastAPI backend). `.env*` files are git-ignored; only `.env.example` templates are committed. No key ever reaches the browser bundle.

---

## 6. Verification

| Check | Command | Last result |
| --- | --- | --- |
| Backend test suite | `cd backend && .venv/bin/python -m pytest -q` | **244 passed** (2026-12-18, incl. deterministic text-parser and catalogue-API tests) |
| TypeScript | `cd frontend && npx tsc --noEmit` | clean |
| ESLint (touched files) | `npx eslint src/app/Investigation.tsx …` (see README) | clean |
| Node test suites | `node scripts/test-football-math.mjs`, `test-investigation.mjs`, `test-source-discovery.mjs`, `test-plan-math.mjs`, `test-compose.mjs`, `test-sim.mjs` | all passed |
| Browser, football | Playwright: boot report, T40/42.5/50/55/60/64, adjustment as played/tie/equal, presets, zero network calls on slide, desktop + 390 px mobile, no console errors | passed |
| Production build | `next build` without env files; `next start` with `BREAKPOINT_PUBLIC_DEMO=1` behind a cloudflared quick tunnel (2026-12-18) | compiled and typechecked and now **running publicly**: `/`, `/investigate`, `/decision` and proxied `/api/backend/evidence/football` all return 200 through the tunnel. Production-mode Chromium smoke on the production binary (2026-12-18): Start hero/cards/trust row, football boot → verdict → 38.7% tie chip → weight-flip (−4.0) → no-tie at 42.5 → T=60 banner, **live subscription review gate** (3 terms $3.99 / $7.99 / $19.99, official Nintendo source at review), ownership redirect → decision form, scope guard (zero Monid search calls), saved baseball 8.78% flip, mobile no-overflow — all pass, 0 page errors. Keyless behaviour verified alongside: with the Monid key absent the app renders the explicit state “Set MONID_API_KEY on the backend. Previous report retained.” with no uncaught errors; no key names or values in `.next/static` |
| Browser, live flows | Playwright: subscription preset (6 mo → $15.98, switch at 8 mo), airline preset (flip at 26.55%), saved baseball reset (8.78%), Monid Nintendo query deduped to 1 candidate → plan report, generic HTML-table URL → no compatible data with first rows preview and previous report retained | passed |

The football pack rebuild is reproducible via `backend/scripts/build_football_data.py` (about 1.1 GB of raw JSON downloaded to a cache directory outside the pack; not committed).

---

## 7. Honest limitations

- The football pack covers **one season (2015/16) of one league** and is **descriptive, not causal**.
- **Completed-pass share is a proxy for possession**, not time of possession. The UI and provenance panel say so.
- Opponent tiers come from the **final league table**, which is season-long and partly reflects the same matches; venue, red cards, game state and score effects are not adjusted. No confidence intervals are computed or shown.
- Tier-adjusted rates at a cutoff require every tier cell to be non-empty; the supplied 40–64% grid satisfies this at every 0.5 pp step, and the backend rejects grids that do not.
- Live Monid flows depend on third-party pages and free endpoints. Extraction supports specific table shapes: explicit USD subscription tables and segment-level rate tables (`count / total` or `wins` columns). Any other table shape is shown for inspection only, never turned into a number.
- Subscription math assumes unchanged prices, continuous access, one membership tier, repeat purchases, and excludes taxes, promotions and auto-renewal.
- The evidence routes are unauthenticated development endpoints. Add authentication and rate limits before exposing the backend directly to the public.

---

## 8. Submission checklist

- [x] Application runs from a clean checkout with documented env files.
- [x] No secrets committed; `.env*` ignored; `.env.example` templates contain no real keys.
- [x] OpenUI composition path works with the gateway key, and a validated local OpenUI fallback keeps the demo usable without it.
- [x] Slider interactions perform zero network calls (verified in Chromium).
- [x] Evidence attribution, pinned commit, definitions and limits visible in the UI.
- [x] Backend tests, frontend tests, typecheck, lint and Playwright flows pass on the final working tree.
- [x] Staged, committed and **pushed** to `breakpoint/claim-investigation` (4 commits: scenario map, auto-detect routing + multi-market plans + scope guard, 64 s demo video, deployment docs; origin ref verified after push). A small follow-up docs commit recording the live-Monid verification is local and rides the same one-line push.
- [x] Deployed for judging: production build behind a cloudflared quick tunnel with `BREAKPOINT_PUBLIC_DEMO=1`, in-memory quotas, 16 KB body cap, free Monid endpoints only, paid shopping disarmed; live URL smoke-tested (all pages 200, production Chromium smoke passing). Add auth/CDN-level rate limits before any deployment beyond this single-instance demo.
- [x] 64-second demo video recorded from the final build and committed at `docs/demo.mp4`; re-upload it to YouTube (unlisted) or Loom and paste the link into the form. Shot list in §3.
- [ ] Add the repository link, live demo URL, video link and team details in the hackathon entry; tick **Best Use of Monid**.
- [ ] Post on X or LinkedIn tagging `@openuidev`/OpenUI with the build link (draft in handoff).
- [ ] Keep the Mac awake and the tunnel process alive until voting closes (Dec 21, 11:59 PM PT).
- [x] Pre-existing deliverables decided: `/lab` remains published as a separate link; `public/preview.html`/`public/breakpoint.html` are untracked scratch and are **not** part of the submission snapshot.

---

## 9. Likely judge questions

**Is the LLM calculating anything?** No. The gateway receives no evidence rows or statistics and returns only a layout program. Every number comes from Python `Fraction`/integer math (backend) or pure lookup/blend/DP functions (browser), all unit-tested.

**What happens if the LLM outputs nonsense?** `validReport()` rejects it; the app keeps the kind's validated fallback program and labels the report “Default OpenUI layout”. The UI remains fully interactive.

**Why three report kinds?** They demonstrate that OpenUI composition adapts to the evidence shape: a weighting sensitivity study for rate comparisons, a horizon optimizer for subscription prices, and a cutoff/tier workbench for match-level football data. Same architecture, same deterministic guarantees.

**Is the football finding real?** It is a real, reproducible descriptive pattern in the pinned StatsBomb open data. The product deliberately does not call it causal; the confounder (opponent strength) is surfaced and adjustable precisely so users can see how fragile the raw comparison is.

**Where does the data come from?** Curated open data from StatsBomb (`hudl/open-data`, pinned commit), and live pages retrieved via Monid’s free TinyFish endpoints with receipts. No synthetic or invented values.

## Recommended revised flagship demo

Lead with **Subscription costs / live search**, not the curated football dataset.
The last live test found the official Nintendo support table, checked three of
eight search results, and showed the exact original extracted prices before the
user confirmed the data. Both Monid runs reported USD 0.00. OpenUI then generated
a validated report containing duration, plan prices, cost curve, price stress
test, budget planner, schedule and evidence audit.

1. Ask when the annual Nintendo Switch Online plan becomes cheaper (US).
2. Watch Monid discover and inspect sources; select the official source.
3. At six months, $15.98 (two quarterly purchases). Click the 8-month breakpoint:
   $19.99 annual, with four unused prepaid months.
4. Return to six months, test the hypothetical annual price at $15.97 and $15.98
   (the latter ties the shorter-term schedule). Source prices remain unchanged.
5. Set a $20 budget, see 12 months of access, and apply the duration.
6. Expand the generated evidence audit and show tool candidates, inspected
   zero pricing, real run IDs, source results and total cost.
7. Save the investigation, switch examples and reopen it without new calls.
8. Finish with a football case to demonstrate the same principle through a
   different interactive interface (descriptive reweighting, not causation).

Use the live flow for the video; a saved investigation is an explicitly labelled
backup, not a pretend live call. Select Application and Best Use of Monid on the
entry. Deployment and the public submission/social post are separate steps.

**Verified second live archetype:** the airline case used Monid to retrieve a
published historical table from the IDS 702 course material. The generated
OpenUI screen included a rate verdict, weighting control and exposure mix
instead of the subscription planner. America West (AW) led in pooled results
(89.107% vs 86.728%); equally weighting the five cities reversed the ranking
(Alaska Airlines AA 88.813%, AW 82.231%). Tie at 26.55% of the adjustment.
This is a historical descriptive case, not a claim about current carriers.


## Purchase-vs-pay-per-use: verified third live report archetype

The separate `/decision` screen uses free Monid discovery and page text fetching followed by human confirmation and a distinct OpenUI Decision program. Avoid presenting extracted page prices as current checkout prices. In the browser rehearsal, a retailer page mentioned a historical $54.99 Moka pot price; using this as a hypothetical upfront price, with $4 per outside coffee, $0.75 per home coffee, no monthly maintenance, and six months of use, the report flipped between 3 uses/month (buying costs $3.51 less) and 2 uses/month (pay-per-use costs $15.99 less). Both TinyFish receipts reported $0.00 and the gateway generated a valid OpenUI decision. Historical and unrelated prices are now explicitly differentiated/filtered; the user can also enter their own assumption. The paid LiteScrape experiment is disarmed after unverified billing telemetry and is not part of the submission claim.

For the Monid award, lead with the verified subscription demo, then show purchase-vs-pay-per-use as a second everyday decision interface, then (if time) the football reversal. Do not claim the paid provider has been successfully integrated live. No second paid run was performed.

Latest regression verification: 151 backend tests passed, including the new historical-price and paid-mode safety tests. All seven frontend Node test suites passed, including 4,356 ownership scenarios, plus TypeScript and touched-file ESLint. Latest production build and public deploy remain unverified.


## Submission opening (latest build)

Begin on the new homepage: "Don't just get an answer. Find what changes it." Drag or click the illustrative coffee example from 3 uses/month to 2 and show the decision reverse without an API call. Explicitly call this an illustrative scenario. Then click **Monthly or yearly?** and show a live Monid source review, not an old football report. Confirm the source and show the AI-generated OpenUI report flip to annual at the 8-month breakpoint. In the latest browser rehearsal both Monid receipts reported USD 0.00, and the source review returned the official Nintendo pricing table. End by showing the evidence audit and a different question-specific interface.

Latest automated checks: 153 backend tests, eight frontend suites, TypeScript and touched-file ESLint passed. The public demo mode now restricts backend routes/paid shopping and imposes process-local API quotas. Configure an external reverse proxy and provider budgets before publishing.

---

## 10. Source catalogue — added 2026-12-18 (local, not pushed)

The homepage is now "ask any question → a source answers" instead of a fixed set of topic chips. Same principle, any dataset.

- **`backend/sources/`** — a registry of four free, no-key sources (Frankfurter FX, Open-Meteo weather, Wikipedia pageviews, and the pinned StatsBomb 2015/16 pack as entry #1). Stdlib-urllib fetchers, `build_grid` (49-point threshold grid, exact `Fraction` math, honest 422 messages), `headline`, sufficiency checks, deterministic fast-path selection with LLM fallback.
- **`/source?ds=…`** — the generic threshold workbench: the same cutoff-slider semantics as the football deep bench (the server computed all 49 points; the browser only looks up and blends), flip-point marker, Wilson intervals, five honest verdicts (supported / weaker / disappears / reverses / insufficient), provenance card, sufficiency banner. Football opens the full `/investigate` workbench from here.
- **`/text`** — bring your own table. Clean comma/tab/semicolon tables are read by a deterministic parser **with no model call and no key**; every conversion is shown before confirmation; the user then picks threshold/group/0-1-outcome columns. Messier text still routes to the LLM when configured; otherwise an honest 502 ("clean tables read without it"). `POST /datasets/from-text` unchanged for the lab.
- **Keyless public demo works end to end:** `GET /catalogue`, `catalogue/suggest` (degrades to `matched:"none"` + fallbacks), `catalogue/fetch` (football: 760 rows, 49 grid points), `catalogue/analyze` (incl. group and outcome grids), `GET /datasets/{id}` CSV, pasted CSV → grid — all verified against a keyless `BREAKPOINT_PUBLIC_DEMO=1` instance (11/11 curl checks, 2026-12-18). New POSTs share the existing 80/hour public quota.
- **Status:** pushed. `main` and `breakpoint/claim-investigation` both at **`57f1b29`** (plus this docs-note commit): fast-forward `29de32d → 21b7e2c`, then the test-environment fix, per explicit word (2026-12-18), recorded in `breakpoint-ops` messages 005 and 008–009. Frontend `tsc` clean, `next build` green with `/source` and `/text` in the route table. **Public redeploy at the go/no-go, Sat Dec 20 noon — fallback is the already-verified public build.**

### Local catalogue hardening (not yet deployed)

- The catalogue threshold slider selects one actual server-computed sample; no interpolated row counts or confidence intervals. A strict observed lead reversal is reported as a bracket between sampled cutoffs, and the chart marker is illustrative. The normalized crossing coordinate now includes the correct segment offset (pinned football: 56.0–56.5% raw-pass-share bracket).
- The /source report renders typed OpenUI SourceReport, Answer, Cutoff and optional Groups instruments. Composition receives only question/column metadata, never dataset rows or computed values; unavailable or invalid generation falls back to a validated local program. The source controls share client state and select calculated points without round trips.
- Follow-up measure/category changes calculate a grid on the existing stored dataset; they make no provider or LLM calls, and retain the previous answer on errors.
- The start page makes live Monid workflows discoverable before the source catalogue, routes high-confidence subscription/ownership prompts directly, and avoids treating unrelated sports or platform views as matching pinned data. Free-only provider policy is unchanged.
- Local regression checks: 252 backend tests, frontend script suites and TypeScript passed. The public demo and its video have not been changed by this pass. Re-run production-build and browser smoke before redeployment.

### Isolated judge-preview checks (December 18)

The production preview launcher (preview-breakpoint.sh --live) uses the committed HEAD, separate temporary storage, backend port 8010 and frontend port 3100. It never replaces the existing public server, database, or tunnel. Without --live it is keyless; with --live it uses existing configured credentials without printing them and keeps the public-demo paid-route guard enabled. Ctrl-C stops the isolated processes and removes their temporary copy.

Observed on isolated production revision 90e0f0e: the homepage exposed both live workflows but the catalogue HTTP client attempted to read the response twice. The Nintendo investigation returned seven real results, inspected three pages, showed the official US individual membership prices (1/3/12 months), and recorded two Monid run receipts at USD 0.00. At 6 months, the cheapest schedule was 2 quarterly purchases ($15.98); at 8 months, selecting the crossover updated the report to one annual term ($19.99). The gateway-generated layout was rejected by validation and the default OpenUI report rendered. This is evidence of real Monid execution and working deterministic interactions, not evidence of successful AI layout generation.

Follow-up changes fix the single-use HTTP response body, test success and error paths with real Response objects, limit each report's generation schema to its own instruments, compact the query composer once a report is present, and add routing/measure-selection regressions. These changes require a fresh isolated production build and browser check before redeployment.
