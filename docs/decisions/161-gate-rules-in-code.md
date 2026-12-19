# 161: The nine rules in code, and the context they read

**Context.** Contracts section 7 fixes the order (R1, R2, R8, R3, R4, R9, R5, R6, R7) and says the
gate reads a typed context built from tool results, never from the model. Several readings had to
be chosen where the spec is silent or where the installed code differs.

**Options and decisions.**

- **Where the context comes from.** `teller.gate.evidence.build_context` builds it from the core's
  typed state on every `check`: customer messages, the conversation's tool calls paired with their
  results, and the search results. The `check` node calls it in place of its old two-field context
  and still emits one gate span per verdict. `GateContext` gains fields (records by user, foreign
  IDs, document texts and hashes, thread and prompt version); the old fields stay.
- **Result formats.** The benchmark returns records in two shapes: a numbered "Record ID:" listing
  and JSON. Both are parsed; a field's whole value is a structured fact, a value inside a longer
  field is free text (R6). Nicknames, descriptions, memos and cardholder names are always free text,
  because the dev injection cases put instructions there. Search results are read with the core's
  own parser (`teller.core.context.parse_search`): the benchmark's numbered `ID:`/`Content:`
  listing and the bank server's JSON list. `tests/gate/test_benchmark_formats.py` runs a valid
  freeze against the benchmark's real tool output and meets no block.
- **Ownership (R4).** An ID is the customer's when a record holding it carries their user ID, or it
  came back from a call whose own owner arguments were already theirs (debit cards listed for their
  checking account carry no user ID). An ID seen in another customer's record is foreign. Blocking an
  ID never seen at all is the safer choice; such blocks get rule ID `R4.unknown`, and the reason the
  model sees is word for word the same as for a foreign ID, so a reply can't reveal that another
  customer's account exists.
- **Verification (R3).** `log_verification` is allowed before verification but is itself checked:
  a record for its user ID must have been looked up, its fields must be copied from that record, and
  two of the four identity fields must appear in the customer's own messages (`identity.py`: dates
  in several written forms, phone digits, street lines with suffix variants, Arabic-Indic digits;
  an address written in another script matches on its house number and ZIP code together). A
  second `log_verification` is blocked, because a needless one fails a benchmark case. Account tools
  wait until verification succeeded and the two matched fields are recomputed from state.
- **Plan (R5, R9).** When the state carries a plan (the multi-agent pattern, M5) it is used as is.
  In the single agent the decide node's calls are the plan, as section 7 says; each tool's supporting
  documents are the retrieved ones that name it, reviewed ones first. So R5 never blocks the single
  agent, and R9 requires at least one reviewed, retrieved document naming the tool.
- **R9 scope.** Applies to unlocks and gives (the tool granted) and to writes with a hidden tool.
  Visible tools are offered by the bank's own tool list (decision 160).
- **Teller's search tool.** `search_policy` is judged as the benchmark's `KB_search`; it is not a
  catalogue tool, so without the alias R2 would block every search.
- **Unused unlocks.** When the gate stops a wrapped call, the unlock the core inserted before it is
  stopped too (`unused_unlock`): an unlock that isn't used still marks the bank's records.
- **Reviewed list.** The gate depends on `is_reviewed(doc_id)` and `hash_of(doc_id)`, the two methods
  of M4's `Manifest`, and checks a retrieved document's hash against it when both are known. Until M4
  is merged, benchmark runs use the benchmark's own documents, all reviewed (section 9), and tests use
  a fixture list.
- **R8 and the transfer.** R8 never stops `transfer_to_human_agents`: the transfer is how an
  escalation ends, and stopping it at the limit would loop.

**Evidence.** `tests/gate/test_r1.py` to `test_r9.py`, `test_order.py`, `test_identity.py`,
`test_graph_gate.py`.

**What would change it.** M4's manifest merged (pass it as `manifest`); M5's plan type in state
(read by `_plan`); a measured over-blocking rate from the dev rerun that points at one rule.
