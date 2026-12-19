# Breakpoint — release checklist

Use this for the final merged release, not merely a successful local dev server.
The previous public quick tunnel and recorded demo are a fallback, not proof that
the current revision works in production.

## 1. Lock a single release candidate

- Coordinate with the other developer through breakpoint-ops. Record the exact
  main revision containing Brain, OpenUI answer composition, and Adjust.
- Build an isolated production preview from that revision. Leave the old public
  deployment running until the replacement is verified.
- On a linked worktree with installed dependencies in the original checkout:

  ```bash
  BREAKPOINT_DEPENDENCY_ROOT="$PWD/../stats-workspace" ./preview-breakpoint.sh --nebius
  ```

  The launcher uses an isolated database and ports 3100/8010, public-demo limits,
  and server-only credentials from the configured environment. Do not copy keys
  to source, frontend public variables, screenshots, video or team messages.

## 2. Regression and launch gates

Run from the candidate repo; use the existing Python environment if working in a
linked checkout.

```bash
(cd backend && uv run pytest tests -q)
(cd frontend && npx tsc --noEmit && npm run build)
python3 backend/scripts/judge_smoke.py --via-frontend --revision "$(git rev-parse HEAD)"
```

The last command requires only the Python standard library and checks the actual
Next-to-FastAPI proxy. It creates a synthetic dataset, verifies its initial
120 rows, changes the measure, filters to 62 rows while preserving that measure,
rejects an invalid control, and verifies the original dataset is unchanged.
It consumes no external provider calls. Nonzero exit means the gate failed.

Run the following only with a configured, budgeted free-Monid preview. These
questions can consume Nebius quota; they are not a source-accuracy benchmark.

```bash
python3 backend/scripts/judge_smoke.py --via-frontend --live
# Isolate a failure without re-running the other live questions:
python3 backend/scripts/judge_smoke.py --via-frontend --live --case television
```

Also check the actual sponsor paths (Node 22+):

```bash
(cd frontend && node scripts/test-sponsor-smoke.mjs)
(cd frontend && node scripts/sponsor-smoke.mjs --live)
# Retry only the Monid part without spending more composition quota:
(cd frontend && node scripts/sponsor-smoke.mjs --live --monid-only)
```

The live gate requires explicit `--live`; it makes two OpenUI composition
requests with an eight-second acceptance budget, one free Monid search and
one free Monid source read. It checks actual generated OpenUI Lang, provider
selection, run IDs, zero-price receipts and a literal quantity-bearing passage.
Cached receipts are identified, no paid routes are used, and no requests are
retried. A pass checks transport and rendering contracts, not factual accuracy
or the automated quick-fact path. Inspect those separately.

Three ordinary questions must return a sourced answer within the 75-second
browser investigation deadline, and the nonexistent
entity must stop or return missing rather than invent a number. A successful HTTP
response or an "analysis" redirect alone does not satisfy these quick-fact
checks. Verify source fit, period, units and quoted values separately.
For the population discrepancy, run the existing public World Bank audit:

```bash
backend/.venv/bin/python backend/scripts/audit_world_bank.py
```

This compares raw bulk, adapter and direct country API responses; matching
values establish adapter consistency, not independent factual accuracy. If
they disagree or the source is suspect, don't feature that answer in the demo.

## 3. Browser walkthrough

- From the homepage, ask a genuinely fresh supported question. The useful
  answer should appear before diagnostics. Check source URL and actual data.
- For an ambiguous question, inspect the clarification or missing-data state.
  Never present an unrelated table or a fabricated answer.
- Test Adjust on the synthetic student demo: change measure, filter cohort,
  verify units and row count, undo. Ensure charts and counts refer to their
  correct original or adjusted source.
- Open a question with a real Monid-backed result. Inspect provider selection,
  receipt, cost and source; confirm the UI distinguishes live from replayed data.
- Start a slow investigation, press Stop, then ask a fresh question. The old
  response must not overwrite the new one. The timeout and Stop only cancel
  the browser wait; they do not guarantee upstream work or billing has stopped.
- Test at mobile width, navigation, error states and an unavailable model.
  Check explicit OpenUI layout fallback labels. On existing local slider
  workspaces, verify the controls do not call the model or backend.

## 4. Public deployment

Use a stable HTTPS origin coordinated with the teammate. Keep FastAPI private;
expose only the intended frontend with same-origin backend proxy. Set public-demo
guards on both services at build/runtime, bound request body size and request
rate, configure provider budgets, keep paid routes disabled, and avoid unlimited
retries. Do not expose the unrestricted development API. The public quota is
process-local, so configure edge rate limits if hosting supports them. Build
from a clean committed checkout and set both revision stamps before building
and starting the services:

```bash
export BREAKPOINT_BUILD_REVISION="$(git rev-parse HEAD)"
export NEXT_PUBLIC_BREAKPOINT_REVISION="$BREAKPOINT_BUILD_REVISION"
export BREAKPOINT_PUBLIC_DEMO=1
```

Both services must report the intended revision and public-demo mode. This
checks the deployment stamp, not a cryptographic attestation of the build.
The preview launcher stamps its archived revision automatically. The body cap
also checks streamed request bytes; rejected streamed POST attempts may consume
quota. Configure edge timeouts and rate limits for slow or concurrent requests.

Re-run before replacing the old demo:

```bash
python3 backend/scripts/judge_smoke.py --base-url https://YOUR-DEPLOYED-ORIGIN --revision "$(git rev-parse HEAD)"
python3 backend/scripts/judge_smoke.py --base-url https://YOUR-DEPLOYED-ORIGIN --revision "$(git rev-parse HEAD)" --live
```

Then open the public URL without relying on local browser state; verify HTTPS,
answer rendering, Monid evidence, Adjust/undo, and the fallback. Record revision,
URL, test results, and time in breakpoint-ops. Avoid repeated live smoke runs
against the same shared hourly quota.

## 5. Submission

- Record the final public build, not the old homepage. Lead with a clear question
  and its interactive answer; show the decisive adjustment, then the Monid
  provenance and cost. A synthetic example must visibly say synthetic.
- Show different question-appropriate interfaces, not a generic chat or a
  montage of unrelated features. Demonstrate real OpenUI rendering, not only a
  layout claim.
- Use Application and Best Use of Monid on the entry; verify the repo, final
  public link, demo video and required social post before submitting.
- Historical deadline from team handoff: Dec 20, 11:59 PM Pacific
  (Dec 21, 1:29 PM IST). Confirm on the event page before relying on it.

**No-go:** unverified source numbers, ordinary questions silently missing in the
featured flow, expired URL, broken adjustments, exposed unrestricted routes or
keys, or public fallback labelled as live. Prefer an already verified release
over a newer untested deployment. Coordinate pushes to main via breakpoint-ops; never force-push.
