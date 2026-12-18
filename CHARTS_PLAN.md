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

## Answer first

The calculator, decision, research and evidence paths finish before presentation. The chart helper receives the completed answer and any verified rows already in memory. It cannot ask the model for another reading or fetch more rows. A failure in chart preparation, JSON encoding or rendering leaves the original answer available. The browser checks below describe the earlier prototype. In particular, an input table cannot short-circuit calculation, and a relationship chart requires two identifiable measures in the same evidence.

## Evidence and interaction

- The client draws geometry. Python selects rows, orders categories, computes the statistics, histogram bins and fitted endpoints, and returns the evidence used. No generated code or model-provided chart values.
- Use the existing per-shape view payloads from 838ef9d and renderers from 58cbd86 for time and head-to-head. Keep charts local to the answer so expanding a detail never searches again.
- A new question uses the same brain. Show a source and any exclusions. A second measure must match the same observation. Use only pairs already present in the evidence. Reject constant columns, missing pairs and unverified data. Never use a quoted passage as a statistical sample.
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

## Python chart recommendations

Start asks Python for one recommended display, a one-line reason and the valid alternatives. Changing the menu redraws the same evidence locally. The headline, statistics and rows stay put. A qualitative answer or an unverified snippet stays text-only. A lone observation has no artificial comparison.

| Evidence and intent | First display | Other ways to inspect it |
|---|---|---|
| Nonnegative named shares of one whole, summing to 100% within floating-point tolerance | Donut. For more than six positive shares, show the largest five and combine the rest as Other. | Bars and dots expose individual categories, including those grouped in Other. |
| Partial shares, independent rates, categories or a ranking | Sorted bars, starting with the requested extreme. Never rescale incomplete shares to 100%. | Dot plot. The table retains all ranks beyond the six previewed. |
| Two comparable entities | Paired bars | Sorted bars or dots |
| One dated series | Line | Chronological bars through 31 periods, area for nonnegative values |
| Two series over time, or three or more | Shared lines for two, small multiples for three or more. Panels share a scale. | Switch between shared lines and panels. |
| Composition over time | Stack nonnegative components. Percentage rows must each total 100%. | Separate panels or lines. Incomplete percentage mixes use unstacked trends. |
| Two quantitative measures on the same observations | Scatter with least-squares fit and Pearson r | Hide the fit to inspect raw pairs. |
| Spread | Histogram, or a box plot when the user asks for quartiles or median | Switch between bins and min, quartiles, median and max for varying data. |
| Geographic pattern | Map when unique ISO3 codes match at least eight countries and 75% of rows, with at least three distinct values. Otherwise use bars. Explicit rankings prefer bars. | Shading shows fifths by rank. Gray means no matched value. Coverage is printed and all rows stay inspectable. |
| Single measurement or one arithmetic step | Big number with source fields or calculation detail | Longer calculations default to steps and offer a number view. |

The bundled outlines in `backend/brain/world.json` are rounded equirectangular SVG paths from [Natural Earth 1:110m admin-0 countries](https://github.com/nvkelso/natural-earth-vector/blob/master/geojson/ne_110m_admin_0_countries.geojson), public domain. Unmatched territories are never assigned another country's data.

When the calculator has answered and supplied a table, a last-resort display can read the question's labeled rows. For that format, put a question mark before the header and separate rows with semicolons or newlines. Use commas or tabs between columns. The first column identifies observations or periods. Supply comparable series in the same unit. Short lists of labeled percentages are supported too. This parser works within Start's existing 400-character limit.

### Recommender browser checks

The following ten Start questions used the isolated ports 3200 and 8200. Screenshots in `/opt/stats-workspace/.e2e/charts-shots/` start with the listed stem. Additional files append the selected chart name. All 15 switches and ten row checks ran without another brain call.

| Stem | Question |
|---|---|
| rec-01-donut | What is the breakdown of our event budget? Venue 33%, catering 24%, audio 16%, staff 11%, security 8%, printing 5%, travel 3% |
| rec-02-bars | How do these response shares compare? Email 41%, phone 25%, chat 19% |
| rec-03-line | How did the euro change against the Japanese yen over the last 20 days? |
| rec-04-multiples | How did monthly orders change by channel? Month,Web,Shop,App,Partner; Jan,42,32,10,18; Feb,51,28,16,21; Mar,49,35,22,17; Apr,66,39,31,25 |
| rec-05-stacked | How did our revenue mix shift by year? Year,Service,Product,Training; 2022,30%,60%,10%; 2023,40%,45%,15%; 2024,45%,34%,21% |
| rec-06-pair | Compare the population of Greece and Sweden in 2022. |
| rec-07-scatter | Across countries in 2021, was life expectancy related to internet use? |
| rec-08-histogram | What is the spread of delivery times in minutes? Trip,Minutes; A,12; B,17; C,14; D,13; E,28; F,18; G,20; H,16; I,22 |
| rec-09-map | Map urban population share across countries in 2023. |
| rec-10-figure | What was the GDP per capita of Uruguay in 2022? |

## Answer parity check against 3635bcc

I ran this same set through the live interpret, source and answer endpoints in separate processes on port 8200. Each process used the original question for the full flow. Timing includes remote providers. The baseline median-age result was recorded on a rerun because the timing script first tried to read a field on a null follow-up.

1. A video subscription costs $14 per month or $145 per year. Which costs less over 12 months and by how much?
2. I shipped 460 orders and 23 were returned. What percentage were returned?
3. What does median age mean?
4. What is the median age of the world's population?
5. Which Premier League club has scored the most goals this season?
6. Compare the populations of Belgium and Austria in 2023.
7. Which countries had the highest GDP per capita in 2022?
8. How did the Canadian dollar change against the US dollar over the last 30 days?
9. Are daily high temperatures related to daily low temperatures in Madrid in June 2025?
10. How many visits make a $36 membership plus $5 per visit cheaper than paying $11 per visit?

Both runs returned an answer for all ten. Median latency was 7.8 seconds for 3635bcc and 6.5 seconds with optional charts. The definition and world median age stayed text-only. The weather answer on both versions described just one series. The chart added a correlation of +0.832 from 30 paired days. The currency answers used reciprocal quote conventions. The baseline gave a partial club result, while the current standings gave a tie at 30 after adding home and away goals.
