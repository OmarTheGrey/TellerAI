# 191: Reflexion lessons and exemplars: what the improver sees, and when a lesson becomes active

**Context.** HANDOFF "Learning: Reflexion and exemplars" and WP 8.1: after a confirmed dev failure
the agent writes a short lesson (when it applies, what went wrong, what to do); it must cite a
policy document, pass a personal-data check and fix the failure on a rerun before it becomes
active; nothing copied from a customer or a document may become a lesson; the planner gets at most
three lessons and two exemplars. M4 built the stores (`LessonStore`, `ExemplarStore`, decision 006)
with field names `went_wrong`, `do_instead`, `doc_ids`, `case_id`; plan 09 names them
`what_went_wrong`, `what_to_do`, `policy_doc_id`, `source_case`.

**Options.** For what the reflection model reads: the failing transcript (rich, but it carries the
customer's words, record fields and document text, so a poisoned document could steer the lesson);
or only structured findings (chosen). For provenance: trust any lesson handed to the activation
step; or require the lesson to be exactly the one the improver proposed from that failure (chosen).

**Decision.**
- **Field names.** Installed code wins: the stored fields keep M4's names, and `Lesson` gains
  read-only properties with the plan's names. Nothing in the database or the stores changes.
- **Input to the model.** `propose_lesson(failure, deps)` sends the reflection role (DeepSeek V4.1
  Flash through OpenRouter, the configured `reflection` model) only: the request type (the case's
  scenario), the grader's fail reasons, the tool names called and needed, and the ID and title of
  each policy document the case cites. No customer message, record or document content. The prompt
  is `prompts/v004/reflexion.md`. The cited document must be one of those offered.
- **Only own dev cases.** A failure gets a lesson only when its case is a file in
  `evals/cases/dev/`, the run failed and the grader gave reasons, the same rule `ExemplarStore`
  already applies. τ-bench dev tasks feed the prompt search (task 5), not lessons.
- **Activation order** (`activate_if_valid`), cheapest first so nothing is paid for an invalid
  lesson: the failure is confirmed and the lesson names its case; `LessonStore.check` (source,
  citation on the reviewed list, personal-data patterns, no run of 40 characters shared with the
  failure's customer messages or retrieved documents); the redactor with the failure's customer
  record; the lesson's ID equals the hash of its case, text and citation (so a hand-written,
  edited or transplanted lesson fails as "not written by the improver"); then the rerun.
- **Exemplars** are the request type plus the names of the tools a passing run called, humanized
  (`freeze_debit_card_3892` becomes "freeze debit card"). No argument value is kept, so no
  personal data can reach one.
- **Selection** is code: lessons and exemplars sharing at least `memory.match_min_words` (2) words
  with the request, most shared first, ID as tie-break; at most 3 and 2. Deterministic, so a
  recorded session replays. An Arabic request shares no words with English lessons and gets none;
  that limits learning on Arabic cases and is measured by the learning run.
- **Benchmark runs** have no Postgres, so `LessonBook` keeps lessons and exemplars in a JSON file
  with the same checks, and `freeze` writes an immutable `prompts/memory/snapshot-<hash>.json` that
  a release manifest records. The web host can read the same snapshot or the database stores.
- **Prompt version v004** (released through the registry, decision 190): v003's files, one planner
  line saying lessons come from practice cases and never outrank the policy, a `memory` block of
  notices, `reflexion.md` and `improve_reflection.md`. The learning comparison runs both arms on
  v004 (off arm with no lessons), so the planner line isn't confounded with the lessons.

**Evidence.** `tests/memory/test_lessons.py` (12 tests, scripted reflection model), including a
lesson lifted from a poisoned document refused by the source and copy checks.
`results/learning/` waits for the paid run (row `learning_dev`).

**What would change it.** The learning run showing lessons don't help (then the snapshot stays
empty and decision 006 says so); lessons for Arabic requests, which need a language-aware match.
