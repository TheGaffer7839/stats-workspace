# Task: sniffer reach, second pass (one bounded pass)

Read `tasks/SNIFFER_REACH_PROMPT.md` first. Every rule, fence and limit in it still applies. This pass improves your commit 20204d5 on this branch (`task/sniffer-reach-2`, which starts from it). Work and push only here.

## What the live test showed
We ran your version and the current live sniffer one after the other, on six claims neither had seen, from different areas of life.

| | Your version | Live version |
|---|---|---|
| Cards in total | 11 | 13 |
| Claims with 3+ cards | 2 of 6 | 1 of 6 |
| First card | 18 to 54 s | 19 to 26 s |
| Cost per claim | about $0.022 | about $0.019 |

**What works:** it really does step outward now. Several cards came from one step beyond the claim, in the same area of life, and they were the kind the owner wants. Keep the planning by directions, the 59 s clock, the 4 model slots and the post filter.

**What failed:**
1. **Counts from listings.** Some cards compared how many entries a directory, a "list of …" page or a profile page happened to have, for one place against another. That measures the page, not the world. Reject any measure that is a count of entries on the page itself.
2. **One-off trivia with no link back.** Some cards set two places against each other on a measure only loosely tied to the claim, with nothing about change and nothing the reader could carry back to the claim. A card must show a **change over time**, or a **gap between groups or places that the claim itself is about**, and its link back to the claim must be one plain step.
3. **Too few cards.** Most drops were "only repeats the claim", "dull", "names a place its figures do not cover" and "unsupported numbers in prose". The first two are fine. The last two mean the planner or reader produced finds the checks then threw away. Make the reader and the suggest step agree with the checks before they run, rather than loosening any check.
4. **The first card came late.** Twice it came after 45 s. The live version stays near 20 s because it suggests from the first finds while the rest are still read. Get the first card within about 30 s.
5. **The world datasets are gone.** The live version loaded a few World Bank / Our World in Data series for the neighbouring measures (`data.collect` in the old `_datasets`). Those gave reliable time series. Bring that path back, or an equivalent through `tools.search` catalogues, so each run has at least one solid series to suggest from.

## Done means
On new claims across different areas, compared with the live version:
- **at least as many cards in total**, and more claims with 3 or more cards
- **no** cards built on counts of listings, and every card shows a change over time or a gap the claim is about
- at least one card per claim, where any exist, that is clearly one step outside the claim's own subject
- first card at about 30 s or less, the run finished by about 60 s, at most $0.03 a claim
- every figure still traceable to its page, by the same checks

## Fence (unchanged)
- Change only `backend/sniffer/sniffer.py` and `backend/sniffer/test_sniffer.py`.
- Keep the public interface, `BUDGET_USD = 0.03`, `MAX_SHOWN = 5`, `figures()` and the label-proximity check.
- Use no claim, product, company, country or example wording in the code or the prompts. Work on the method, never on examples.
- One pass. If something blocks you, stop and say so.

## What to send back
Push to `task/sniffer-reach-2`. Then post a short note, under 15 lines, to the private ops repo (TheGaffer7839/breakpoint-ops) as the next numbered file in `messages/`: what changed and why. Make sure `DIG_PATH=backend/ python backend/sniffer/test_sniffer.py` passes. We run the live A/B again.
