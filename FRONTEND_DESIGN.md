# Frontend design — AI Statistical Research Workspace

Design spec for the frontend builder. Source of truth for data shapes: PRD v0.2, section 6.1 (`Result`). Stack: Next.js + React + TypeScript + OpenUI + Plotly.js.

**In one line:** a dark "lab instrument" workspace. The AI assembles cards ("instruments") on a canvas. Every number comes from the backend `Result`. An always-visible integrity rail shows the honesty layer: tests counted, p-values adjusted, assumptions with three states.

---

## 1. Visual direction: "Instrument Lab"

Picture a scientific instrument panel crossed with Linear and Bloomberg: dark, precise, monospaced numbers, one acid accent colour, glowing data. It should look like a tool that measures things, not a SaaS dashboard.

**Why this direction:** statistics is about measurement and uncertainty. An instrument look makes CIs, test counters and provenance feel like part of the product rather than footnotes. It is also cheap to build: one dark theme, two fonts, borders instead of shadows, and no illustrations.

### Palette (dark only; skip light mode for the hackathon)

| Token | Hex | Use |
|---|---|---|
| `bg-0` | `#07090C` | canvas (with a faint dot grid, `#151B23`, 24px) |
| `bg-1` | `#0D1117` | cards |
| `bg-2` | `#141A22` | raised: inputs, chips, hover |
| `line` | `#1F2833` | 1px borders, axes, gridlines |
| `text-hi` | `#E6EDF3` | primary text, numbers |
| `text-mid` | `#8B98A8` | labels |
| `text-lo` | `#55606E` | meta, ids, tags |
| `accent` | `#D4FF3A` | **AI / interactive only**: focus, primary button, AI-proposed items, slider thumbs |
| `run-a` | `#2DD4BF` | baseline run / group 1 |
| `run-b` | `#A78BFA` | revised run / group 2 |
| `ok` | `#4ADE80` | assumption passed |
| `warn` | `#FBBF24` | warning status, failed non-blocking assumption |
| `fail` | `#FB7185` | blocked / error |
| `unknown` | `#94A3B8` | `passed: null`, always drawn with a **dashed** outline and `?` |

Rules: lime means "you can touch this" or "the AI proposed this", and is never used for data. Teal and violet are reserved for run A and run B everywhere (charts, chips, diff table), so the comparison reads instantly. Status colours always come with a glyph (✓ ✕ ! ?), never colour alone.

### Type

- **Geist Sans** for UI and prose; **Geist Mono** for every number, parameter, id, p-value and component tag. Both fonts ship in the `geist` npm package and work with zero setup in Next.js.
- Numbers use `font-variant-numeric: tabular-nums`, so digits do not jitter when they roll.
- Scale: 12px meta, 13px chrome, 15px body/TL;DR, 28px/600/-0.02em for the TL;DR headline and the hero numbers.

### Density

Medium-high. Cards have 16px padding, 12px gaps and a 10px radius. Each card shows a mono **component tag** in its top-left corner, e.g. `compare.groups · r_7f3a`. This makes the generative composition visible: it reads like the machine labelling its own instruments, which looks techy at no cost.

### Motion (four motions only; respect `prefers-reduced-motion`)

1. **Assemble:** when OpenUI composes a layout, cards appear as skeletons with a 600ms scanline sweep, then fade and rise 8px into place, staggered by 60ms.
2. **Number roll:** on recompute, changed numbers count from the old value to the new one over 400ms. Unchanged numbers do not move.
3. **Ghost of the previous run:** after a rerun, the parent run's points and CI stay on the chart as a 25%-opacity outline. This is the product's signature visual, because it directly shows "how the result behaves as inputs change". It is cheap: one extra Plotly trace built from `parent_id`.
4. **Counter tick:** when the session test count goes up, the counter flips like an odometer, and the adjusted p-values that changed flash `warn` once.

Use Framer Motion for card assembly and CSS transitions for everything else. Plotly charts use `transition: {duration: 300}` on `react`.

### Plotly theme (do this on day 1)

One `plotlyTheme.ts` covering: transparent paper/plot background, `line` gridlines at 0.5 opacity, Geist Mono 11px ticks, no modebar (`displayModeBar: false`), no Plotly legend (legends are drawn in React as chips), and the teal/violet colourway. Default Plotly is what makes these tools look bland, so this single file does most of the visual work.

---

## 2. Workspace layout

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ◆ session: student-scores.csv · 2 runs · 2 tests                [Export] [⌘K] │
├──────────────┬───────────────────────────────────────────────┬────────────────┤
│ SESSION RAIL │ CANVAS (OpenUI composes cards here)           │ INTEGRITY RAIL │
│              │                                               │                │
│ ● r_7f3a     │ ┌ TL;DR ─────────────────────────────────────┐│ TESTS IN       │
│ │ Welch t    │ │ Afternoon +3.0 pts, but CI crosses 0       ││ SESSION   [2]  │
│ └● r_91c0    │ └────────────────────────────────────────────┘│ family F1 · BH │
│   cohort=25  │ ┌ compare.groups ──────┐ ┌ params ───────────┐│ raw → adj p    │
│              │ │ strip plot + ghost   │ │ cohort  [2025 ▾]  ││                │
│ ○ r_c2e1     │ │ CI ruler             │ │ alt     [two-sided]││ ASSUMPTIONS    │
│   sigmoid    │ └──────────────────────┘ └───────────────────┘│ ✓ ! ? chips    │
│              │ ┌ run.compare  A | B | Δ ─────────────────────┐│ DATA ISSUES    │
│ [+ compare]  │ └────────────────────────────────────────────┘│ PROVENANCE ›   │
├──────────────┴───────────────────────────────────────────────┴────────────────┤
│ ✦ Ask or describe an investigation…                        [attach CSV] [↵]   │
└───────────────────────────────────────────────────────────────────────────────┘
```

- **Session rail (left, 220px):** every run as a node in a lineage list. Child runs are indented under their parent (`parent_id`). Click a run to view it; shift-click a second run to compare.
- **Canvas (centre, fluid):** a 12-column CSS grid. OpenUI decides which cards appear and how wide they are; the canvas only renders them.
- **Integrity rail (right, 300px):** always visible and never generated. It belongs to the session, not to a single run.
- **Command bar (bottom):** natural-language input. The `✦` glyph is lime, which marks it as the AI's entry point.

### The session, step by step (plain language)

1. **Upload + ask.** Drop a CSV into the command bar. A **Data preview** card shows the columns, their types, missing counts and the first rows. Type the question: "Do afternoon classes score differently from morning?"
2. **The AI proposes a design.** The AI does not run anything yet. A **Design confirmation** card (lime border = "AI proposal, waiting for you") says: *"I think each student appears in only one group (independent). I plan a Welch t-test comparing mean score by time of day."* It shows the group sizes and two buttons: **Confirm: different students** / **They're the same students (paired)**. Nothing inferential runs until the user clicks one. This gate maps to `design.confirmed`.
3. **Findings appear.** Python runs the test. The canvas assembles: a TL;DR card on top, then the comparison chart and the parameter controls. Every number on screen comes from the backend `Result`; the AI only writes the sentence and picks the layout.
4. **Tweak a parameter.** Change "cohort" in the params card. The frontend calls the backend directly (**no LLM call**), gets a child `Result`, and the same layout re-hydrates. Numbers roll and the old run stays as a ghost on the chart.
5. **Compare side by side.** Click **Pin & compare**. A Run comparison card shows A (teal) and B (violet): what changed in the inputs, n, estimate, CI, p and warnings, with Δ only where the two values are comparable.
6. **The test counter moves.** If the change counts as a new hypothesis, the integrity rail ticks from 1 to 2 tests, and both p-values now show raw and Bonferroni/BH-adjusted values. Plain-language note: *"You've run 2 tests on this data. The more you test, the more likely a fluke looks real, so we adjust the p-values."*
7. **Provenance.** Click **Provenance ›**. A drawer slides out with the dataset hash, library versions, code reference, parameters, seed and preprocessing. Its tagline reads: "anyone can rerun this exactly."

---

## 3. How OpenUI composes (not a fixed dashboard)

**The core rule: the LLM chooses *which* instruments and *how they are arranged*. It never supplies numbers.**

1. We register our component library with OpenUI. Each component has a name, a description the LLM reads, and a zod prop schema.
2. The backend returns a `Result` with `views: [{component, data_ref, emphasis}]`, which is the backend's suggestion of what can be shown.
3. The LLM (through OpenUI) emits a layout tree: which components, in what order and width, with which `emphasis` and which TL;DR wording. Props passed by the LLM are limited to **references and presentation**: `result_id`, `data_ref`, `emphasis`, `span`, `title`, and TL;DR text.
4. A **hydrator** wraps every component. It takes `result_id` + `data_ref`, looks up the actual `Result` from our store, and passes the real typed data into the component. If a reference does not resolve, the card renders an error state. It never renders invented values.
5. **Deterministic fallback:** if OpenUI generation fails or is slow (more than 4s), render `result.views` in order with default spans. The demo keeps working without the LLM. Build this first.
6. **Reruns from controls skip the LLM:** the cached layout tree is reused, and only `result_id` is swapped to the child run.

The difference between questions shows up in the layout itself. "Compare groups" yields TL;DR → `compare.groups` → params → integrity. "Explore a sigmoid" yields a single wide `math.function` with a slider bank and no integrity cards, because no test was run. Same library, different instrument.

```ts
// what OpenUI is allowed to emit (per card)
type CardSpec = {
  component: ComponentName;           // registered name, e.g. "compare.groups"
  result_id: string;
  data_ref?: string;                   // key into result.data / diagnostics
  emphasis?: "primary" | "secondary" | "detail";   // from views[].emphasis
  span?: 4 | 6 | 8 | 12;               // grid width
  title?: string;                      // short label only, no numbers
};
```

`emphasis` drives the visuals: `primary` = full width with hero numbers; `secondary` = half width; `detail` = collapsed into the technical tab of the Insight card.

---

## 4. Component catalogue

Notation: `R` = the `Result`. "From R" means the hydrator fills the prop; the LLM never does.

### A. System components (always present, not generated)

| Component | Purpose | Props (from R) |
|---|---|---|
| `CommandBar` | NL input and CSV attach | `onSubmit(text, file?)`, `pending` |
| `SessionRail` | run lineage, select/compare | `runs: {id, parent_id, method, status, label}[]` |
| `IntegrityRail` | session tests, family, adjusted p, live assumptions | see F below |
| `ProvenanceDrawer` | reproducibility | `R.provenance`, `R.data_issues` |

### B. Flow components (generated at specific moments)

**`data.preview`**: column table with types, missing %, and the first 8 rows.
Props: `R.data[data_ref]` (kind `table`), `R.data_issues.missing_by_column`, `n_input`.

**`design.confirm`**: the pre-inference gate.
Props: `R.design` (`sampling`, `unit`, `groups[{label,n}]`, `variables[{name,role}]`), `R.method`, `R.alternatives` (only `compatible_with_design: true` shown as options), `onConfirm(sampling)`.
Visual: lime dashed border while `design.confirmed === false`. It turns solid and collapses into a one-line chip once confirmed.

**`insight.card`**: the three-level wrapper. **Every investigation gets one.**
Tabs: **TL;DR** (one headline + one sentence, written by the LLM; numbers inside it are template slots filled from `R.stats`/`R.effect`, never typed by the LLM) · **Visual** (hosts the family component) · **Technical** (method, `R.test` block, assumptions table, formula, `R.params`, diagnostics).
Props: `result_id`, `headline_template`, `children`, `status` (`R.status`: success/warning/blocked/error tints the left edge).

**`params.panel`**: generated controls for reruns.
Props: `R.params` → one control per key where `editable: true`: number → slider (`min/max/step/unit`), `choices` → segmented control or select, boolean → toggle. Non-editable params are shown read-only and greyed.
Behaviour: debounce 250ms, then `POST /runs/{id}/rerun` with the changed params, which returns a child `Result`. A **Pin & compare** button sits on the panel.

### C. Visual families (the instruments)

Shared building block, used inside A–F: **`CIRuler`**. A horizontal line with a zero/null reference tick, the point estimate as a dot, and the CI as a thick bar, labelled `est [lo, hi] 95% (method)`. Ghost mode draws the parent run's ruler underneath. Props: `{value, ci: {lower, upper, level, method}, null_value?, unit?, ghost?}` taken from `R.effect` or a `R.stats` entry. If `ci` is absent, draw the dot only, with a "no CI for this method" note. Never fake an interval.

#### 1. `compare.groups`: group comparison
- **Purpose:** does an outcome differ between groups?
- **Methods:** Welch/Student t, paired t, Z-test, Mann–Whitney, Wilcoxon signed-rank, one-way ANOVA, Kruskal–Wallis.
- **Visual:** jittered strip plot + box per group (teal/violet; then a sequential palette if there are 3 or more groups). Paired data draws connecting lines between each unit's two points. Below the plot: a `CIRuler` for the difference (or eta² for ANOVA). Hero numbers: difference, p, n per group.
- **Props:** `data: R.data[data_ref]` (kind `groups`: `{label, values[]}[]` or a paired `{unit_id, a, b}[]`), `design.sampling`, `design.groups`, `effect: R.effect`, `test: R.test` (`statistic, df, p, p_adjusted?, alternative`), `stats`, `ghost?: parent R`.

#### 2. `relate.model`: relationship / model
- **Purpose:** how does Y move with X?
- **Methods:** Pearson, Spearman, Kendall, OLS, multiple regression, logistic regression.
- **Sub-views (selected by `data_ref` kind):** `scatter_fit` (points + fitted line + CI band from pointwise bands), `coef_forest` (one `CIRuler` per coefficient, as a forest plot), `corr_matrix` (heatmap with a diverging palette centred at 0), `residuals` (residual vs fitted, plus QQ from `R.diagnostics`).
- **Props:** `data[data_ref]` (kinds `xy`, `fit_band`, `coefficients[{term, est, ci, p}]`, `matrix{labels, values}`), `stats` (R², r, AIC…), `diagnostics[{kind, data_ref}]`, `params` (e.g. predictors, transform).

#### 3. `dist.shape`: distribution
- **Purpose:** what does this variable look like? Also hosts probability and simulation.
- **Methods:** descriptives (mean, median, mode, weighted/geometric/harmonic means, percentiles, var, sd), normality checks, probability distributions, Monte Carlo, bootstrap distributions.
- **Visual:** histogram + KDE line, with vertical markers for mean/median and percentile bands, plus an optional QQ inset. Descriptives appear as a tight mono stat grid beside the plot.
- **Props:** `data[data_ref]` (kind `histogram{bins, counts}` | `samples` | `pdf{x, y}`), `stats` (rendered as a stat grid; `value: null` shows "—" with its `note` as a tooltip), `params` (bins, distribution parameters, n_sims, seed).

#### 4. `cat.table`: categorical
- **Purpose:** are two categorical variables associated? What is P(A|B)?
- **Methods:** chi-square independence/goodness-of-fit, Fisher exact (if added), conditional probability.
- **Visual:** a contingency heatmap where each cell shows the observed count with the expected count in small text, coloured by standardized residual (diverging). The marginals are shown as bars on the edges.
- **Props:** `data[data_ref]` (kind `contingency{rows, cols, observed[][], expected?[][], residuals?[][]}`), `test`, `effect` (Cramér's V), `assumptions` (expected-count rule).

#### 5. `ts.series`: time series
- **Purpose:** how does a quantity evolve over time?
- **Methods:** rolling averages, trend, lag analysis, autocorrelation.
- **Visual:** a line chart with the raw series faint and the rolling/trend line bold, plus a range-selector brush that maps to the `window` params. The ACF is drawn as a separate stem plot with confidence bounds.
- **Props:** `data[data_ref]` (kind `series{t[], y[], y_smooth?[], band?}` | `acf{lag[], r[], bound}`), `params` (window, lag, time range: editable → slider/brush), `stats` (slope + CI).

#### 6. `struct.map`: structure / clustering
- **Purpose:** are there natural groups? Which dimensions matter?
- **Methods:** k-means, PCA (bootstrap fits better under `dist.shape`).
- **Visual:** a 2D scatter (PC1/PC2 or the raw features) coloured by cluster, with centroids drawn as large rings. Also a loadings biplot (PCA) and an elbow/silhouette mini-chart.
- **Props:** `data[data_ref]` (kinds `points{x, y, row_key, cluster}`, `centroids[]`, `sizes[]`, `loadings`), `stats` (inertia, silhouette), `params` (k, scaling, seed). **No test block, so the integrity rail shows "descriptive: not counted".** In a run comparison, cluster colours carry a "labels not comparable" badge unless the backend sends an alignment.

#### 7. `math.function`: function explorer (separate from data runs)
- **Purpose:** make applied maths explorable: sigmoid, log, exp, polynomial.
- **Visual:** one large plot of the curve, plus a slider per coefficient on the right with live mono readouts. Overlays mark key points (inflection, intercepts, asymptotes) when the backend supplies them. The previous curve stays as a ghost while dragging.
- **Props:** `R.params` (coefficients with `min/max/step`), `data[data_ref]` (kind `curve{x[], y[]}`, `markers?[{label, x, y}]`), `stats` (e.g. f(x₀), inflection x).
- **Behaviour:** values come from the backend (PRD rule). Call `POST /math/eval` throttled to about 80ms during the drag; this is fast on localhost. Commit a run to history **only on slider release**, so dragging does not flood the session rail. `design.sampling = not_applicable` and no integrity counters apply.

### D. Run comparison: `run.compare`
- **Purpose:** baseline vs revised, pinned side by side.
- **Layout:** two mini versions of the same family component (A teal, B violet) on top. Below them is a **diff table** with rows for changed params/filters, `n_used`, method, estimate, CI, p (raw/adj) and warnings, and columns A · B · Δ.
- **Rules:** Δ is shown only for metrics flagged as comparable (same method and same scale); otherwise the cell reads `non-comparable` in `text-lo`. Changed inputs are highlighted with a lime left tick. The table header shows both run ids and the lineage (`r_7f3a → r_91c0`).
- **Props:** `a: Result`, `b: Result`, `comparable: Record<metric, boolean>` (from backend if available, else computed by rule: same `method` and same `stats.name` + unit).

### E. Status and errors (shared across all cards)
- `status: warning` → amber left edge plus a warning list at the top of the card.
- `status: blocked` → the card body is replaced by the reason, plus the design-compatible `alternatives` as buttons. Nothing runs automatically.
- `error` → a red edge and the backend error message, verbatim and in mono.

### F. Integrity rail: `integrity.*` (the honesty layer, as a visible feature)
- **Test counter:** a big mono odometer showing `R.test.session_test_count`, labelled "inferential tests this session". Underneath: `family F1 · correction BH · rev 3`.
- **Family table:** one row per hypothesis: `hypothesis_id`, short label, raw p, adjusted p (Bonferroni and BH toggle), and a dot coloured by run. When `correction_revision` bumps, rows that changed flash once.
- **Assumptions:** chips with three states: `✓ ok` (passed true), `! warn` (passed false: hover shows `detail` + `consequence`), `? unknown` (passed null, dashed, hover shows why). A fixed caption under the chips reads: "A failed check never switches the method automatically." Compatible alternatives are offered as ghost buttons.
- **Data issues:** `n_input → n_used (n_dropped dropped, policy)` and a missing-by-column sparkbar.
- **Provenance ›:** opens `ProvenanceDrawer`.
- **Props:** the session store (all runs), the current `R.test`, `R.assumptions`, `R.alternatives` and `R.data_issues`.

---

## 5. MVP cut (60-second demo, PRD §9)

**Must exist (in demo order):**

| Demo beat | Components |
|---|---|
| 0–10s upload + ask + proposed test | `CommandBar`, `data.preview`, `design.confirm` (proposal state) |
| 10–22s confirm, generate comparison | `design.confirm` (confirmed), `insight.card` (TL;DR + Visual + Technical), `compare.groups` + `CIRuler` |
| 22–37s cohort filter, recompute, pin | `params.panel` (select control), ghost overlay, number roll, `run.compare` (diff table) |
| 37–47s counter, adjusted p, warnings, provenance | `IntegrityRail` (counter, family table, assumption chips incl. `?`), `ProvenanceDrawer` |
| 47–60s sigmoid explorer | `math.function` with 2–3 sliders |
| throughout | `SessionRail` (flat list with indentation is enough), deterministic layout fallback, Plotly theme |

That is 11 pieces, and 4 of them (rails, drawer, command bar) are mostly layout. Realistic for one dev in 3 days with AI tools.

**Stretch (in priority order):** `relate.model` (scatter_fit first) → `dist.shape` → `cat.table` → `ts.series` → `struct.map` → animated lineage tree graph → export (markdown/PDF of findings + methodology) → light theme.

**Suggested 3-day frontend order:**
- **Day 1:** tokens, fonts, Plotly theme, three-column shell, command bar. Build `compare.groups` + `CIRuler` + `insight.card` against a **fixture JSON** (the PRD 6.1.1 Welch case: diff 3.0, t 1.5667, df 6.9808, p 0.1613, CI [−1.5304, 7.5304]). The frontend is not blocked on the backend.
- **Day 2:** wire the real API; `data.preview`, `design.confirm`, `params.panel` → rerun → child result; ghost overlay; `run.compare`; integrity rail. Then the OpenUI layout on top, with the fallback already working.
- **Day 3:** `math.function`, provenance drawer, the four motions, polish, recording the demo. Do not start stretch work before the demo has been recorded once.

---

## 6. Guardrails for the builder

- No number is ever rendered from LLM output. If it isn't in `R`, it doesn't render.
- `null` renders as `—` with a reason tooltip, never as `0` or "passed".
- Show only statistics the method produces. If k-means has no p-value, the card has no p-value slot; do not show an empty one.
- Prefer one component with sub-views over a new component per test (PRD §5).
- Every card shows its mono component tag and run id, which serves as both debugging aid and visual identity.
- The visual mockup of the main screen (comparison state at about 25s into the demo) is linked in the hand-over note; it uses the PRD fixture numbers for run A and clearly labelled mock numbers for run B.
