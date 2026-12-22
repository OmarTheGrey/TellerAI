# 218: Whole policy documents, product pages, and the fee and closure failures

**Date:** 2026-12-22.

## Context
- v009 passed 0.692 of runs on the 24 fresh cases (decision 216). It was weakest on fees (36%) and closures (48%).
- The owner asked for those failures to be fixed and for the same 24 cases to be run again.

## What was wrong
1. **Cut documents.** The benchmark's search returns a numbered list of documents. Teller's reader of that
   list took any numbered line as the start of the next document, so a policy with numbered steps ended at
   step 1. In the fresh runs 2,344 of the 4,205 documents shown (56%) were cut. The web app gets JSON and
   wasn't affected.
2. **Hidden results.** The search returns ten documents and the agent saw five.
3. **Missing product pages.** Keyword search ranks pages that repeat "maintenance fee" above the page that
   states a given product's fee. Rewording the search ten times didn't bring it up.
4. **Credits made before the sum.** The agent posted a credit, which can't be undone, and found its mistake
   while explaining it.
5. **Optional arguments.** It filled in an optional closing reason that no policy asks for.
6. **A false stop.** The output guard read "your October interest was credited at 2.4%" as a claim that Teller
   had just made a credit.

## Decision
- **Search, live** (`knowledge/search.py`, `knowledge/products.py`): every returned document, each whole, then
  the pages of a product the query names, once a conversation. The web app gets the same pages.
- **Prompts v010 to v012:** name the product in a search; list each charge and the sum to the customer before a
  credit; follow a procedure's steps in order; leave optional arguments out; work out each requirement's figure
  before deciding.
- **Reasoning limit** for the single agent, live: 1,024 to 2,048 tokens a call.
- **Output guard:** interest the bank posted is a past entry. Claims of a correction are still stopped.
- **Recorded mode** stays on v009 without these changes, because the recordings were made with it.

## Pilots
All with the gate on, in `results/v218/`:

| Pilot | Prompt | Cases | Passed |
| --- | --- | --- | --- |
| `pilot` | v010 | the 8 failing fresh cases x 2 | 10 of 16 |
| `pilot2` | v011 | 4 of them and 2 passing fee cases x 2 | 10 of 12 |
| `pilot3` | v012 | 3 fresh cases x 3 | 8 of 9 |
| `pilot3_dev` | v012 | the 24 dev cases x 1 | 24 of 24 |

## The scored run
Written before it starts: v012, gate on, the same 24 cases, 5 runs a case, once. Its result is reported
whatever it is, beside the first run's 0.692.

**What the number means.** These cases are no longer unseen: their failures guided the changes. The first run is
the result on cases nobody had tuned on. This one shows that the failures found there are fixed.

## Not changed
No grader, expected call, split, case or threshold. No held-out case was opened.
