# Breakpoint — final-stage agent handoff (19 Dec 2026 IST)

## Mission
Application track + Best Use of Monid, Burn the Chat. Make the answer immediately
legible and interactive, not a chat transcript or a generic statistics lab.
Historical entry deadline Dec 20 11:59 PM PT / Dec 21 1:29 PM IST; verify event
page before submitting. Do not promise a win.

## Repos / coordination
- Active checkout: `~/Documents/Codex/2026-12-18/new-chat-3/work/stats-adjust`
  branch `breakpoint/adjust-integration` tracks `origin/main`.
- Public GitHub: TheGaffer7839/stats-workspace. Old sibling `stats-workspace`
  contains installed Python/Node dependencies and ignored .env files; don't edit
  its application source or live port 3000. Never print/copy keys.
- Private coordination checkout: sibling `breakpoint-ops` (main). Pull before
  writing next numbered message, avoid collisions. Read FLOW.md and latest messages,
  especially 038–042+. Teammate owns brain automatic evidence selection, reader,
  source accuracy and latency. We own user-facing Start/Discovery, Adjust,
  OpenUI composition, Monid tools and release verification. Coordinate overlap.
- User authorizes tested local commits and requested pushes to main. Never force
  push; fetch first and integrate teammate changes safely. Shell DNS may block GitHub;
  user may need to push manually. Check actual remote, not only local tracking ref.

## What exists
- FastAPI, Next.js 16.5.3, React 19, OpenUI Lang via @openuidev/react-lang
  and @openuidev/lang-core. Backend uses deterministic calculations and model
  for interpreting/selecting/extracting literal observations. Do not let the
  model invent numbers, strip units, conflate populations or silently assume
  comparable billing periods.
- Homepage Brain: /brain/interpret → /brain/source → /brain/answer, may return
  direct answer or clarification from interpretation. /source opens full analysis.
  Discovery is manual fallback, not the core answer-first path.
- Monid free TinyFish search/fetch: discover, inspect, execute, verified receipt
  including source/run/cost. Paid routes disabled in public demo. User has
  promotional credits but do not add paid routes without coordination.
- OpenUI genuinely renders answer screens: AnswerLayout.tsx, SourceInstrument.tsx,
  EntityComparison.tsx, Investigation.tsx, decision/page.tsx use createLibrary,
  defineComponent and Renderer. /api/investigation builds a library-specific
  prompt and streams OpenUI Lang from the configured OpenAI-compatible model.
  Program validation, deterministic fallback, and explicit generated/default
  layout labels prevent failures from blocking a valid answer. AnswerLayout shows
  result first, then optional model composition; user controls do not make
  unnecessary LLM calls. Static shell/catalogue, manual evidence discovery,
  progress and deterministic calculation are ordinary React, not claimed to
  be generated. OpenUI isn't a data or calculation API. Some short answers only
  need the fallback; don't claim every single screen is AI-generated.
- Adjust: change measure, filter same stored observations, undo; calculation
  charts update without extra model calls, original preserved.

## Recent verified milestones
- 892da85 bounded homepage investigations at 75s, Stop/late response guard,
  literal count evidence, finance inputs and chart update fixes.
- 0c671cf public streamed body caps, frontend/backend revision stamp + release
  smoke flag. 549 backend tests passed, TS and targeted lint passed; user
  subsequently reported both repos pushed.
- Actual live OpenUI composition two valid shapes (747ms / 354ms); actual
  Monid search + read (4.149s / 5.090s), four passages from Wikipedia Breaking
  Bad episode-list source, two fresh receipts $0.00. These tests demonstrate
  sponsor transport/extraction, not automatic multi-source answer accuracy.
- This UI pass changes Start, AskPanel and DiscoveryPage/CSS only: compact
  three-column catalogue, two-column active question/answer workspace with
  responsive stacking, real stage + elapsed time, collapsed nonblocking
  interpretation, blocking choices visible, corrected restatement in manual
  fallback. Discovery has three truthful stages, compact source cards, evidence
  review terminal state, clear Analyse table action, bounded 45s wait and Stop
  with stale-response guard. Reading passages does NOT start calculation.
  No new provider calls or backend logic added. Browser/screenshot acceptance
  on this exact revision still required. No full production build claim.

## Remaining critical gates
1. User screenshot: "hotstar vs prime" → subscriber-count clarification →
   source stage exceeded 75s; fallback search showed irrelevant articles and
   unstructured passages. Do not just increase timeout. Teammate should profile
   interpret/source/answer separately and use corrected question + entity names,
   time and scope in evidence query; bound parallel retrieval; avoid repeating
   equivalent discovery/reader calls; prefer authoritative primary data; if
   incomparable subscriber definitions/geographies, surface missing rather than
   fabricated comparison. Manual discovery now passes interpreted restatement
   where available, but it does not turn excerpts into automatic answers.
2. Test production preview desktop and mobile. Ask savings / a known supported
   source question; ensure right pane appears with no scrolling required on
   desktop, mobile stacks; check clarification, Stop + fresh question, no table
   → read passage → done, usable table → analyse → full OpenUI answer, Adjust
   change/undo. Inspect actual OpenUI generated status/program, data and source.
   Check that catalogue descriptions are readable (long cards clamp to 3 lines,
   full text in title attribute), no clipping on narrow screens.
3. Stable hosting: no public redeploy until both services on a single clean
   merged revision and source/latency gates pass. Keep paid routes disabled,
   provider credentials server-side, public-demo quotas and edge limits.
4. Demo: re-record 60–90 seconds; open with a relatable answer whose conclusion
   changes on interaction plus a genuine Monid receipt. Show differing answer
   layouts, not a sequence of manual lookup screens. Include a clearly marked
   synthetic example only if needed. Submit with both awards and required post.

## Run/test commands
From active checkout:
```bash
(cd backend && ../../stats-workspace/backend/.venv/bin/python -m pytest tests -q)
(cd frontend && npx tsc --noEmit && npm run build)
# Stop only prior port 3100 preview first:
BREAKPOINT_DEPENDENCY_ROOT=../stats-workspace ./preview-breakpoint.sh --nebius
# In another terminal:
python3 backend/scripts/judge_smoke.py --via-frontend --revision "$(git rev-parse HEAD)"
(cd frontend && node scripts/sponsor-smoke.mjs --live)
```
The preview archives committed HEAD, so commit before launching. It leaves
port 3000 untouched and stamps its exact revision. Live sponsor smoke consumes
free Monid calls and Nebius model quota, so don't loop. See docs/release-checklist.md
for public HTTPS gate, --live cases and known World Bank audit.
