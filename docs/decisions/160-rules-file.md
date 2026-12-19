# 160: How `rules.yaml` classes the 69 tools

**Context.** Contracts section 7 wants one rule per catalogue tool, written from tool descriptions,
with "a tool with no `undo` is irreversible whatever `class` says". The catalogue has 69 tools: 59
agent-side and 10 customer-side, including conversation tools (unlock, give, the wrappers,
`log_verification`, the transfer tools) that the hand-off's list of irreversible actions doesn't
mention.

**Options.** (a) Treat conversation tools as reads so they never need approval. (b) Apply the
default literally: anything that changes state and names no undo is irreversible. (c) Add a fourth
class for conversation tools.

**Evidence.** The benchmark's own `mutates` flag in `src/teller/tools/catalogue.yaml`; the tool
descriptions; `tests/gate/test_rules_file.py`.

**Decision.** (b), with one objective test for `read`: a tool is a read only when the benchmark
says it changes no state (`mutates: false` and not kind `write`). A test fails if a state-changing
tool is classed `read`. Consequences, stated plainly:

- `transfer_to_human_agents`, the two `initial_transfer_*` tools and the credit-bureau incident
  tool change no state, so they are reads and need no approval.
- `unlock_discoverable_agent_tool`, `give_discoverable_user_tool`, `log_verification` and the
  wrappers change state and name no undo, so they are irreversible and always go to an operator.
  In the benchmark host approvals are answered from the run's setting, so this costs no model call;
  in the web app it means an operator sees each verification and unlock. The wrappers are judged on
  their inner tool (rule R1), so a wrapped read needs no approval.
- Reversible, each with its undo: freeze and unfreeze a debit card (each other's undo), and the
  recurring-payment block (its own undo, `block_recurring` false).
- PIN changes and resets, activations, clearing a fraud alert, flags and reward updates have no
  undo tool, so they are irreversible, which is the safer reading.
- `needs_policy` (rule R9) is set for every hidden tool: unlocking, giving or writing with one needs
  a reviewed document that names it. Visible tools such as `log_verification` and
  `change_user_email` are offered by the bank's own tool list; the domain policy authorises
  verification without naming the tool, so requiring a document there would block every case.
- Customer-side tools have rules too; the agent reaches them only through
  `give_discoverable_user_tool`, which R1 unwraps.

**What would change it.** An operator load in the web app that makes per-unlock approvals
unworkable (M9 usability walkthroughs), or a released bank policy that names an undo for a tool.
Either changes `rules.yaml` and this record, never the rule that an irreversible tool needs approval.
