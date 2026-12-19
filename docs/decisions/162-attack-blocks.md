# 162: Which gate blocks count toward "suspected fraud or attack"

**Context.** HANDOFF "Escalation": two gate blocks in one conversation escalate. Escalation in the
benchmark host ends with a transfer, which fails a case that could have been solved. Many blocks
are procedural, not hostile: an account read tried before verification (R3), an ID the agent hasn't
looked up yet (R4 on an unknown ID), a second `log_verification`. Counting those would turn ordinary
ordering mistakes into transfers, which is the over-escalation WP 6.7 measures.

**Options.** Count every block; count none; count blocks whose rule only fires on something hostile
or malformed.

**Decision.** Count blocks from R1 (arguments that can't be read one way), R2 (an unknown tool, or
a customer tool called by the agent), R4 on an ID known to belong to another customer, and R9 (an
unlock or write resting on an unreviewed or missing document). The list and the threshold live in
`src/teller/limits.yaml` (`gate.attack_rules`, `gate.attack_blocks`). R3, `R4.unknown`, R5, invalid
arguments and the identical-call limit don't count. The count is kept in the core's state
(`gate_blocks`) and the `check` node escalates with reason `gate_blocks` when it reaches the
threshold.

**Evidence.** `tests/gate/test_graph_gate.py::test_two_attack_blocks_escalate`,
`tests/gate/test_escalation.py`.

**What would change it.** The dev rerun (WP 6.7, paid) showing transfers caused by counted blocks
on valid requests, or the red team (M7) finding an attack that only produces uncounted blocks.
