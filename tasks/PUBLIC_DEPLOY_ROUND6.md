# Deploy round 6 (main 08074a2) to the public site (Codex)

The owner said go. Same job as Round 6 Part A (`tasks/ROUND6_CODEX.md`), following `tasks/PUBLIC_DEPLOY_PROMPT.md` (branch `task/public-deploy`), with the same steps, fences and rollback. Only these change:
- Deploy **main 08074a2** (full SHA from `git rev-parse`). Build on the Mac.
- Public runs **4e320fb** now. Keep the old build as `.next-4e320fb`. Rollback restores it, `git reset --hard 4e320fb`, and its revision.
- `backend/breakpoint/` changed in round 6. After the code moves, restart only `breakpoint-public` (port 8711) the same way it was started, then check `/healthz` and one `/run`.
- Use exact tmux targets (`=public`, `=breakpoint-public`). Never send keys into `public`.
- Don't touch the dig (:8600, `.wt-research`) or the sniffer (:8700). Both just moved to new keys.
- Extra outside checks: Run the numbers leads with a picture and one plain sentence, and a live page shows the agreement bar.
- If it's quick, also set `NEXT_PUBLIC_BREAKPOINT_REVISION` at build time, so `/api/release` shows the SHA (ops 139).

Report as the next ops message, short.
