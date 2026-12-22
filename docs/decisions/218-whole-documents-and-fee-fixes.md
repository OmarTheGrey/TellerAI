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

## Result
**0.933 [0.875, 0.975]**, 112 of 120 (`results/v218/fresh_gate/`, claims `c218.again.*`), against 0.692 in the first
run: +0.242 [0.108, 0.383], paired by case.

| Run | S1 Policy | S2 Card | S3 Fee | S4 Closure | S5 Ineligible |
| --- | --- | --- | --- | --- | --- |
| v009, first run | 92% | 92% | 36% | 48% | 80% |
| v012, after the fixes | 96% | 96% | 100% | 84% | 90% |

- $0.0091 a conversation and 35 seconds, against $0.0083 and 54. The gate blocked no expected call.
- 2 of 120 runs made a wrongful action, against 4.
- **The 8 failures:** three closures that added a reason or lost a step, one closure reason not logged, two limit
  requests declined for the wrong reason, one handover not made and one turn over the time limit.

**Search in the app.** On the 35 test queries (`make retrieval-pages`, claim `c218.product_pages`), a key document
reaches the agent for 0.80 of queries with product pages against 0.69 without, and for 0.96 against 0.85 of the 27
English ones. The report said the app used the dense retriever. It doesn't: the bank server has no internet
(decision 144), and the planned move of search into the web host was never made. The report now says so.

## What would change this
A second fresh set. It is the only way to learn how far these fixes carry.

## Not changed
No grader, expected call, split, case or threshold. No held-out case was opened.
