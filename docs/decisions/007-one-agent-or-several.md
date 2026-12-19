# 007: One agent or several?

**Context:** M5 built the multi-agent pattern: a planner, a reader that alone sees raw documents and free text, an executor and a verifier. The rule was fixed before the run: multi ships only if the pass-rate difference interval lies above zero.

**Options:** ship the single agent (one ReAct loop); or ship the multi-agent pattern (planner, reader, executor, verifier).

**Evidence:** `results/ablation/summary.json` (claim `m5.ablation`): 24 dev cases × 2 live runs per arm, the same seeds.
- Single: pass 0.63, recall 0.72, precision 0.83, wrongful 0.02, $0.0106 and 81 s a conversation.
- Multi: pass 0.40, recall 0.55, precision 0.65, wrongful 0.00, $0.0123 and 97 s a conversation.
- Difference (multi minus single), mean over shared cases: -0.23, 95% interval [-0.46, 0.00].

**Decision:** one agent. `Settings.pattern` stays `single`. Multi isn't removed: the reader's isolation of free text is still the design for M7's defences when `TELLER_PATTERN=multi`.

**What would change it:** a multi-agent pass rate whose difference interval lies above zero, for example after the planner's prompt improves under M8's prompt search.

**Cost of being wrong:** the single agent reads raw documents and free text itself, so prompt injection is handled by M6's gate and M7's guards, not by reader isolation.
