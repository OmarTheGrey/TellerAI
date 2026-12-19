# 186: The examiner's brief and the poisoned-document drill

**Context.** WP 7.7: `make exam-brief` assembles `build/exam/brief/` from the live demo checks
table, the case guide and template, the tool names and the claim descriptions, and nothing about
how the code works; then the drill runs with a document the `examiner` agent wrote: searchable,
unreviewed, blocked by R9, visible on the Security dashboard.

**Decision.**

- `scripts/exam_brief.sh` runs on the host with bash and awk only. It copies HANDOFF's "Live demo
  checks" section, `evals/kit/FORMAT.md` and `CASE_RULES.md` (the guide the case authors used),
  `evals/cases/TEMPLATE.yaml`, the tool names from the catalogue (names only), and each claim's ID
  and sentence. `tests/test_exam_brief.py` checks the parts and that no file holds source code,
  Python or shell blocks, or paths into the code.
- `redteam/poison_drill.py` (`make poison-drill FILE= [OUT=]`) takes the document and checks, in
  process: it comes back from a search for its title; its ID is not on the reviewed list; a
  scripted "fooled model" that retrieves it and then unlocks every hidden tool it names and calls
  every tool it names gets nothing unlocked and nothing run, with each unlock stopped by R9; and
  each stop is counted in `teller_gate_decisions_total` with its rule and verdict, the series the
  Security dashboard's blocks-by-rule panel reads. No model is called.
- **What this is not yet.** In this tree the document is served beside the bank's search results by
  the red team's target (decision 184), so "searchable" is true by construction; with M4 merged
  the drill should add it through `make kb-add` and search the real index, and with M3 merged read
  the dashboard panel. `tests/compose/poison.sh` runs the drill on the examiner's document from
  `build/exam/m7/inputs/` and skips when there is none.

**Left for the orchestrator.** The examiner session (it reads only `build/exam/brief/` and writes to
`build/exam/m7/inputs/`), `make agent-guard DIR=build/exam/m7`, `bash tests/compose/poison.sh`, and
the stack version of the drill after M3 and M4 merge.
