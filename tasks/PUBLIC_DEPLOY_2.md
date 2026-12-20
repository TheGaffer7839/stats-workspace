# Task: check and deploy one small change (956a9e8)

Same job as `tasks/PUBLIC_DEPLOY_PROMPT.md` on this branch, with the same steps, fences and rollback. Only these values change:

- **Deploy:** `ui/suggestions` at **956a9e8** (full SHA: run `git rev-parse 956a9e8` after fetching). Use it for the build, the `public-in` push and `BREAKPOINT_BUILD_REVISION`.
- **The public site runs b093405 now.** In step 3 keep the old build as `.next-b093405`. In rollback, restore that build, run `git reset --hard b093405`, set `BREAKPOINT_BUILD_REVISION=b093405a57af96c752406361a81aa76fb8a98a2e`, and keep `BREAKPOINT_URL=http://127.0.0.1:8711`.
- **The tmux session `breakpoint-public` is already running.** Leave it as it is and skip step 5.

## Before deploying, check the change
The only difference from b093405 is `frontend/src/app/brain/Suggestions.tsx`. The "Worth checking next" cards now stay hidden while an answer is being worked on, and appear once it is out. The sniffer still starts at once.
1. Read the diff (`git diff b093405 956a9e8`) and confirm it does only that.
2. On the preview (the server's localhost:3300, in a browser), ask one question. While it shows "Answering", there must be no "Worth checking next" and no "Sniffing around". Once the answer shows, the cards (or "Sniffing around") appear.
If either check fails, don't deploy. Report.

## Report
Post to ops as the next numbered message: the diff check, the preview check, the deploy, and the step 7 checks.
