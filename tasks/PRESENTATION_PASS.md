# Task: presentation pass (frontend only)

Breakpoint's brain is frozen. Don't touch `backend/`, the dig, the sniffer, prompts or verdict logic. This pass is only about how the product looks and how it responds to clicks. Goal: it should feel like a live, interactive analysis tool, not a vibe-coded chat page. It stays soft and alive: motion, smooth transitions, nothing hard-edged or static.

Base: `ui/suggestions` (956a9e8 or later). Work on branch `ui/presentation`, in small commits. Rules for every change are in `PRODUCT_RULES.md`. Never show post text or usernames.

## 0. First: suggestions only after the answer
The "Worth checking next" cards still appear before there's an answer. That happens when Breakpoint stops to ask what the user meant (the "Before I look anything up" card), because nothing is loading at that moment. Show those cards only once an answer card is on screen, and never next to a question that hasn't been answered yet. The sniffer still starts at once in the background, and nothing changes in the brain.

## 1. Live investigation opens its own page
Today a live investigation card expands in place. Instead, a tap opens its own page (its own route, with a shareable URL, and Back returns to the list with the scroll position kept). The page gives each part room: the claim, what the crowd says (counts and shares only), the verdict with its hold note, the sources, and "Run the numbers" as the main interactive area. Keep the snapshot/hold behaviour exactly as it is: the page only reads it. Opening the same claim twice must show the same verdict and the same offers.

## 2. A new look: less purple, more instrument
- Replace the purple/lavender theme everywhere (buttons, bars, chips, badges, the hero number) with one strong, non-purple accent on dark ink and neutral greys. Keep green/red only for meaning (backs it / contradicts it).
- All numbers (big stat, bar values, test results, p-values, ranges) use a monospace or tabular-figure face, set heavier and tighter. Numbers should look measured, not decorative.
- Make the page feel more like a tool: clear panels, thin rules, small uppercase labels, live counters. Keep the existing motion: things still ease in.
- Do this through shared tokens/variables, so every page changes together.

## 3. Offers read as questions, and every offer is clickable
- Wherever Breakpoint offers a next check (the "Run the numbers" tests, follow-ups under an answer, adjust suggestions), word it as a direct offer to the user ("Would you like to …?"), built from the real labels and columns in that answer's data. No fixed example wording.
- Every offer, chip and card that looks clickable must do something when clicked: run the test in place, or start the follow-up. Remove anything that looks like a button but isn't one.
- Only offer what the data in hand can answer. If a label or column isn't in the data, don't offer it.

## 4. Adjustments must work
In the Adjust panel under an answer:
- The cutoff slider and number box are bound to the data's real range (min to max of the chosen measure) and step sensibly for its scale. Typing a value outside the range snaps it back into range. Apply visibly changes the chart.
- The compare row lets you pick from the labels actually in the data (a picker or autocomplete), not free text. Its button is always visible and enabled once a valid label is chosen, and it shows the comparison. Its title follows the data ("Compare day", "Compare player" …), not always "place".
- Order (highest/lowest first) re-sorts the chart with motion.
- The free-text tweak box stays, but if a tweak can't be applied it says why in one line, instead of failing silently.
- The panel's choices must come out the same each time the same answer is opened.

## 5. Make the chart itself interactive
Bars and points can be hovered (exact value) and clicked (highlight that item and use it as the compare pick).

## 6. Spruce up the whole site, not just the answers
Treat every page as part of the pitch: the landing page, header, "Things people say" claim browser, the ask panel and its side notes, the loading steps, the live investigation list and the Analysis lab. Each one gets the new look from section 2, with:
- **Landing:** a hero that shows the product working, not just a headline. Live numbers or a moving chart drawn from real live-investigation data, and one clear way to ask or pick a claim.
- **Ask page:** the left column shouldn't sit empty during an answer. Use it for the live progress of the dig (steps, sources found so far, elapsed time) in the instrument style.
- **Loading:** every wait shows motion and progress, never a blank area or a bare spinner.
- **Consistency:** the same spacing, radius, type scale and accent across all pages, with no leftover old-style components.
- **Mobile:** everything usable at phone width.
It should look like a finished product someone would pay for, and stay soft and alive.

## Checks before you report
- `cd frontend && npm run lint && npm run build`, plus the existing frontend scripts in `frontend/scripts/`.
- On the preview (server localhost:3300, `.wt-ui`, sync steps as in earlier tasks): ask 3 questions of your own choosing across different areas, and open 2 live investigations. Confirm sections 0–6 on each: nothing purple left, every clickable thing responds, adjust works, and reopening gives the same result. Desktop and mobile width.
- Screenshots of each into `.e2e/presentation/` on the server.

## Don't
- Don't merge to main and don't deploy to the public site. The owner gives that go separately.
- Don't edit README or submission docs.

## Report
Post to ops as the next numbered message: commits, what changed for each section, the check results and the screenshot paths. Mention anything you couldn't finish.
