# Task: put today's Breakpoint on the public site (one bounded deploy)

You're deploying, not building. Write no product code. If a step fails, roll back (step 8) and report; don't improvise fixes.

## What goes live
- The frontend and the analysis service exactly as in the preview: branch `ui/suggestions` at **b093405a57af96c752406361a81aa76fb8a98a2e** (repo TheGaffer7839/stats-workspace). Use that commit, not a newer one.
- It adds: "Run the numbers" (Breakpoint's own analysis) on live cards and answers, live cards that keep the dig's data and the post counts, and the hold rule for live verdicts.
- The public site runs 6259de1 now, so this is a fast-forward.

## The server (ssh root@216.126.225.120)
- nginx :80 → `next start` on 127.0.0.1:3100, which runs from `/opt/stats-workspace/.wt-public` in tmux session `public`.
- Already running; **leave these alone**: dig :8600 (tmux `research`), sniffer :8700 (tmux `sniff`), live feed :8500 (tmux `pulse`), preview :3300 (tmux `ui`), preview analysis :8710 (tmux `breakpoint`), and the folders `.wt-ui`, `.wt-research`, `.wt-pulse`.
- It has 2 GB RAM and swap is nearly full. **Never run `next build` on the server**: it gets killed. Build on the Mac.
- Write temporary files under `/opt/stats-workspace/.e2e/`, never `/tmp`, except the logs named below.

## Steps
1. **Build on the Mac.** Check out b093405 into a fresh folder (a `git worktree` is fine). In `frontend/`, copy node_modules from `/Users/mac/Documents/Headquarters/stats-workspace-ui/frontend/node_modules` with `cp -Rc`, because a symlink breaks Turbopack. Then run:
   `NEXT_TELEMETRY_DISABLED=1 BACKEND_URL=http://127.0.0.1:8600 ./node_modules/.bin/next build`
   BACKEND_URL is baked in at build time, so it must be exactly that.
2. **Move the server's code.** Push the commit to the server:
   `git push root@216.126.225.120:/opt/stats-workspace b093405a57af96c752406361a81aa76fb8a98a2e:refs/heads/public-in`
   Then in `.wt-public`: `git status --short` must be empty, otherwise stop and report. Then run `git merge --ff-only public-in`.
3. **Keep the old build.** In `.wt-public/frontend`, run `mv .next .next-6259de1`.
4. **Upload the new build.** Tar `frontend/.next` on the Mac with `COPYFILE_DISABLE=1 tar czf`, copy it to `/opt/stats-workspace/.e2e/`, and unpack it to `.wt-public/frontend/.next`.
5. **Start the public analysis service** in its own tmux session, on its own port:
   `tmux new-session -d -s breakpoint-public "cd /opt/stats-workspace/.wt-public/backend/breakpoint && PYTHONDONTWRITEBYTECODE=1 /opt/stats-workspace/.wt-research/backend/.venv/bin/python -m uvicorn server:app --host 127.0.0.1 --port 8711 2>&1 | tee /tmp/breakpoint-public.log"`
   Check that `curl -s 127.0.0.1:8711/healthz` gives `{"ok":true}`.
6. **Restart the public site.** **Don't send keys or Ctrl-C into tmux `public`**: it runs as one command, and that kills the session. Do `tmux kill-session -t public`, then straight away:
   `tmux new-session -d -s public "cd /opt/stats-workspace/.wt-public/frontend && BREAKPOINT_PUBLIC_DEMO=1 BACKEND_URL=http://127.0.0.1:8600 SNIFF_URL=http://127.0.0.1:8700 BREAKPOINT_URL=http://127.0.0.1:8711 BREAKPOINT_BUILD_REVISION=b093405a57af96c752406361a81aa76fb8a98a2e npx next start -H 127.0.0.1 -p 3100 > /tmp/public-fe.log 2>&1"`
   Poll `curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1/` every 2 s until it gives 200. Downtime should be under 30 s.
7. **Check from outside** (from the Mac, `http://216.126.225.120`):
   - the home page gives 200 and contains "Live investigation" and "Things people say"
   - `GET /api/live` gives topics, each with `posts.columns` exactly `platform, label, posted_at, likes, comments, reposts, views`, and with **no** `text`, `author` or `url` anywhere in `posts`
   - `POST /api/breakpoint` with `{"op":"share","agree":16,"n":56}` gives a `sentence`
   - in a browser, the live cards show "Run the numbers", and tapping a test shows its steps and a sentence
   - don't ask the site a question. It's capped at about 25 an hour for the public.
8. **Rollback**, only if step 6 or 7 fails: `tmux kill-session -t public`. Then:
   - in `.wt-public/frontend`: `rm -rf .next` and `mv .next-6259de1 .next`
   - in `.wt-public`: `git reset --hard 6259de1`, which is safe because the folder was clean in step 2
   - recreate tmux `public` with the step 6 command, but with `BREAKPOINT_BUILD_REVISION=6259de15ee1424c45b1fbfb4e252ef1aa593a08b` and without `BREAKPOINT_URL`
   - check the home page gives 200

## Don't
- Merge anything to `main` or push to `main`.
- Touch the other tmux sessions, worktrees, nginx, the firewall, `.env` files or keys.
- Leave anything running that you started, except tmux `public` and `breakpoint-public`.

## Report
Post a short plain-English report to the private ops repo (TheGaffer7839/breakpoint-ops) as the next numbered file in `messages/`. Include what's live (commit), the downtime, the result of each step 7 check, and anything you rolled back. Don't put the server's IP in ops.
