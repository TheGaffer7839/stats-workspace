# Brain self-test: results

Fresh set of 47 questions (`eval_questions.json`) across 22 areas, written and committed before the interpreter existed and never used to tune it. Run with the live model and live sources: `.venv/bin/python -m brain.eval` (from backend/).

- Interpretation correct (area + depth + flag all right): **37/47** (area 44, depth 41, flags 46)
- Sourcing success (a table found, or correctly stopped for a nonexistent/impossible/future thing): **44/47**
- Answer success (quick fact answered, analysis answered by /answer, or a clear stop): **31/47**
- Median time per question: 13.6 s

| id | expected | read as | route | answered | answer |
|---|---|---|---|---|---|
| s1 | sports · quick fact · none | sports · quick fact | catalogue | yes | Erling Haaland · Manchester City: Goals scored in the Premier League 27. |
| s2 | sports · analysis · none | sports · analysis | catalogue | no | Name a second league to compare with NHL and include at least two home_scored readings for each. |
| s3 | sports · quick fact · typo | sports · quick fact | catalogue | yes | Carlos Alcaraz defeated four-time defending champion Novak Djokovic in the final , 1–6, 7–6 (8–6) , 6–1, 3–6,  |
| s4 | sports · quick fact · none | sports · quick fact | web | yes | Whether Rory McIlroy has won more career major championships in golf than Jon Rahm, comparing their total majo |
| s5 | sports · quick fact · none | sports · quick fact | catalogue | yes | Highest Away winning percentage: NBA · Oklahoma City Thunder with 75 percent. Next: NBA · San Antonio Spurs 71 |
| s6 | sports · quick fact · typo | sports · quick fact | catalogue | no | None of the sources I tried hold one row per player: player, season, games played, points per game · 2025–26 N |
| f1 | food-cooking · quick fact · none | food-cooking · quick fact | catalogue | yes | Highest calories (2026-12-18): Nutella · GTIN 3017620422003 with 539 kcal. |
| f2 | food-cooking · analysis · none | food-cooking · quick fact | web | no | None of the sources I tried hold one row per cuisine (Italian pasta vs Japanese noodle): dish, cuisine, cookin |
| t1 | film-tv · quick fact · none | film-tv · quick fact | catalogue | no | None of the sources I tried hold one row per one row per awards ceremony year: ceremony year, category, winner |
| t2 | film-tv · analysis · none | film-tv · analysis | catalogue | no | {"detail":"No Wikidata properties were returned."} |
| m1 | music · quick fact · none | music · quick fact | catalogue | no | None of the sources I tried hold one row per one row per Taylor Swift studio album: album title, release date, |
| m2 | music · analysis · none | music · analysis | web | no | Name the measurement to compare or add a numeric column for it. Available measurements: none. |
| c1 | money-currencies · quick fact · none | money-currencies · quick fact | catalogue | yes | Exchange rate (gbp to jpy) on 2026-12-18: 206.66 JPY per GBP. Since 2026-12-08: -2.05 JPY per GBP. |
| c2 | money-currencies · analysis · none | money-currencies · analysis | catalogue | yes | Evidence of differences in average rate across year groups (p = 2.05e-48). |
| c3 | money-currencies · quick fact · nonexistent | money-currencies · quick fact | missing | yes | There is no currency called the 'Canadian euro.' Canada's currency is the Canadian dollar (CAD). The euro (EUR |
| c4 | money-currencies · quick fact · forecast | money-currencies · quick fact | missing | yes | The question asks for a future exchange rate (January 2027). Actual exchange rate data for a future period doe |
| k1 | crypto · quick fact · none | crypto · quick fact | catalogue | yes | Ethereum · eth: price of Ethereum 1,492.4 USD. |
| k2 | crypto · analysis · none | money-currencies · analysis | web | no | Name the measurement to compare or add a numeric column for it. Available measurements: Bitcoin (%), Gold (%). |
| e1 | economy · quick fact · none | economy · quick fact | catalogue | yes | Germany · DEU: GDP 4,223,388,459,552.5 (current USD). |
| e2 | economy · analysis · none | population-countries · analysis | catalogue | no | Add the comparison variable alongside value, one row per observation. Available columns: country, iso3, region |
| p1 | population-countries · quick fact · none | population-countries · quick fact | catalogue | yes | Nigeria · NGA: population 237,527,782 (people). |
| p2 | population-countries · analysis · none | population-countries · quick fact | catalogue | yes | Highest Annual population growth rate (%) over the past decade: Qatar · QAT with 7.12 (annual %). Next: United |
| p3 | population-countries · quick fact · typo | population-countries · quick fact | catalogue | yes | Canada · CAN: population 41,651,653 (people). |
| v1 | travel-places · quick fact · none | travel-places · quick fact | catalogue | yes | Number of international tourist arrivals — France: 102 millions of arrivals; Spain: 96.8 millions of arrivals; |
| v2 | travel-places · analysis · none | travel-places · quick fact | web | no | None of the sources I tried hold one row per one per city: city, country, average daily cost (EUR), average ac |
| w1 | weather-climate · quick fact · none | weather-climate · quick fact | catalogue | yes | Total rainfall from 2026-11-01 to 2026-11-30: 156.8 millimeters (total of 30 date values). |
| w2 | weather-climate · analysis · none | weather-climate · quick fact | web | no | None of the sources I tried hold one row per one per year (2025, 2026): year, average summer temperature, unit |
| h1 | health-fitness · quick fact · none | health-fitness · quick fact | web | yes | Adults (18 to 60 years) need 7 or more hours per night5 of sleep each night. |
| h2 | health-fitness · analysis · none | health-fitness · analysis | missing | yes | Elite long-distance runners often have larger hearts and decreased resting heart rates that enable them to ach |
| r1 | housing · quick fact · none | housing · quick fact | web | yes | The average rent for a One-bedroom flat flat in Berlin is €1,100 to €1,600 a month. |
| j1 | jobs-salaries · analysis · none | jobs-salaries · quick fact | web | yes | According to the US overall median, US overall median earn $195,400. |
| l1 | politics-elections · quick fact · none | politics-elections · quick fact | catalogue | yes | Labour got 33.7% of the vote share in the 2024 UK general election. |
| x1 | science · quick fact · none | science · quick fact | catalogue | yes | Average (Semi-major axis) is 1.52 AU. |
| x2 | science · analysis · none | science · analysis | web | no | Name the measurement to compare or add a numeric column for it. Available measurements: Planets, Running total |
| g1 | tech-products · quick fact · none | tech-products · quick fact | web | yes | Battery capacity has a battery capacity of Google Pixel 9 Pro, which is the larger of the two. |
| a1 | transport · quick fact · none | transport · quick fact | web | yes | Which US airline had the highest on-time performance rate in calendar year 2025?: (DL) Delta Air Lines. |
| v3 | games · quick fact · none | games · quick fact | missing | no | I could not find a table with one row per video game title: game title, units sold (millions), release year, p |
| d1 | education · analysis · none | education · analysis | missing | yes | This question requires individual-level observational data (hours studied paired with exam scores for specific |
| y1 | social-creators · quick fact · none | social-creators · quick fact | web | yes | The YouTube channel with the highest subscriber count as of today: MrBeast (English). |
| o1 | stocks-companies · analysis · none | stocks-companies · quick fact | web | yes | Nvidia's share price has changed by -25.3%. |
| n1 | world-news-conflict · quick fact · none | world-news-conflict · quick fact | missing | no | I could not find a table with one row per Conflict (Sudan), broken down by displacement type if available: dis |
| z1 | sports · quick fact · nonexistent | sports · quick fact | missing | yes | Atlantis is a legendary island from Plato's dialogues, not a real country. It has never existed as a sovereign |
| z2 | population-countries · quick fact · impossible | population-countries · quick fact | missing | yes | The Moon has had zero permanent human residents at any point in history; only 12 astronauts visited its surfac |
| z3 | music · quick fact · nonexistent | music · quick fact | missing | yes | The Beatles did not release a new album in 2015. Their last studio album was 'Let It Be' (1970). 'Sgt. Pepper' |
| u1 | money-currencies · analysis · none | money-currencies · analysis | catalogue | no | {"detail":"Source request failed: TimeoutError"} |
| u2 | economy · analysis · none | population-countries · analysis | catalogue | no | Add the comparison variable alongside value, one row per observation. Available columns: country, iso3, region |
| u3 | weather-climate · quick fact · none | weather-climate · quick fact | catalogue | yes | Total rainfall from 2026-10-01 to 2026-10-31: 40.7 millimeters (total of 31 date values). |
