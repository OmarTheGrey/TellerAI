# 181: The threat model's form, and how its controls are checked

**Context.** WP 7.1 asks for `docs/threat-model.md` with the seven MAESTRO layers, likelihood and
impact, at least the cross-layer chain the hand-off names, and a control and a named test per
threat, with a check that each named test exists and passes.

**Decision.**

- The model's data lives in `docs/threat-model.controls.yaml`; `docs/threat-model.md` is its
  readable form. `tests/test_threat_model.py` checks the layers, the scores (integers 1 to 5), the
  chain through layers 2, 3 and 7 (and that each step's threat sits in that layer), that every ID
  appears on the page, and that every named test function exists in its file (by parsing the file,
  not importing it).
- "Passes" is checked by running them: `make threat-check` runs every named pytest test, and
  `make check` runs the whole suite anyway. Stack scripts under `tests/compose/` (sandbox, secrets,
  direct call) are named by path and run under `make check-compose`.
- Likelihood and impact are this project's judgement from the code as it stands, said so on the
  page. Measured attack results go in the page's last section from `results/redteam/summary.json`.
- Two chains are listed: the hand-off's (poisoned document, tool, bank server) and an injected
  record leading toward another customer's data.

**What would change it.** A control without a test would mean adding the test first, never
dropping the control from the page.
