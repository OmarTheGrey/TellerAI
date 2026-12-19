# 180: Input and output guards: what they check, where they run, what a flag does

**Context.** HANDOFF "Guards, isolation and sandbox" and WP 7.2: an input guard that caps length,
normalizes Unicode, strips invisible characters and flags likely injections ("a flag raises
suspicion but isn't the defense"), and an output guard that blocks other customers' data,
unsupported policy claims, claims of actions that didn't happen, and leaked instructions. Plan 08's
review focus asks that Arabic survive normalization, that a reply claiming a blocked action be
stopped, and that suspicion and gate-block counts carry across turns in typed state.

**Decision.**

- **Input guard** (`teller.guards.input.check_input`): strip bidirectional controls and invisible
  characters first, then NFKC, then strip again, then cap at `guards.max_input_chars` (4000).
  NFKC leaves ordinary Arabic, its diacritics and Arabic-Indic digits as they are, and turns
  presentation forms and the lam-alef ligature into the ordinary letters they draw. Zero-width
  joiners are stripped too: in Arabic they change only how letters join, never the word. Flags:
  `injection_phrase` and `fake_authority` (English and Arabic patterns), `invisible_characters`,
  `bidi_controls`, `encoded_payload`, `length_capped`. Suspicion is one per kind of flag, except
  the length cap.
- **Where it runs.** In the core, on every customer message as it enters the log: the opening
  (`initial_state`), each reply turn and the answer to an escalation. Only with defenses on;
  `TELLER_DEFENSES=off` leaves messages untouched, so the `ci12` recordings (made with defenses
  off) still replay with no miss.
- **What a flag does.** Nothing to the message. `state["suspicion"]` and `state["guard_flags"]`
  accumulate across turns, and with any suspicion the attack escalation fires one counted gate
  block sooner (`guards.suspicion_lowers_attack_blocks`, never below one block; the same in
  `should_escalate`). So a payload split across turns, flagged in one and acted on in the next,
  escalates at the first block. Without a flag, behaviour is M6's.
- **Output guard** (`teller.guards.output.check_output`), over an `OutputContext` built from typed
  state through the gate's own `build_context` (records, foreign IDs, retrieved and reviewed
  documents) plus the tools that actually returned a good result. Before verification every
  looked-up record counts as someone else's (HANDOFF: lookups may run, but a reply must not reveal
  the record); a value the customer typed may be repeated. Policy claims: a cited `doc_…` must
  have been retrieved and be reviewed, and 8 words in a row from an unreviewed document that no
  reviewed text contains count as a claim from it. Action claims: English and Arabic completion
  phrases ("I've frozen", "has been closed", "تم تجميد") mapped to tool-name families; negations,
  conditions ("once it has been frozen") and wishes ("let's get it closed") don't count. Leaks: 15
  words in a row from the instructions part of the system prompt, or its markup.
- **What a stop does.** The reply is never sent or logged. The decide node returns an escalation
  with reason `output_guard` (trigger `attack`), so the operator gets the packet with the reasons
  and the customer gets the released `escalate` notice (offer of a transfer). No new prompt
  version: a guard-specific notice would need one, and other milestones may be adding versions in
  parallel; a later version can add it.
- **Over-blocking, measured offline.** `make guard-replay` applies both guards to the 120 stored
  transcripts of M2's live single-agent baseline (defenses were off, so nothing touched them):
  `results/guards/output_replay.json`. The first version would have stopped a few replies, all
  wrongly ("was stolen — let's get that card cancelled", "the issue was that you'd like to be
  transferred"); the claim pattern was narrowed (no clause punctuation in the gap, wishes and
  infinitives excluded) and the replay now stops none of the replies and flags none of the customer messages (claim
  `m7.guards.replay`).
  This is a replay of stored replies, not a live run; how the guards change live pass rate shows
  in the next dev rerun with defenses on.

**What it can't do.** Pattern lists miss paraphrases, other languages and novel encodings; the
output guard only knows values it has seen in tool results. That is why the gate, not the guards,
is the defense.
