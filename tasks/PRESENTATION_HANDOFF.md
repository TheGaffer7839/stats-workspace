# Handoff: finish the presentation pass (Claude Code)

Codex ran out of usage partway through `tasks/PRESENTATION_PASS.md` (this branch). Pick up where it stopped. Don't start over.

## Where it is
- Codex's work is on branch **`ui/presentation`** (13 commits on top of `ui/suggestions`, tip abbd904 or later). Work in your own worktree on that branch, and commit and push to it.
- Done, by Codex's account (check each one, don't trust it blindly):
  - section 0: suggestions wait for a completed answer
  - section 1: live claim page with a shareable link and scroll restore
  - section 2: first pass of the look (blue, ink, tabular figures)
  - section 3: offers built from the real test arguments
  - section 4: cutoff clamped, compare from real labels, animated order
  - section 5: chart marks linked to the adjust panel
  - the build and 18 frontend tests passed, and the live pages were checked on desktop and mobile
- Its last change, a local edit to a `<div …>` in the frontend, was declined and may never have landed. Check `git status` and the last commits. Anything uncommitted on Codex's side is gone.

## What's left
1. **Section 2, made futuristic.** Owner's words: "it needs to look futuristic, techy". Push Codex's first pass further, through the shared tokens, so every page changes together: a dark, instrument-panel feel, a glowing accent, monospace numbers, thin grid lines, a subtle scan/pulse on live data, and panels that light up on hover. Keep it soft and moving, never hard or static. No purple.
2. **Section 6** (whole-site pass) in PRESENTATION_PASS.md, if section 2 is done and checked.
3. Re-run the checks in PRESENTATION_PASS.md ("Checks before you report") on the preview (server localhost:3300, `.wt-ui`). Sync `ui/presentation` there the usual way: push it to the server under a `-in` ref, then `git merge --ff-only` in `.wt-ui`, or switch `.wt-ui` to it if the merge can't be a fast-forward. Afterwards say what `.wt-ui` is on.

## Rules
- Frontend only. The brain is frozen: no `backend/` changes.
- Never show post text or usernames.
- No merge to main and no public deploy. The owner gives that go.
- Don't touch README or submission docs.
- Report as the next numbered message in ops (TheGaffer7839/breakpoint-ops `messages/`): commits, what changed, the check results and screenshot paths.
