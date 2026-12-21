# Deploy main 4d69485 to the public site (owner said go)

Public frontend now: ac511b8 in /opt/stats-workspace/.wt-public. Target: main 4d69485 (Pradeep's subtle brand + homepage changes; frontend only).
Follow the usual recipe (tasks/PUBLIC_DEPLOY_PROMPT.md on branch task/public-deploy): build on the Mac, never on the server.

Must do:
1. Build env at BUILD time (this broke questions for 30 min last time, see ops 145):
   BACKEND_URL=http://127.0.0.1:8600  SNIFF_URL=http://127.0.0.1:8700  BREAKPOINT_URL=http://127.0.0.1:8711
   plus whatever other production env the ac511b8 build used. Copy it exactly from that build.
2. Keep the current build as .next-ac511b8 for rollback.
3. Move .wt-public to 4d69485. Restart only tmux `public` (:3100) with its exact command (target `=public`).
4. Do NOT restart or touch: research (8600), sniff (8700), breakpoint/breakpoint-public (8710/8711), ui, nginx, certbot, .env files.

Checks on https://breakpoint.onchainroamers.tech (real browser):
- Page 200. New favicon is served. Homepage shows the new grid and headline. Light is the default and dark toggles. No purple.
- Ask one real question end to end. All calls 200, the answer and chart show.
- Logo goes back to a fresh home page.

Rollback: git reset --hard ac511b8 in .wt-public, put .next-ac511b8 back, restart `public`.

Report in breakpoint-ops as the next numbered message: build env used, check results, downtime.
