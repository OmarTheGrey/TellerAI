# 126: Rule 5 for sequences that carry no pattern

**Context.** Decisions 124 and 125 compare a held-out case's tool sequence, parameter names and
matcher kinds with each dev case's. Some sequences are the same for every case of their kind: a
refusal whose only required call is `log_verification`, a policy question whose only one is
`KB_search` with any query. Under the strict check every held-out refusal and policy question would
be a "near-copy", and the author would have to distort quota cases to pass. The coordinator ruled on
this on 2026-12-19.

**Options.** Keep the strict check for every sequence; exempt sequences that carry no pattern and
judge those by their opening.

**Evidence.** `tests/evals/test_validate.py::test_rule5_trivial_sequences_compare_openings_only` (a
verification-only case with another opening passes; the same with an overlapping opening fails; two
search-only questions with different openings pass), `test_rule5_values_dont_hide_a_copy` (a write
case that differs only in its amount still fails), and
`tests/evals/test_vault.py::test_kit_validate_lets_a_new_refusal_through`.

**Decision.** A sequence is trivial when every call is `log_verification` or a visible read tool
with no identifying parameter (names ending in id, name, email, phone, address, date of birth or last
4 digits). For a trivial sequence rule 5 decides by opening overlap alone. Every sequence containing
a write, a hidden tool or a lookup keeps the strict pattern check. The repo validator (`make seal`,
`make validate`) and the kit's `make validate` share the rule (`evals.validate.repeats`).

**What would change it.** Dev cases whose trivial sequences hide a real copy (the opening check is the
only guard for those).
