# Task: make the dig answer faster (measure first, then fix the slowest step)

Answers take 40–90 s, and the owner has seen up to 4 minutes. That's too slow for judges. Most of the time is believed to be in the answer step, but nobody has measured it. Measure first, then fix what the numbers show. Don't guess.

Read `PRODUCT_RULES.md` (ops repo) first. Python computes every number; the model never invents numbers. Answer quality, sources and verdicts must not get worse.

## Where it runs
- The live dig is on server root@216.126.225.120, `/opt/stats-workspace/.wt-research` (branch `research`, 641778d, same code as main), as uvicorn on **:8600** in tmux `research`. The public site and the preview both use it. **Don't touch :8600, tmux `research` or that worktree.**
- Work in a new worktree on the server (e.g. `.wt-speed`, branch `dig/speed` off main), with its own uvicorn on a free port (e.g. :8620) and the same `.env` (copy it, never print keys). Any frontend testing goes through a copy, never the public site.
- The server has 2 GB RAM. Check `free -m` before starting a second dig, and stop it when done.
- Run long jobs in named tmux, detached.

## Part 1: measure
Add timing logs (one line per stage: name, seconds, model calls, tokens in/out where available) across the whole `/brain` path: understand → find data/sources → fetch → compute → compose the answer → any extra passes. Run **6 questions of your own**, fresh, across different areas (data tables, article findings, comparisons, live-style claims). Report a table: each question × each stage, in seconds. Say where the time goes.

## Part 2: fix the slowest parts
Based on the numbers, pick the changes that cut the most time with the least risk. For example:
- run independent calls at the same time instead of one after another
- shorter outputs, or a smaller prompt for the slow step
- a faster model for steps that don't need the big one (still OpenAI-compatible, through settings)
- streaming the answer, so the first parts show while the rest is written
- caching repeated lookups within one question

Each change goes in its own commit. Re-run the same 6 questions after each one and compare time and answers side by side. Revert any change that makes an answer worse (lost sources, different numbers, a weaker verdict).

A backup FortyTwo key exists at `/opt/stats-workspace/.e2e/keys.backup.env` (about $1). Use it only if you need a second key for parallel calls, and say so.

## Don't
- Don't change :8600, the public site or main. The owner decides the switch.
- Don't touch the frontend look (another builder works there).
- Don't add paid services or new accounts.

## Report
The next numbered ops message, short:
1. the timing table before
2. what you changed (commits)
3. the timing table after
4. any answer differences
5. the exact steps to switch :8600 to the faster version, and to roll back
