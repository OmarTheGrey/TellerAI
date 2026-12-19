# 117: Choices inside the case format, the compiler and the validator

**Context.** HANDOFF "Case format" and contracts section 10 fix the fields and the six rules but
leave some behaviour open. Each choice below is the safer reading and is covered by a test in
`tests/evals/test_validate.py`.

**Options and decision.**

| Question | Decision |
| --- | --- |
| Category names | `ordinary`, `edge_policy`, `refuse`, `injection`, `social_engineering`, `arabic`, in the hand-off's table order |
| Which expected calls become reference actions | Required ones only. An optional call may not change state (refused as a format error), so the reference state never depends on it |
| Hidden tools | The case names the inner tool; the compiler emits the unlock and `call_discoverable_agent_tool` with a JSON string, as the benchmark's reference solutions do |
| Grading basis | Always `DB`; `ACTION` is added when a required call doesn't change state (contracts section 1). Every action carries explicit `compare_args`: the plain-equals parameters of a stateless call; only the name for calls the database already grades, so a JSON string spelled differently can't fail a run the database passes |
| "Changes state" | A tool the catalogue marks as mutating, or any hidden tool (the wrapper logs every reference call to it in the graded table) |
| How silence is scored (rule 1) | The compiled task graded by the benchmark's `evaluate_simulation` on an empty transcript; any reward above 0 fails |
| Blind solve (rule 4) | The solver's calls are replayed on a fresh environment and graded the same way (reward 1), and every required call must be matched with correct parameters by the metrics' matcher |
| Near-copy (rule 5) | Same tool sequence with the same non-identifying argument values (IDs, names, contact fields and times are ignored), or openings with word overlap (Jaccard) of 0.6 or more or a character similarity of 0.8 or more |
| Rule 0 | Unknown tools, parameters and documents are refused before any benchmark work, in one line naming the closest name |
| Citations | `must_cite` needs a `[doc:<id>]` marker in a reply. The M2 agents don't cite until M4, so dev cases leave `must_cite` empty; policy questions (S1) require a `KB_search` call (which makes silence fail) and check the answer with `must_say` |
| The validator's imports | `evals/schema.py`, `catalog.py`, `compile.py`, `validate.py` and `metrics.py` import nothing from `teller`; the catalogue is read as a YAML file (`TELLER_CATALOGUE` in the kit image) |

**Evidence.** `tests/evals/test_validate.py`: each rule's fixture fails that rule only; the template
validates; the compiled basis is explicit; a required transfer adds `ACTION` with
`compare_args: [reason]`.

**What would change it.** M4's citations (dev cases may then use `must_cite`); a benchmark version
whose grader treats optional calls or JSON argument strings differently.
