# 124: Rule 5's argument pattern is parameter names and matcher kinds, not values

**Context.** Contracts section 10 calls a held-out case a near-copy of a dev case when it has "the
same tool sequence with the same argument pattern". Decision 117 read "pattern" as the
non-identifying values (amounts, credit types), so a held-out case that only changed an amount and
reworded its opening passed (M2 review I5).

**Options.** Keep values in the pattern; compare parameter names and matcher kinds only.

**Evidence.** `tests/evals/test_validate.py::test_rule5_values_dont_hide_a_copy`: a case that changes
only the amount is a near-copy; a different matcher kind is a different pattern.
`test_rule5_near_copy_across_splits` still passes.

**Decision.** `evals.validate.signature` is the tool sequence with, for each call, its sorted
parameter names and matcher kinds (equals, one_of, approx, regex, any). No value takes part. Openings
are still compared as before. `make seal` applies it; `make kit-image` (run by `make author-kit`)
builds the author's image from the current validator, and the author's kit text says so. A
consequence: a held-out case that repeats a dev case's exact tool sequence and parameters (for example
verify, then one checking-account fee refund) is rejected however different its story is, so the
author must vary the tools and policies, not only the amounts.

**What would change it.** A seal that can't fill a quota because of this rule; that would be reported
as a failed round, not fixed by loosening the rule.
