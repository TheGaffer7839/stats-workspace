# Statistics workspace backend

From this directory, run with Python 3.11 and uv.

```sh
uv sync --locked
uv run pytest -q
uv run uvicorn api.main:app --host 127.0.0.1
```

Open http://127.0.0.1:8000/docs for the API. This is a local, unauthenticated service. Set `STATS_DB` to override `var/workspace.sqlite3`. SQLite holds the original CSV bytes, SHA-256 digest, immutable runs and versioned correction snapshots.

## Workflow

1. Send multipart `file` to `POST /datasets` (UTF-8 CSV with header, up to 10 MiB). Omit the form field `session_id` to create a session or supply an existing ID to add another dataset. The response includes `dataset_id`, `session_id`, `dataset_hash` and `profile`.
2. Send JSON to `POST /runs`. The dataset determines the session. For example, use this body with a two-group CSV.

```json
{
  "dataset_id": "<dataset_id>",
  "question": "How do the group means differ?",
  "method": "welch_t",
  "design": {
    "sampling": "independent",
    "confirmed": true,
    "variables": [
      {"name": "group", "role": "group"},
      {"name": "value", "role": "value"}
    ]
  },
  "params": {"group_a": "A", "group_b": "B", "confidence_level": 0.95}
}
```

3. Send `{"params":{"confidence_level":0.9}}` to `POST /runs/{id}/rerun` to create a child. Supply both labels to reverse the contrast. Use `GET /runs/{id}` or `GET /sessions/{id}/history` for the original results.
4. Use `GET /compare?a=<id>&b=<id>` for two results and metric flags. Differences require matching methods, variable definitions, sampling, units, group order and numeric values.
5. Read `GET /sessions/{id}/integrity` for the latest revision. Join results to adjusted tests by `test.hypothesis_id`. Each entry references the first run for that test.

## Method conventions

- `describe` takes one numeric `value` column and no parameters. It reports count, mean, sample SD, min, quartiles and max.
- `welch_t` takes numeric `value` and a two-level `group`. The difference is A minus B, defaulting to sorted string labels. Hedges g uses the pooled sample SD.
- `pearson` takes numeric `x` and `y` on each observation. The statistic is r. Fisher intervals require more than three pairs and |r| below one.
- Both tests are two-sided and require confirmed independent observations. Confidence levels range from 0.5 to 0.999, default 0.95. Incompatible designs produce a blocked result. Invalid requests return 422. Only registered methods execute. Questions are inert text.
- Complete cases are selected across the requested variables. One family covers all distinct tests in the session. Identity includes dataset hash, method and selected columns. Changing only the interval level, reversing a two-sided contrast or swapping Pearson axes preserves the hypothesis. Different CSV bytes count as a different dataset, even for formatting-only changes. Corrections are exploratory.

## Planning and interpretation

The four additional routes use the existing SQLite database. Tables are added at startup. Existing runs and the catalogue work without provider credentials.

| Route | Behavior |
| --- | --- |
| `GET /methods` | Registry catalogue. `required_roles` maps role names to dtype kinds. Null bounds, steps and choices mean unspecified. Check `required` and exclusive bounds before setting params. |
| `POST /plan` | Send `session_id`, `dataset_id` and `question`. The server filters candidates against the dataset and registry, retaining original ranks. An empty selection returns 422 with reasons. |
| `POST /plan/{plan_id}/confirm` | Send `{"candidate_rank":1}` using a surviving rank. Optional `design` overrides include sampling, unit, unit_id and details. Optional `answers` maps clarification IDs to answers. Optional `column_roles` replaces the candidate's role-to-column mapping; it is validated against the dataset like a planner candidate, and default group labels apply. The registered method runs on the stored CSV. |
| `POST /runs/{id}/interpret` | No body. Returns `tldr`, `technical`, `caveats` and `warning`. The cache refreshes when the session correction revision changes. |

The provider receives the question, catalogue and profile including up to three observed values per column for planning. Interpretation sends the entire stored Result (which may include observations) and session integrity snapshot. Use a provider approved for that data. The server treats model output as JSON data. It takes adjusted p-values directly from the matching hypothesis and adds failed checks to caveats. Numeric matching checks numeric literals against stored values, including rounded decimals and percentages. It cannot establish that a matching number is attributed to the correct metric. A warning flags unsupported sentences removed after a second attempt.

### Provider smoke test

Run from the backend directory. Copy the example once, then set `LLM_BASE_URL` to the provider API root including any version path (the client appends `/chat/completions`), `LLM_API_KEY` and `LLM_MODEL`. Existing environment variables take precedence.

```sh
uv sync --locked
cp -n .env.example .env
${EDITOR:-vi} .env
uv run --locked python scripts/model_smoke.py
```

The script sends only synthetic inputs. It checks plain JSON, a validated descriptive plan and elapsed wall time for each request including schema retries. The default limit is 15 seconds per check. Override it with `--max-seconds 30`. A failed check returns exit code 1. Tests use fake responses and require no provider.

## Preprocessing and exploratory sweeps

Pass preprocessing inside the rerun params. Omit it to inherit the parent's pipeline, or send an empty object to clear it. Each execution starts with the stored CSV.

```json
{
  "params": {
    "preprocessing": {
      "filters": [{"column":"value","op":">","value":0}],
      "outliers": {"method":"iqr","threshold":1.5,"columns":["value"]},
      "transforms": [{"column":"value","fn":"log"}],
      "resampling": {"kind":"bootstrap","n_resamples":1000,"seed":42}
    }
  }
}
```

Filters run in order and exclude missing operands. The outlier rule removes rows flagged in any listed column using one shared input sample. Complete cases on method columns are then selected before transforms. Standardization and z-scores use population SD. Modified z uses the median absolute deviation. For zero MAD, values away from the median are flagged. See `data_issues.steps` for row losses, `provenance.preprocessing` for ordered steps and `provenance.execution_params.preprocessing` for the replayable configuration. `GET /methods` lists supported operations under `preprocessing_support`.

Bootstrap uses independent within-group draws for independent samples and shared row indices for pairs. Estimates are group mean differences, paired mean change, single-sample means, correlation coefficients, probability of superiority for Mann–Whitney, median paired change for Wilcoxon and a difference in rates for proportions. Undefined correlation replicates are excluded. Permutations use two-sided differences of means or rates, or centered scaled U for ranks, with a plus-one correction. The original analytical test remains the family entry. Changes to the effective sample or measurements change its identity.

Send `{"param":"filters.0.value","values":[0,1,2]}` to `POST /runs/{id}/sweep`. Supply 1–25 values for an existing filter, an existing `outliers.threshold`, or a supported `confidence_level`. Invalid paths return 422. Failed points carry an error and null unavailable metrics. History includes one entry with `exploratory: true`, the parent ID and all points. Integrity tracks `exploratory_count` separately from tests and correction revisions.

## Breakpoint evidence endpoints

The separate `evidence` module adds read-only evidence workflows without changing existing dataset or analysis routes. Secrets stay server-side: set `MONID_API_KEY` in the backend environment or `.env` (never in the frontend). These routes are intended for the local/team development environment, not unrestricted public access.

- `GET /evidence/football` returns the curated football pack used by the homepage: dataset provenance, the three opponent tiers, and a precomputed 49-point cutoff grid (40.0–64.0% completed-pass share in 0.5 pp steps) with counts, raw gaps, opponent-tier breakdowns, equal-tier rates and the crossing weight. All rates come from `evidence/football.py`, which validates the pinned StatsBomb pack (`evidence/data/pl_2015_16_football.json`, Premier League 2015/16, 380 matches, 760 team-match rows) and computes with exact `fractions.Fraction` arithmetic. A missing or invalid tier cell rejects the grid. The pack and its definitions are documented in the root `README.md`; rebuild it from the pinned `hudl/open-data` commit with `uv run python scripts/build_football_data.py --cache-dir var/football-cache`.
- `POST /evidence/search` with `{"claim":"your question or search terms"}` returns up to eight source candidates and a Monid receipt.
- `POST /evidence/fetch` with `{"urls":["https://example.org/source"]}` returns retrieved source HTML as untrusted text, extracted table cells and a receipt. At most three URLs per call. Complex or ragged tables are marked `simple: false` and must not be imported blindly. Table cells are not statistical results; verify column semantics, denominator, provenance and sampling design before analysis. Never inject retrieved HTML into the application DOM or treat it as instructions.

The adapter performs discover → inspect → run; only known free TinyFish schemas are supported. It rechecks pricing before running, rejects unexpected provider status/cost, and never automatically switches to a paid endpoint. It is not a generalized autonomous claim evaluator. Configure authentication and per-user usage limits before exposing this API publicly.

Run the football/evidence tests with the full suite (`uv run pytest -q`); `tests/test_evidence.py` also runs standalone with `python -B -m unittest discover -s tests -p test_evidence.py -v`. Those adapter tests use simulated provider responses; live calls require a Monid key and network access.

Frontend contracts for these routes are implemented in `frontend/src/app/football-math.ts`, `FootballInstruments.tsx`, `PlanInstruments.tsx`, `source-discovery.ts` and `Investigation.tsx`; see the root `README.md` and `FRONTEND_DESIGN.md`.

### Consumer subscription investigations

The Breakpoint homepage also supports explicit subscription pricing tables
with country/region/market rows, month-duration columns (optionally a shared
membership tier in parentheses), and unambiguous USD amounts. Different tiers
are not mixed. The Nintendo Support membership-pricing page is a live example:
https://en-americas-support.nintendo.com/app/answers/detail/a_id/41194

Monid discovers and inspects the free TinyFish fetch endpoint before executing;
the returned receipt includes discovery rank (or approved endpoint fallback),
inspected price, actual reported cost and run ID. If several eligible tables
are found, the user selects a comparison rather than the app silently choosing.

Frontend subscription calculations use integer cents and a bounded dynamic
program to find the cheapest combination of terms covering 1–24 months.
The first longest-term win is the first horizon where the full set of terms
strictly beats the set excluding the longest term. Prices and terms come from
the source table, not the language model. OpenUI generates a distinct report
using duration, verdict, cost curve, schedule and source-price instruments.
It falls back to a validated local layout on model error.

Current limits: explicit USD tables only, unchanged prices, continuous access,
same membership tier, repeat purchases, no taxes or promotions. The user must
verify whether the selected source and terms apply to their situation.

Run checks:
```sh
cd backend && uv run pytest -q
cd ../frontend && node scripts/test-investigation.mjs && node scripts/test-plan-math.mjs
```
