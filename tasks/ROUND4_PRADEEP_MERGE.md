# Round 4: bring in Pradeep's best parts, owner's look decisions (Claude Code)

Read `PRODUCT_RULES.md` (ops repo) first. Frontend only; the brain is frozen. Never show post text or usernames.

Base: **`ui/pictorial` (032b29f)**. Work on it, in small commits.
Source: **`pradeep/ui-craft` (955ab7c)**, Pradeep's branch, described in ops 132. Take pieces from it; don't merge it wholesale.

## Owner's decisions
- **No purple anywhere.** Not on the live investigation blocks, the claim cards, the hero ticker, or anything else. Pradeep's branch brings the purple pastel gradients back; leave them out.
- **Light is the default theme**, and the dark mode toggle stays in the header (saved, no flash). Both themes have to look finished.

## Take from Pradeep's branch
1. **Split-screen investigation workspace.** The left box holds Back, the question bubbles, the live dig console and the follow-up box. The right box holds the answer at full width, with an Investigating/Ready status. Keep everything from the pictorial pass (finding cards, source chips, number font) inside the right box.
2. **The Monid verified strip** under the verdict ("Monid verified · N runs · USD X.XX · View receipts", expanding the receipts) instead of the clutter at the bottom.
3. **Loading-only shimmer**, and cards that stay steady on hover.
4. **His 128 fixes:**
   - header `z-index`
   - `color-scheme` follows the theme
   - trust dots instead of the green first letter
   - "49% of 85 posts agree" spacing
   - table headers that don't wrap
   - `/source` units and `p < 0.001`
   - mobile tap targets of at least 40 px

   Where the pictorial pass already changed the same thing, keep the better of the two and say which.

## Checks
- Lint, build, and all 18 `frontend/scripts/`.
- Preview, with `.wt-ui` synced to your branch: both themes, desktop and mobile, 3 fresh questions of your own (at least one that returns findings from articles) and both live pages.
- `grep` the CSS for purple/violet/indigo hues and report zero.
- Screenshots in `/opt/stats-workspace/.e2e/presentation/round4/`.

## Then
- Merge into main and push main once the checks pass.
- **No public deploy.** The owner looks at the preview first and gives that go.
- Report as the next ops message, short: commits, what came from Pradeep, conflicts and how they were settled, the checks, and the main SHA.
