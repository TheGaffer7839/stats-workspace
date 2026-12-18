# Breakpoint — submission notes

**OpenUI “Burn the Chat” hackathon · Application track**

> **Under what conditions does a claim stop being true?**

Breakpoint is an adversarial statistical workbench. Ask a comparison question; it retrieves real evidence, calculates every number deterministically, and uses OpenUI to compose an interactive report where the assumptions are sliders. Move a slider and the conclusion updates in the browser — no chat turn, no LLM call, no model-written numbers.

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

1. **Homepage boots the football report** — header *“Curated open data · StatsBomb Open Data · Premier League 2015/16 · 380 matches”*, breakpoint badge **“Tier adjustment flips it at 38.7%”**, verdict **“More possession, more wins”**: 37.2% (142/382) vs 34.7% (131/378), gap **+2.5 pp**. Point out the insight strip: as played more possession leads by 2.5 pp; weight opponent tiers equally and less possession leads by 4.0 pp.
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
| Backend test suite | `cd backend && .venv/bin/python -m pytest -q` | **146 passed** |
| TypeScript | `cd frontend && npx tsc --noEmit` | clean |
| ESLint (touched files) | `npx eslint src/app/Investigation.tsx …` (see README) | clean |
| Node test suites | `node scripts/test-football-math.mjs`, `test-investigation.mjs`, `test-source-discovery.mjs`, `test-plan-math.mjs`, `test-compose.mjs`, `test-sim.mjs` | all passed |
| Browser, football | Playwright: boot report, T40/42.5/50/55/60/64, adjustment as played/tie/equal, presets, zero network calls on slide, desktop + 390 px mobile, no console errors | passed |
| Production build | `next build` in a clean copy without env files; `next start` on an alternate port | compiled and typechecked; `/` and proxied `/api/backend/evidence/football` return 200; with no gateway key the app shows **Default OpenUI layout · Gateway unavailable** and all five instruments remain interactive with zero API calls; no key names or values in `.next/static` |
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
- [ ] Stage and commit the working tree on the submission branch; push to the public repository.
- [ ] Add the repository/demo link and team details in the hackathon submission form.
- [ ] If deploying: set `THESYS_API_KEY`, `MONID_API_KEY` and `BACKEND_URL` in the hosting environment, add auth/rate limits to the evidence routes, and smoke-test live flows from the deployed URL.
- [ ] Record the short demo video (use §3 as the shot list; under 3 minutes).
- [ ] Decide whether the pre-existing uncommitted deliverables (`/lab` updates, `demo/`, `public/breakpoint.html`, `public/preview.html`) are included in the submission snapshot or kept as-is.

---

## 9. Likely judge questions

**Is the LLM calculating anything?** No. The gateway receives no evidence rows or statistics and returns only a layout program. Every number comes from Python `Fraction`/integer math (backend) or pure lookup/blend/DP functions (browser), all unit-tested.

**What happens if the LLM outputs nonsense?** `validReport()` rejects it; the app keeps the kind's validated fallback program and labels the report “Default OpenUI layout”. The UI remains fully interactive.

**Why three report kinds?** They demonstrate that OpenUI composition adapts to the evidence shape: a weighting sensitivity study for rate comparisons, a horizon optimizer for subscription prices, and a cutoff/tier workbench for match-level football data. Same architecture, same deterministic guarantees.

**Is the football finding real?** It is a real, reproducible descriptive pattern in the pinned StatsBomb open data. The product deliberately does not call it causal; the confounder (opponent strength) is surfaced and adjustable precisely so users can see how fragile the raw comparison is.

**Where does the data come from?** Curated open data from StatsBomb (`hudl/open-data`, pinned commit), and live pages retrieved via Monid’s free TinyFish endpoints with receipts. No synthetic or invented values.
