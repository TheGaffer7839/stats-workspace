# Round 5: real comparisons, labelled numbers, Run the numbers as pictures (Claude Code)

Read `PRODUCT_RULES.md` (ops repo) first, especially rule 6 (Python computes every number; a model never invents one) and rule 11 (as pictorial as possible). The dig is frozen: don't change what it searches, fetches or concludes. You may change `backend/breakpoint/` (Breakpoint's own analysis), the frontend, and the answer-layout prompt.

Base: **main (65f9320)**. Branch: `ui/compare`. Small commits. Never show post text or usernames.

The owner tested fresh questions on the preview. These are the problems found, described as mechanisms. Fix them for every question of that kind, not for one example.

## 1. "A vs B" questions get a real comparison
When a question compares two (or a few) named things across several measures, the answer today shows one column of mixed numbers (energy and protein in one bar chart), and Run the numbers only offers a thin "compare by thing".
- **Build a matched table.** One row per measure, a column per thing, each value with its unit. Build it from what the answer already carries: its data rows, and the figures in its findings. Only use numbers that appear in that answer's data or source sentences. If a model helps assign measure/side/unit labels to existing numbers, it may only label them: every number must be checked to appear in the source text, and anything that fails is dropped.
- **Add a `paired` kind to `breakpoint.py`** for this table:
  - the % gap per measure
  - who wins each measure, with a sign test
  - a Wilcoxon signed-rank on log ratios, so units never mix
  - a fair-basis view (per the same amount, per energy, per cost) when the data has that basis

  Same sufficiency tiers as the other kinds.
- **Show it:** a mirrored (butterfly) chart, A on one side and B on the other, one row per measure, units never mixed on one axis. Plus a scoreboard ("A leads on n, B on m").

## 2. Numbers on finding cards must be labelled
Finding cards show a big number with unlabelled small numbers next to it (e.g. three bare figures). A number may be shown big only with its measure, unit and side (or, for a ratio, its type and what 1 means). If it can't be labelled reliably, it stays inside the sentence and the card leads with the sentence. Use the same labelling as in item 1.

## 3. Ratio strip: like with like only
The ratio strip currently puts unrelated ratios (different studies, different measures) on one axis. Group only ratios of the same type and the same outcome, label the type ("risk ratio, 1 = no difference"), and drop the strip when fewer than 2 comparable ratios exist.

## 4. Headline stat
The chart's "Highest" figure can join units into nonsense ("277.0 g protein; kcal"). It shows one value with its own unit, or nothing.

## 5. Run the numbers becomes pictures
Results are still a stack of monospace text lines. Each kind returns a visual first:
- **change/trend:** a small line with the start and end marked, the trend line, and the growth rate as a figure
- **breakpoint:** the split marked on the line, with before/after levels
- **groups:** dots per group with their intervals
- **relationship:** a scatter with its line
- **split/share:** a stacked bar with its interval
- **shape:** a histogram
- **paired:** the butterfly chart

The sentence stays. The step-by-step maths moves behind "Show the working".

## 6. Rounded numbers break the maths
In a price series, Run the numbers worked on whole numbers (1, 2, and an index of 100/400/200), so a price in dollars and cents was treated as rounded. Find where the decimals are lost: in the data the answer carries, in the table handed to `/run`, or inside `breakpoint.py`. If it's on our side, fix it so every kind uses the full values. If the dig itself sends rounded values, don't change the dig. Report it, and have Breakpoint mark those results as "rounded data".

## 7. Dev warning
`QuickChart.tsx` `Plot`: give the list items unique keys.

## Checks
- Lint, build, all `frontend/scripts/`, and `backend/breakpoint` tests (add tests for `paired`, the labelling guard, and decimals surviving).
- Preview (`.wt-ui` synced), both themes, desktop and mobile. Use fresh questions of your own: at least two "A vs B across several measures" in different areas, one price or other decimal series over time, and one that returns findings from articles. Open Run the numbers on each.
- Screenshots in `/opt/stats-workspace/.e2e/presentation/round5/`.

## Then
Merge to main and push once the checks pass. **No public deploy.** The owner gives that go. Report as the next ops message, short: commits, each item done or not, and the main SHA.
