# Round 3: deploy main, then make Breakpoint pictorial (Claude Code)

Read `PRODUCT_RULES.md` in the ops repo first, especially new **rule 11: as pictorial as possible**. That's the owner's UI must.

## Part A: deploy main to the public site (owner said go)
Follow `tasks/PUBLIC_DEPLOY_PROMPT.md` on branch `task/public-deploy`, with the same steps, fences and rollback. Only these values change:
- Deploy **main at 5b056e3** (full SHA from `git rev-parse`). Use it for the Mac build, the `public-in` push and `BREAKPOINT_BUILD_REVISION`.
- The public site runs **956a9e8** now. In step 3 keep the old build as `.next-956a9e8`. Rollback restores that build, `git reset --hard 956a9e8`, and the revision variable to 956a9e8's full SHA. Keep `BREAKPOINT_URL=http://127.0.0.1:8711`.
- Step 5: tmux `breakpoint-public` is already running. If `backend/breakpoint/` didn't change between 956a9e8 and 5b056e3, leave it alone. If it did, restart only that session the same way and check `/healthz`.
- Step 7, extra checks from outside: the light/dark toggle works, the live blocks show, and one live page opens with its post charts.
Post the result to ops as its own short message before starting Part B.

## Part B: pictorial pass (branch `ui/pictorial` off main; no deploy)
The owner's point: Breakpoint is meant to be interactive. Text-heavy views get turned into visuals. Text supports the picture, never the other way round.

1. **"Show the numbers" / findings tables become visual cards.** Today a findings answer becomes a monospace table of long sentences, with a squeezed column wrapping one letter per line. Instead, each finding is a card:
   - its figure big, in the number font
   - a small bar or dot, placed against the other findings' figures when they share a unit
   - the side (for/against/mixed) as a coloured badge
   - the source as a chip
   - the sentence shortened, with the full text one tap away

   When several findings give the same measure (several estimates of one figure), show them together as one visual (a range strip or dot plot of the estimates, labelled by source) above the cards. The raw table stays behind a "rows" toggle.
2. **Everywhere else, the same rule.** Go through the answer types, the live pages and the reading/clarify card. Anywhere a block of text or numbers could be a small chart, gauge, bar, icon, badge or timeline, make it one. Reuse the existing chart components and shared tokens, in both themes.
3. **Make the answer layout itself prefer visuals.** If a model prompt picks the OpenUI answer layout or components, add the pictorial rule to that prompt only: prefer charts and visual components, keep prose short. Don't change what the dig fetches, the numbers or the verdicts (the brain is frozen). If no such prompt exists, do it in the frontend's layout choice and say so.
4. **Pradeep's list from ops 128**, small CSS fixes:
   - white-on-white buttons, if any are left
   - header `z-index`: cards float over the logo on scroll
   - `color-scheme` follows the theme
   - "Enough data" with only the first letter green
   - `49%of` on mobile
   - `/source` (`/demo`) unit spacing, `p = < 0.001`, and the logo dot
   - mobile tap targets of at least 40 px

   Before starting, check ops for any message from Pradeep saying he took some of these, and skip those.

## Checks and report
Lint, build, and all 18 `frontend/scripts/`. On the preview, use both themes, desktop and mobile, 3 questions of your own (at least one that returns findings from articles rather than a data table) and both live pages. Screenshots into `/opt/stats-workspace/.e2e/presentation/round3/`. Push `ui/pictorial`. **No merge and no deploy.** The owner looks first. Report as the next ops message, short.
