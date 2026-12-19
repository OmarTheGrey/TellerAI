# 125: The author's kit checks rule 5 against dev patterns it ships

**Context.** Decision 124 made rule 5 compare parameter names and matcher kinds, not values. The
case author never sees the dev cases, so before this a near-copy was found only at `make seal`, and
each one cost a seal round.

**Options.** Leave rule 5 to the seal; give the author the dev cases; give the author only what rule
5 compares.

**Evidence.** `tests/evals/test_vault.py::test_author_kit_ships_dev_patterns_not_cases` (24 patterns,
no dev IDs, no values) and `test_kit_validate_rejects_a_dev_pattern` (a case that only changes the
amount and rewords the opening is rejected, naming the dev pattern; a case with its own pattern is
not). On 2026-12-19, `make author-kit DIR=build/logs/scratch-kit-test/kit` and the kit's `make
validate` rejected such a case with "repeats dev pattern 7: log_verification(...) ->
transfer_funds_between_bank_accounts_7291(amount=equals, ...)".

**Decision.** `make author-kit` writes `dev_patterns.json`: for each dev case its pattern (tool
sequence, parameter names, matcher kinds) and its opening, and nothing else (no ID, value, script,
records or expected state). The kit's `make validate` runs rule 5 against it and names the dev
pattern a case repeats. The seal still runs rule 5 itself from the repo. `make kit-image` retries
the build without the cache when BuildKit reports a lost cached layer on this host, and the vault
targets resolve relative `DIR`/`FROM` to absolute paths before mounting them.

**What would change it.** Dev cases added or changed (the next `make author-kit` ships the new
patterns).
