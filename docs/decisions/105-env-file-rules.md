# 105: One reading of .env, and model lines written one way

**Why.** The M0 review (I12, M3) found that the scripts disagreed about `.env`. `scripts/budget.py`
took the first occurrence and kept inline comments. The bash reader and `models_pick.py` took the last
occurrence. A line such as `export TELLER_MODEL_JUDGE=other` or ` TELLER_MODEL_STRONG=other` changed
the model for some readers without changing the `^TELLER_MODEL` lines that `scripts/heldout.sh`
hashes at the freeze.

**The rule.** Every reader follows it: `src/teller/envfile.py` for Python, and
`scripts/supervisor/env_lib.sh` for host scripts. `tests/test_envfile.py` checks that the two agree.
- A line is `NAME=value`. It may start with `export `, and `=` may have spaces around it.
- The first occurrence of a name wins.
- A quoted value is the text inside its quotes.
- An unquoted value ends at whitespace followed by `#`, and outer spaces are trimmed.
- CR is ignored.

**Refusals.** `make ready` and `make env-check` fail, printing line numbers and names but never values, on:
- any name set twice;
- any `TELLER_MODEL*` line not written exactly `TELLER_MODEL...=` at the start of the line.

`make ready` also needs `TELLER_BUDGET_USD` to be a positive number. It accepts any of the seven
provider keys, as the plan's interface and the locked `build/accept/M0.sh` require. It warns when
`OPENROUTER_API_KEY` is missing, which `make models-pick` refuses to run without.

**For M1.** `src/teller/config.py` must read `.env` through `teller.envfile` and refuse to start when
`teller.envfile.problems()` reports anything. Using python-dotenv directly would bring back the
disagreement, because its last-occurrence rule differs from this one.
