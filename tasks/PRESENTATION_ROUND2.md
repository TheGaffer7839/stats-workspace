# Round 2: owner's fixes, then main (Claude Code)

Owner tried ui/presentation (36eb77b) on the preview and loves it. **We publish within 2 hours** (ops 127), so keep every change small and safe. Work on `ui/presentation` in small commits. Frontend only; the brain is frozen. Never show post text or usernames.

**First, free memory (owner approved).** The server's swap is full. Stop the two old backends that nothing uses anymore:
- `:8000`, uvicorn pid 4111745: the original backend
- `:8400`, uvicorn pid 36549: the old lead brain

The UI chat checked that nothing depends on them. Both sites run with `BACKEND_URL=http://127.0.0.1:8600`, nginx doesn't point at them and nothing is connected to them. Stop each by its pid (`kill <pid>`). Don't kill any tmux session (`stats` holds other windows) and touch nothing else. Afterwards confirm the public site, the preview and :8600/:8700/:8711/:8500 still answer, and report `free -m` before and after.

Then do these in order. If time gets short, stop after the item you're on and report.

1. **Light/dark switch.** Add a visible toggle in the header. Dark is the new look. Light is the previous light look, done through the same shared tokens so every page switches together. Remember the choice (localStorage), and don't flash the wrong theme on load. The accent stays non-purple in both.
2. **Thin data is a warning, not an error.** On the live investigation pages, "Breakpoint analysis is not reachable yet" shows when a claim's data is thin. First confirm whether that's the real cause, or whether the analysis service isn't being reached. If it's thin data, show a clear, calm thin-data note instead ("Not much data on this one yet, so read this with care"), plus whatever can still be shown. If the service is unreachable, fix the wiring and say what it was.
3. **Live investigations on the landing page:** bigger and split. Go back to the earlier idea of separate blocks, one per claim, each with room for its numbers and verdict. Keep it above "Things people say".
4. **Hover bug:** hovering the "Analysis lab" link/bar in the header turns it blank white. Fix it in both themes.
5. **While it's answering, show what's happening.** Use the dig's real steps and data, animated: blocks or pieces assembling as each step finishes, sources ticking in, and so on. Nothing fake or made up.
6. **Live investigation pages show more of the result visually:** charts of what the data and the posts say (counts and shares only), not just text.
7. **Card swipe:** fast repeated swipes on the claim deck get stuck. Let quick swipes queue or go through without a cooldown. Keep the physics the owner loves.

## Then
- Checks: lint, `npm run build`, all `frontend/scripts/` tests. Then on the preview (sync `.wt-ui` the usual way): both themes, desktop and mobile, 2 questions of your own, and both live pages. Screenshots into `/opt/stats-workspace/.e2e/presentation/round2/`.
- **Merge to main** once the checks pass (the owner said "push it to the main"). Push main.
- **No public deploy.** The owner looks first and gives that go separately.
- Report as the next numbered ops message: commits, each item done or not, checks, the main SHA. Keep it short.
