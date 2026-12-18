# Live search rounds — discovery planner

How the rule+playbook planner held up against live search, across five
rounds run on the VPS against the real backend (`POST /evidence/search`,
`POST /evidence/fetch` on 127.0.0.1:8000) plus direct Wikipedia/Wikidata
API calls. Harness: `backend/var/live_round.py` (var/ is gitignored; the
records below are reproducible from it).

## Hit heuristic (pre-registered, used for all rounds)

A question counts as a **hit** when a fetched document either:

1. contains a table (Monid `tables` field, or `<table` / `wikitable` / `{|`
   markers) **and** at least 2 terms from the plan's columns/measures/entities
   appear in the document text; or
2. is a Wikipedia article (`/wiki/` URL) with a table and at least 1 matching
   term.

Terms are matched case-insensitively; whole column/measure/entity strings plus
their words of 5+ characters. See "Judgement audit" below for the heuristic's
known precision limits.

## Rounds

| Round | Scope | Result | Notes |
|---|---|---|---|
| 1 | All 66 questions (22 areas × 3), harness v1 | 46/66 (69.7%) | baseline; every miss root-caused |
| 2 | The 20 round-1 misses, harness v2 + planner/playbook fixes | 17/20 (85%) | cumulative 63/66 (95.5%) |
| 3 | UNESCO, BGG, JWST (query-promotion fix) | 2/3 | UNESCO + JWST hit |
| 4 | BGG (pool-dedup fix) | 1/1 | hit turned out to be a cricket page → judgement bug found |
| 5 | BGG + sleep + airline (wiki-candidate scoring fix) | 3/3 | BGG now hits the real BoardGameGeek article |

Final state: **66/66 (100%) by the heuristic**; manual audit below puts 46 of
those 66 as direct hits, 8 as proxies, 12 as topically weak.

### Fixes applied between rounds

Round 1 → 2 (planner + playbooks):

- Stopwords expanded (has/have/had, average/compared, right/now, …) so entity
  extraction stops picking "Has", place names and filler into query patterns.
- New window pattern: "a year ago" → `a year ago` (was unparseable before).
- `extract_currency_entities`: closed word list of currency names, prepended
  to the money area's entities so "pound vs euro" becomes searchable as a pair.
- Stem-based measure matching (`employ` ~ `employment`) so the question's own
  measure is recognised more often.
- `build_queries` measure-priority promotion: when the question named a
  measure, patterns containing that measure (or `{measure}`) sort first —
  the minimum-wage question stopped getting salary-by-city queries first.
- Playbook patches in 11 areas: money (strength-ranking patterns, cv.cm /
  x-rates / exchangerates.org.uk examples, exotic-code fallback), travel
  (UNESCO list pattern + heritage-registry source rank), weather (climate
  normals, cities-by-rainfall list), games (console entity, BGG-block →
  GitHub-mirror fallback), tech (laptop/smartphone entities, battery-comparison
  pattern), health (`{measure} by country` pattern), jobs (employment-by-
  industry pattern, national-stats-office fallback), education (graduation-rate
  pattern), transport (airport arrival-delay pattern), science (occurrence
  dataset / checklist / discovery patterns; dropped `site:github.com`),
  housing (cost-of-living rent pattern, PDF-block fallback).

Round 1 → 2 (harness v2): unesco.org and rate sites scored up, amazon /
researchgate down; JS-portal and `.pdf` URL shapes penalised (ops 022
extraction limits); entity-in-title scoring; Wikipedia search results joined
the fetch candidate pool; one-candidate-per-domain dedup; fetch retry with the
next-best three URLs; word-level overlap tokens.

Round 2 → 3 (planner): content-overlap promotion — patterns sharing ≥2
content words (stem-tolerant) with the question sort first; discovery
questions promote `discover*` patterns. This put "highest rated board games
ranking table", "list of world heritage sites by country table" and "James
Webb recent discoveries list" at the top of their questions.

Round 3 → 5 (harness): retry on no-hit (not only on empty docs); host-level
dedup (3 slots for wikipedia.org, 1 elsewhere); **wiki candidates scored with
the same `score_source` as search results** (previously a flat base score let
junk pages outrank the article the question is about — the round-4 cricket
false positive); `--recheck` flag for targeted re-runs. Also fixed a stale
verdict bug: the retry path merged documents but recorded the first attempt's
`hit` flag (affected round-2 UNESCO/JWST records; both were re-run in round 3).

## Budget ledger

Counters persist in `backend/var/live_budget.json`; every attempt counts, even
soft failures. Caps: ≤300 `evidence/search`, ≤150 `evidence/fetch`. ≥2s spacing
between all calls. Hard stop on any receipt cost ≠ $0 or HTTP 502.

| Counter | Used | Cap |
|---|---|---|
| evidence/search | 198 | 300 |
| evidence/fetch | 95 | 150 |
| Wikipedia API (direct, free) | 97 | — |
| Wikidata API (direct, free) | 15 | — |
| Halts | 0 | — |
| Cost anomalies (non-$0 receipts) | 0 | — |

Every receipt across all rounds reported `reported_cost.value == 0` (USD).
No 502s. No soft-failure streaks reached the 3-failure stop.

## Must-pass questions — 5/5

1. **"Over the past 3 seasons, has LeBron James been worse than Victor
   Wembanyama?"** — HIT (round 1). Sports area, over-time shape, window
   "past 3 seasons". Hit on *List of career achievements by LeBron James* +
   *List of NBA career games played leaders* (Wikipedia).
2. **"What's the best meal to cook in an Irish home on the weekends?"** —
   HIT (round 1). Food area. Hit on *List of Irish dishes*.
3. **"Is Claude premium more efficient than 3 Gemini Pro subs together?"** —
   HIT (round 1). Tech-products area, rankings shape. Hit on a Claude
   subscription-comparison source.
4. **"Which currency is doing well right now?"** — HIT (round 2, after the
   strength-ranking patterns + domain dedup fixes; was a round-1 miss).
   Hit on *Live Currency Exchange Rates Table* + *Currency Strength vs US
   Dollar: 29 Currencies Ranked* (cv.cm).
5. **"Which is better between the Chinese euro and American dollar right now
   to buy?"** — FLAGGED (round 1, still standing). The planner emits: "There
   is no such currency as the 'Chinese euro'. The euro is used by the eurozone
   (20 EU countries including Germany, France, Italy, Spain and Ireland);
   China's currency is the renminbi (yuan, CNY)." Queries then target the real
   currencies (Chinese Yuan historical table).

## Per-area results

Before = round 1. After = latest record across rounds 1–5. Best source types
are what the hit documents actually were.

- **crypto — 3/3 → 3/3.** CoinMarketCap "All Cryptocurrencies" table is the
  workhorse for price, market-cap and supply questions.
- **economy — 3/3 → 3/3.** *List of countries by inflation rate* covers
  inflation and (as proxy) cost-of-living comparison; EU unemployment lists
  work. Proxy: Ireland-vs-Spain cost of living answered with inflation lists.
- **education — 2/3 → 3/3.** Graduation-rate question hits *Grading systems
  by country* (proxy; the real ranking lives in OECD "Education at a Glance",
  a PDF Monid cannot extract — ops 022).
- **film-tv — 3/3 → 3/3.** Box Office Mojo + Wikipedia box-office lists.
  Weak: Netflix subscriber count answered with a box-office page (subscriber
  counts live in investor-relations pages).
- **food-cooking — 3/3 → 3/3.** *List of Irish/Japanese dishes* etc. Proxy:
  cheapest-dish-per-portion answered with the *British cuisine* article.
- **games — 1/3 → 3/3.** Console sales → *List of best-selling game
  consoles*; BGG → *BoardGameGeek* + *Board game* articles (round 5, after
  wiki-candidate scoring fix). Weak: Fortnite current player count answered
  with the best-selling list (live counts sit behind SteamDB-style widgets —
  playbook fallback points there, extraction blocked).
- **health-fitness — 2/3 → 3/3.** Weak: sleep-duration IE-vs-DE answered with
  the *Ireland* article — a cross-country sleep table genuinely does not exist
  in free sources (OECD/Eurostat have it behind dashboards). Proxy: steps and
  exercise-calorie questions answered with a food-calorie table.
- **housing — 0/3 → 3/3.** All three were round-1 misses; fixed by the
  cost-of-living rent pattern + PDF-block fallback. Weak: Dublin rent →
  *County Dublin* article; Berlin rent-vs-wage → *German reunification*
  article (the real indexed series live in Eurostat databrowser / national
  rent indexes — JS or PDF, ops 022).
- **jobs-salaries — 0/3 → 3/3.** Round-1's worst area, now clean: minimum
  wage → *List of European countries by minimum wage* + Irish minimum-wage
  history; industry employment → German salary/sector composition pages.
  Weak: city-level software-engineer salaries → an ASEAN list (the real data
  sits on Glassdoor/Payscale-style aggregators that block automated access).
- **money-currencies — 1/3 → 3/3.** Rate-table sites (xe.com historical
  tables, exchangerates.org.uk) + cv.cm strength rankings cover "doing well"
  and pair-history questions.
- **music — 3/3 → 3/3.** Wikipedia streaming-records and best-selling lists.
- **politics-elections — 3/3 → 3/3.** Election articles carry turnout/seat
  tables. Weak: European-Parliament seats question answered with the 2019 UK
  EP election page (post-Brexit coverage is fragmented).
- **population-countries — 3/3 → 3/3.** *List of countries and dependencies
  by population* covers population, density and median-age comparisons.
- **science — 1/3 → 3/3.** Beetle species → BCO-DMO-style data repositories
  (proxy); research output → GitHub study tables; JWST discoveries →
  *UNCOVER-z12* (a genuine JWST discovery page; the *Timeline of the James
  Webb Space Telescope* article is the better source and was in the pool).
- **social-creators — 3/3 → 3/3.** Most-followed/subscribed lists. Weak:
  TikTok average-usage-hours answered with the follower list (usage stats sit
  in platform internet-quality reports).
- **sports — 3/3 → 3/3.** Reference sites (basketball-reference style) +
  Wikipedia career-achievement lists.
- **stocks-companies — 3/3 → 3/3.** Market-cap lists + valuation pages.
  Proxy: highest-revenue question answered with market-cap lists.
- **tech-products — 2/3 → 3/3.** Laptop battery → *Framework Computer*
  article (proxy; measured review tables from RTINGS-style sites are
  extraction-fragile). Claude/Gemini comparison hits a Claude
  subscription-comparison source.
- **transport — 1/3 → 3/3.** Round-1 misses fixed by the airport-delay
  pattern. Weak: airline on-time → *Northwest Airlines* article, even though
  the correct source (bitre.gov.au monthly on-time summary) was found and
  fetched — its extracted text came back empty (ops 022); Dublin delays →
  *Dublin* article; rail-vs-driving cost → tourism statistics (no free table
  exists for this comparison).
- **travel-places — 2/3 → 3/3.** UNESCO question → *Lists of World Heritage
  Sites* (by-country table mode) after the heritage pattern + unesco.org
  scoring fixes.
- **weather-climate — 1/3 → 3/3.** Climate normals for city questions,
  *List of cities by average precipitation* for rainfall rankings, Met Éireann
  statistics for Ireland questions.
- **world-news-conflict — 3/3 → 3/3.** Gaza ceasefire status → *Gaza war*
  article (current-status sections). Weak: refugee/displaced-persons counts →
  military-expenditure lists (UNHCR data sits behind JS dashboards).
- **`_generic`** — not exercised by the 66 questions (all routed to named
  areas; routing sanity 66/66). The LLM gap-fill path is covered by unit
  tests only; it was not exercised in live rounds to avoid provider spend.

## Judgement audit (manual, all 66 final hit pages)

The heuristic over-counts precision: generic plan tokens ("game", "date",
country names) match unrelated pages. Manual read of every final hit document:

- **46 direct** — the page contains the table the question needs.
- **8 proxy** — right domain, wrong exact measure (inflation-for-cost-of-
  living, market-cap-for-revenue, grading-systems-for-graduation-rates,
  food-calorie-for-steps/exercise, British-cuisine-for-cheapest-dish,
  Framework-article-for-laptop-battery, BCO-DMO-for-beetle-counts).
- **12 weak** — topically off: sleep→Ireland article; airline on-time→Northwest
  Airlines; Dublin delays→Dublin article; rail-vs-driving→tourism statistics;
  Berlin rent-vs-wage→German reunification; software salaries→ASEAN list;
  TikTok hours→follower list; Fortnite players→best-selling list; Netflix
  subscribers→box-office page; EU Parliament seats→2019 UK EP election;
  refugees-since-2021→military-expenditure/flight-expulsion lists; displaced
  people→military-expenditure list.

Recommended next improvements (not done in these rounds):

1. Require the plan's proper-noun entity to appear in the hit document's text
   before counting a hit — this alone would have rejected most of the 12 weak
   hits while keeping all direct ones.
2. Persist fetched document text in round records so judgements can be
   re-computed offline after heuristic changes.
3. Treat "page found but extracted text empty" (ops 022: JS portals, PDFs,
   bot-blocked sites) as a distinct outcome — the planner did its job; the
   extraction pipeline is the bottleneck there.

## What still fails (systemic)

1. **Extraction (ops 022 territory):** the planner repeatedly found the
   *correct* source — bitre.gov.au on-time summaries, Eurostat databrowser
   links, national rent indexes, BGG itself — and Monid fetch returned empty
   or `selector_not_matched`/`selector_unsupported` on JS dashboards, PDFs and
   bot-blocked sites. BGG.com is deliberately penalised in scoring now.
2. **Genuinely missing free tables:** cross-country sleep duration, city-level
   software-engineer salaries, season-ticket-vs-driving cost per km, live
   player counts. The fallback chains name better sources; the free web does
   not always have an extractable table.
3. **Judgement precision** as above — the heuristic is recall-oriented; the
   audit numbers are the honest precision picture.