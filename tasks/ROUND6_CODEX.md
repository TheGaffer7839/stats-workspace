# Round 6 (Codex): deploy round 5, fix the misread decimals, plain English + diagrams

Read `PRODUCT_RULES.md` (ops repo) first, especially rules 6 and 11. Owner said go for all three parts. Do them in order, and post a short ops message after each part.

**tmux safety:** always target sessions by exact name with `=`, e.g. `tmux kill-session -t =public`, `-t =breakpoint-public`. A prefix match typed into the wrong pane last round. Never send keys or Ctrl-C into `public`.

## Part A: deploy main 4e320fb to the public site
Follow `tasks/PUBLIC_DEPLOY_PROMPT.md` (branch `task/public-deploy`), with the same steps, fences and rollback. Changes:
- Deploy **main 4e320fb** (full SHA from `git rev-parse`). Build on the Mac.
- Public runs **5b056e3** now. Keep the old build as `.next-5b056e3`. Rollback restores it, `git reset --hard 5b056e3`, and its revision.
- `backend/breakpoint/` **changed** (new `paired` kind). After the code moves, restart only the `breakpoint-public` session (port 8711), the same way it was started, and check `/healthz` and one `/run`.
- Extra outside check: one A vs B question shows the butterfly chart, and Run the numbers draws a picture.

## Part B: the brain misreads escaped decimals
Some pages arrive markdown-escaped ("2\.715", "1\,234", "\-0\.5"). The brain's computed series reads "2\.715" as 2, so some answers carry wrong numbers. This is a correctness bug (rule 6), and the one allowed change to the frozen brain.
- Code: the live dig (`.wt-research`, detached at **e7d894d**, branch `dig/speed` on GitHub). Work in a new server worktree on branch `dig/decimals` off e7d894d. **Don't touch `.wt-research` or :8600 until the switch step.**
- Fix: unescape markdown escapes before any number is parsed or extracted, everywhere the brain reads numbers from page text. Change nothing about search, reading choices or verdict logic.
- Tests: unit tests for escaped decimals, thousands separators and negatives. Then run the full backend tests.
- Replay: replay the 12 saved answer inputs in `/opt/stats-workspace/.e2e/dig-speed/` with the fix off and on. Apart from numbers that were misread before, everything must match: numbers, sources, verdicts. Run 2 fresh questions on a separate port (e.g. :8620) about prices or rates with decimals, and confirm the decimals survive. Check `free -m` first, and stop the test server after.
- Switch: only if the replay is clean. Use the same steps as ops 136, with the commit swapped: in `.wt-research`, check it's clean and at e7d894d, `git switch --detach <fix sha>`, `tmux respawn-pane -k -t =research`, healthz. Keep the rollback ready (`git switch --detach e7d894d` + respawn). Push `dig/decimals` to GitHub.

## Part C: plain English + diagrams everywhere (frontend + `backend/breakpoint`)
Owner: "minimal plain text; any single place you can add a diagram is important."
- Every Run the numbers result: the picture first, then **one** sentence a person would say, in the measure's own units, saying who's higher and by how much, and whether it's a real difference or just a gap. Remove machine phrasing ("1 values", "middle", bare "Ratio: 0.931 times", "Gap: -0.472"). The working stays behind "Show the working", also in plain words.
- Everywhere else, sweep for text that could be a diagram: answer bullets, verdict notes, the reading card, live pages, the dig console. Turn it into a small visual (bar, gauge, dot, timeline, icon row) where it fits. Keep the remaining text short.
- Branch `ui/plain` off main (after Part A). Checks: lint, build, all frontend scripts, breakpoint tests. Preview (`.wt-ui`), both themes, desktop and mobile, 4 fresh questions of your own across different kinds, plus both live pages. Screenshots in `.e2e/presentation/round6/`.
- Merge to main and push. **Don't deploy Part C.** The owner gives that go.

## Don't
- Don't change the dig beyond Part B's unescape fix.
- Don't touch README or submission docs, and never show post text or usernames.
