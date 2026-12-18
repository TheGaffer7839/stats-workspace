# Charts on Start

Read the plain answer first. A soft indigo panel pairs one number with a visual. Labels and units stay visible without hovering. The highlighted mark matches the claim. Motion settles once and respects reduced motion.

| Question | Quick view and highlight | Beside it | Go deeper in place | Next exploration |
|---|---|---|---|---|
| Single figure | A labelled figure card. No invented baseline or history. | The scoped value, unit and period | Check the observation and source fields | Ask for a time window or compare a peer |
| Over time | Line with the last point emphasized | Latest level and first-to-last change | Inspect the dates and range, then read individual observations | Open the full series or ask for a different window |
| Ranking or categories | Ordered horizontal bars, anchored at zero, leading ties in indigo | Leader and reported value | Compare the extremes, then inspect the ranked rows | Ask for a narrower scope or open the full table |
| Two things | Head-to-head bars for comparable positive values, signed bars for negatives | Absolute gap in the source unit | Compare each value and check the two source rows | Ask for a different measure or time |
| Relationship | Scatter of complete pairs with a fitted line, no causal claim | Pearson r and number of pairs | Inspect Spearman rank correlation, exclusions and paired rows | Ask about another pair or change the scope |
| Distribution | Equal-width histogram with the median bin highlighted | Median and valid sample size | Inspect quartiles and range, then open underlying rows | Compare another group or period |
| User numbers | Step sequence highlighting the result, or costs immediately before and after crossover | Computed result or first cheaper use | Trace each operation and input | Ask a what-if with changed assumptions |

## Evidence and interaction

- The client draws geometry. Python selects rows, orders categories, computes the statistics, histogram bins and fitted endpoints, and returns the evidence used. No generated code or model-provided chart values.
- Use the existing per-shape view payloads from 838ef9d and renderers from 58cbd86 for time and head-to-head. Keep charts local to the answer so expanding a detail never searches again.
- A new question uses the same brain. Show a source and any exclusions. A second measure must match the same observation. Join country indicators on country code and reporting year. Reject constant columns, missing pairs and unverified data. Never use a quoted passage as a statistical sample.
- Definitions and clarifications stay text only. A comparison without suitable data explains what is missing.

## Ten questions selected before prototyping

1. What was the population of Paraguay in 2023?
2. How did the Swiss franc change against the Canadian dollar over the last 30 days?
3. Which countries had the highest life expectancy in 2022?
4. Compare the 2023 GDP per capita of Portugal and Croatia.
5. Across countries in 2022, was internet use related to urban population share?
6. How was life expectancy distributed across countries in 2023?
7. A coworking pass costs $52 to join plus $8 per visit, or $15 per visit without joining. When is joining cheaper?
8. What percentage of 320 parcels arrived late if 28 were delayed?
9. Do warmer days tend to have more rainfall in Lisbon in April 2025?
10. Which countries had the lowest inflation in 2023?

## Browser check

All ten questions rendered the intended family in Chromium through Start on port 3200, with FastAPI on port 8200. On every card I opened the statistics or calculation panel and the evidence rows. Neither action sent a new brain request. The run used a single-worker Next development build. The table lists screenshot stems in `/opt/stats-workspace/.e2e/charts-shots/`. Each has a `.png` and a `-deeper.png` version.

| Screenshot stem | Result checked |
|---|---|
| 01-paraguay | Single figure, 6,844,146 people in 2023 |
| 02-currency | Line through 23 observations, 1.6975 to 1.6629 CAD per CHF |
| 03-life-expectancy | Ranked bars, Monaco led 217 rows |
| 04-income | Head-to-head, Portugal higher by 4,047.11 current USD |
| 05-internet | Scatter, 182 matched country rows and Pearson r +0.698 |
| 06-distribution | Histogram, 217 observations and median 74.552 years |
| 07-coworking | Crossover, joining first costs less at 8 visits |
| 08-parcels | Calculation trace, 8.75% |
| 09-weather | Scatter, 30 paired days and Pearson r −0.326 |
| 10-inflation | Signed bars, Afghanistan lowest among 177 reporting rows |

I independently recomputed both correlations with Python's statistics.correlation on the evidence rows delivered to the browser. The headline values matched. The live test covers these examples only. Relationships and distributions need a matching catalogue source, with cross-table pairing currently limited to World Bank indicators. The prototype does not infer a relationship from unrelated web snippets.
