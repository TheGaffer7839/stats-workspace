# Task: give Breakpoint's sniffer a better way of reaching out (one bounded pass)

## What Breakpoint is
Breakpoint takes things people believe and checks them against real data. When someone types a claim, a part called "the dig" checks the claim itself. At the same time a second part, **the sniffer**, looks *around* the claim and offers a few short "worth checking next" cards. Each card is a question backed by two real figures that the code worked out from a page.

Repo (public): https://github.com/TheGaffer7839/stats-workspace, branch `task/sniffer-reach` (work and push on this branch only).
The sniffer is `backend/sniffer/sniffer.py` (about 290 lines). Read it all, plus `backend/sniffer/test_sniffer.py`, plus `backend/dig/tools.py` and `backend/dig/llm.py` so you know what tools it can call.

## The problem
The sniffer doesn't reach far enough. In real runs it gathers 8 to 24 figures but shows only 1 to 4 cards, because most figures are about the same thing as each other or as the claim. Its log says why it drops them, most often first:
- "same idea as a better one" (by far the most)
- "only repeats the claim"
- "dull"

It digs in the same hole as the claim instead of stepping outside it.

## What the owner wants (the method, in his words)
"It's not about the claim, it's about the mechanism." The sniffer's job is to **go outside the claim, stay in the same category of life, but stay bounded.**

So the way it thinks has to change, not its answers to any one claim:
1. **Step outward from the claim** to the things that surround it in its category: who makes or supplies it, the market and companies behind it, its prices and costs, money and the wider economy, rules, the people who use it, and where people talk about it. Then go one step further from there when that looks promising.
2. **Find a number that moves** out there, a published series or table over years, places or groups.
3. **Turn it into a statistical next question** that the figures in hand can answer, one that relates the outside number back to the claim's world (a change, a gap, a comparison, two things moving together, never "one caused the other").

You decide how to build this. Some starting points, none required: ask the model for outward "steps" (from the claim to a related thing to a measure) instead of flat neighbouring measures; make it spread across different directions on purpose so the finds don't all bunch on one idea; use the structured sources already in `tools.py` (World Bank, OWID, FRED for money and the economy, Wikipedia) alongside web search; let the second round follow up on the steps that found figures.

## Rules that override anything above (from the owner)
1. **General, never specific.** It must work for ANY claim in ANY area of life. No claim, product, company, country or example wording may appear in the code or the prompts. **Work on the method, never on examples.** Don't tune it to a few test claims.
2. **Teach it how to look, don't tell it where.** No fixed list of sites or endpoints per topic.
3. **Python computes every number.** The model plans, picks and explains, but never invents data or numbers. Keep `figures()` and the checks that each value sits beside its label on the page. Don't loosen them.
4. Posts from forums or social sites (Reddit, Quora and the like) may be read only as input. **Never** put post text or usernames into a card.
5. Missing or thin data is fine: fewer cards beats made-up ones.

## Fence (hard limits)
- Change **only** `backend/sniffer/sniffer.py`. You may add tests to `backend/sniffer/test_sniffer.py`. Touch nothing else: no new packages and no changes to `dig/`, `server.py` or the frontend.
- Keep the public interface exactly as it is: `Sniff(claim)`, `.run()`, `.view()` returning `{state, finds, suggestions}`, and the same fields on each suggestion. The website reads these.
- Keep `BUDGET_USD = 0.03`, `MAX_SHOWN = 5`, and the `Budget` object on every paid call. At most 2 rounds of searching. The first card should still be able to appear within about 30 s, and a whole run should finish in about 60 s.
- At most 4 model calls running at once (the key is shared with the dig).
- A failed sniff must never raise. It stops quietly, as it does now.
- One pass. If something blocks you, stop and say what. Don't refactor the rest of the file, and don't rename things you don't need to.

## What "done" means
We'll run your version on the server with claims you have never seen, across different areas of life. It's done when most claims get **at least 3 cards about different things**, at least one of which is clearly **outside** the claim's own subject but still in its world, within the time and budget limits above, with every figure still traceable to its page.

## What to send back
1. The complete new `backend/sniffer/sniffer.py`, the whole file and not a diff.
2. Any added tests for `test_sniffer.py`, as the complete file.
3. A short plain-English note, under 15 lines: what you changed in the method, why it reaches further, and anything you weren't sure about.

You won't have the API keys, so you can't run it live. Make sure `python backend/sniffer/test_sniffer.py` (with `DIG_PATH` set to `backend/`) still passes, and leave the live test to us.
