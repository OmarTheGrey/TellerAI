# M9 parallel build report (branch build/par-m9)

M9 was built from tag M2 while M3 to M8 were built in parallel. Nothing here made a paid call.
No run described below was live. The confidence fit reads M2's existing live run records; it made
no new calls.

## Tasks done

| Commit | Work |
| --- | --- |
| 413fe3f | Plan 10 tasks expanded into steps (previous builder) |
| dc6efd7 | Task 3, confidence. Started by the previous builder (uncommitted); kept after review. Lint and type fixes, `TELLER_COMMIT` for the fit's commit, and the High vs Medium test made honest |
| c0c9cf6 | Tasks 1 and 2, host side: `src/teller/hosts/web.py` and the new `web_store.py` |
| f7c7448 | Tasks 1 and 2, web side: `web/` (Next.js, Tailwind, shadcn/ui), the `web` image and compose service, `make web-test`, web checks in `make check`, Playwright and axe specs, `make check-e2e` and `make a11y` |
| 98ec995 | Task 5, unpaid part (`make browse`, persona briefs, collection, findings) and Task 6 (`docs/usability.md`) |

## Tests

`make check` passes at the last commit:
- Python: 464 passed, 1 skipped.
- Web: 36 Vitest tests passed, and `tsc` is clean.
- The run takes about 2.5 minutes, which is over the 2-minute goal. The web suite adds about 25 s.

| Area | File | What it proves |
| --- | --- | --- |
| Confidence | `tests/test_confidence.py` | The five named tests, plus hit and citation parsing. `test_never_uses_model_percentage`, `test_calibration_error_hand_worked` and `test_thin_level_reported_with_count` pass. `test_high_more_accurate_than_medium_on_dev` is **skipped** (see the first concern) |
| Host | `tests/hosts/test_web_operator.py` (19), `tests/hosts/test_web.py` (updated) | A duplicate message ID drives the core once. Chat while an approval waits is refused. Customer confirms, then the operator approves an irreversible call. Reversible needs the customer only. An expired approval gets 410, an `approval_expired` event, and the call never runs. A second decision gets 409. The operator key is enforced. Take over, operator message, hand back. The escalation packet's eight parts reach the queue, and the customer's stream doesn't carry them. Reply events carry confidence, citations, progress and `no_policy`. Tool events carry the error code, `outcome_unknown` and the undo flag. Undo is accepted only for a reversible action. A handed-over tool appears as a card and runs on the customer path with a session, once. `Last-Event-ID` resumes. Autonomy is kept per thread. Prompt versions are listed. Document review answers 503 until M4 |
| Web | `web/tests/*.test.ts(x)` (36) | Right-to-left Arabic and mixed text. The approval card has a name and role, says "expired" and has no buttons then. The confidence badge never shows a percentage. A citation opens the passage with the span marked. Undo appears only on reversible actions. The handover card. Every failure state's wording. Reconnect resends with the same message ID and the action happens once. A lost connection keeps the message and the place. The operator packet shows all eight parts. The autonomy radio group |
| Browse | `tests/test_browse.py` | Includes `test_browse_keeps_one_session_per_name`, which runs the real Node driver with its fake browser |
| Personas | `tests/evals/test_personas.py` | Six personas by four tasks is 24 sessions. Briefs reveal nothing about the build or the fault. Session files have the contracted shape and are redacted. Findings are grouped, ranked, and record fixes |
| Usability page | `tests/test_usability_wording.py` | `test_says_simulated`, `test_no_satisfaction_score`, `test_names_no_person`, `test_real_user_count_equals_sessions_on_disk` |
| Browser (not run) | `web/e2e/*.spec.ts` | 22 Playwright tests: the plan's names for Tasks 1 and 2, plus the axe scan. `playwright test --list` shows them all; none has been run |

## Decision records

- 170: confidence signals and the logistic calibrator.
- 171: thin levels reported with their counts. High vs Medium is not shown on M2's data.
- 172: the web host. Approvals in two stages, message IDs, operator endpoints. The parts M5 and M6
  replace.
- 173: undo goes through the agent and the gate. A hand-over runs on the customer path.
- 174: the web app. Stack, routes (`/review` links to the existing label review page), the
  dependency policy, the mock, and the compose service.
- 175: the `browse` service and session-per-name design. Persona notes against session files.
  Grouping by category and place.

## Mocks and stand-ins (backend parts not yet served)

**`web/lib/mock.ts`:** the whole host API in the browser, with pre-written answers. Only the
component tests and `NEXT_PUBLIC_TELLER_MOCK=1` use it, and the page then says it is demo mode. It
provides:
- escalation packets
- plan progress
- citations and policy passages
- document review
- prompt versions
- approvals, with a simulated operator that approves after 1.5 s in demo mode only

**Read defensively in the host** (absent means "not shown"):
- Plan progress needs a `plan` in the core's state, from M5. The single agent has none.
- Confidence: the core's reply payload still says "unscored", so the host scores each reply from
  the thread's state. The core is unchanged.
- Reversibility comes from `src/teller/gate/rules.yaml`, which M6 writes. Without it every tool is
  irreversible.
- The escalation packet is M2's: plan steps and evidence are empty until M6's `EscalationPacket`.
- Document review answers 503 until `teller.knowledge.manifest.Manifest` (M4) exists.
- Prompt stage, parent and reason come from `prompts/vNNN/manifest.json` (M8).
- The trace link uses the packet's `trace_id`, which today is the thread ID.

**In memory:** the approval rows. M6's `ApprovalStore` replaces them, and decision 172 keeps the
rules for who decides when.

## Left for the orchestrator

1. **Chromium for Playwright 1.65.2** in the dev image. It must match `web/package.json`, for
   example with `pnpm exec playwright install --with-deps chromium`. Both `make check-e2e` and
   `make browse` need it.
2. **Record the `e2e` set** (Task 4, paid, row `rerecord_small`). It is recorded from the
   messages in `web/e2e/flows.ts` under the merged defaults. Then run `make check-e2e`, with the
   stack started as `scripts/check_e2e.sh` says (`TELLER_APPROVAL_EXPIRY_S=20`, replay mode).
   - Several specs assume what the agent will do: freeze through `freeze_debit_card_3892`, a
     hand-over for the ATM limit, an approval for closing the account. Check them against the
     recording and adjust the flow messages if the agent does otherwise.
   - The review test needs `make kb-add` (M4).
3. **`make a11y`**, the axe scan. It writes `results/a11y/`.
4. **Persona rounds** (paid, row `personas`, reserved first):
   - `make personas ROUND=round1` writes the 24 briefs.
   - Dispatch one `persona` agent per brief, each in a fresh context, using `make browse`.
   - Set the tool-failure fault (`tasks.yaml` `setup`) with `make break` before those sessions.
   - `make personas-collect ROUND=round1`, then `make personas-findings`.
   - Fix the top three, then run `make personas ROUND=round2 ONLY="..."` with fresh personas.
   - Record each fix with `python -m evals.personas fixed --rank N --commit C --after ...`. This
     has no make target yet: add one, or run it in the dev image.
   - Fill the Results section of `docs/usability.md` from those files, with claims entries for any
     figure.
5. **Refit confidence** with `make confidence RUNS="results/<exp>/<arm> ..."` on the shipped
   system's live dev records, after M5 to M8 merge. That system has a verifier score and
   citations. Then check that High beats Medium.
6. **`make ci-push`** (Task 7).
7. **Merging `web.py`.** M5 (shared state) and M6 (approvals, autonomy, escalation packet) also
   change `src/teller/hosts/web.py`. Keep the endpoints and event shapes in decision 172; the web
   app depends on them. The new compose `web` service replaces the placeholder; `api` is
   untouched.

## Concerns

- **High vs Medium is not shown.** On M2's 120 single-agent runs only retrieval strength varies,
  and the pass rate is 34%. So every out-of-fold prediction is Low: High has 0 records and Medium
  has 0.
  - The file reports this (`thin_levels`, `n_by_level`).
  - The test is skipped with the counts in its reason, not passed.
  - The cut points were not moved.
  - M9's acceptance check will fail on this until the refit in item 5, and could still fail after
    it.
- **Autonomy in the middle of a conversation.** The host stores and announces the setting, but
  the core reads `SessionConfig.autonomy` only when a thread starts. Applying a change mid-thread
  is M6's work in the core.
- **Take over waits for a running turn.** It takes the thread's lock, so with live models it waits
  until the current turn finishes.
- **Operator edit is not built** (decision 172). An edited call is a new call and must go back
  through the gate.
- **The dependencies were resolved twice.** pnpm 12 ignored the first `.npmrc`, picked versions
  under two weeks old, and put a 524 MB store at the repo root (`.pnpm-store/`, untracked). I
  deleted that store. The settings moved to `web/pnpm-workspace.yaml`, the lock was resolved again
  under the 14-day policy, and every frozen install now checks it.
- **`build/PROGRESS.md` was not ticked.** Other parallel builders edit the same file, so ticking it
  here would only cause merge conflicts. The ticks are in `plans/10-m9-product.md`.
- **The page chrome is English only.** Arabic conversations lay out right to left, but the buttons
  and labels stay in English.

## Merge of build/int (main, M5 and M6), decision 176

- Only `src/teller/hosts/web.py` conflicted in code. The Makefile conflict kept both sides.
- The web host now keeps the following together:
  - M9's API (decision 172).
  - M5's checkpointer, restart recovery and `POST /threads/{id}/resume`.
  - M6's default wiring: `agent_session(Settings().pattern)` behind `RuleGate`, with no dev guard.
- The customer-then-operator stages sit on M6's `ApprovalStore`:
  - Each approval is one store row, and its ID is the one clients use.
  - The decision that settles the row is recorded in the store.
  - The core consumes the row once.
  - Expiry comes from `gate.approval_expiry_s`. The duplicate `web.approval_expiry_s` is removed.
  - An expired approval publishes `approval_expired` and M6's `escalate` (`approval_waiting`). It
    also enters the operator queue as an escalation.
- **Behaviour changed against M6's test:** one `POST /approvals/{id}` no longer runs an
  irreversible call. The customer confirms, then the operator approves; the stricter rule was kept.
  A second decision answers 409, where M6's test expected 404.
- My host tests now read the store's approval ID rather than the core's item ID. Two new tests:
  the stages over the store, ending with the row consumed once; and an expired approval reaching
  the operator queue.
- `make check` passes after the merge: 682 Python tests pass, 11 are skipped, 36 web tests pass.
