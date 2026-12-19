# M9 Product and User Tests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The app a customer and an operator use: chat with an autonomy setting, plan progress, calibrated confidence, citations and undo; an operator console; every failure state in plain words; and six simulated walkthroughs with the top three problems fixed.

**Architecture:** A Next.js app talks to the API built in earlier plans over `POST /chat`, `POST /approvals/{id}` and server-sent events. Confidence is computed from signals, calibrated on existing dev run records, and never taken from the model's own percentage. Personas are separate agents that see only the page.

**Tech Stack:** Next.js, Tailwind, shadcn/ui, Node 22 (in the image), Playwright, axe.

**Spec:** `spec/02-milestones.md` (M9), `spec/01-contracts.md` sections 10, 16, `HANDOFF.md` "Customer experience and human control".

## Before you start

Expand each task into steps in this file first, commit the expanded plan, then execute.

## Global Constraints

Those in `plans/README.md`, plus:

- Don't change prompts or agent behaviour. If a fix must, re-record the affected sets and log it.
- No "AI-made" tags on any screen.
- Confidence shows High, Medium or Low with a short reason. Never the model's own claimed percentage.
- Customer-facing words are plain: what couldn't be done, that nothing was changed, the next step.
- Personas: first-time user, hurried user, non-native English speaker, Arabic speaker, distrustful user, screen-reader user. Tasks: resolve a fee, change the autonomy setting, handle a tool failure, reach a person. Each persona runs in a fresh context with only a biography and a goal.
- `docs/usability.md` says "simulated walkthroughs" and reports no satisfaction score.
- Browser tests run in the `dev` image against the composed stack with no key (`e2e` recording).
- Finish with `make ci-push`.

## Review Focus

1. **The connection dropping while an action is pending:** expected: the customer's place is kept and no action repeats on reconnect. Task 2.
2. **Arabic and English mixed in one message:** expected: right-to-left layout holds, citations and buttons stay usable. Task 1.
3. **A screen reader on the approval and confidence elements:** expected: each has a name and a role; the scan reports no serious issue. Tasks 1 and 5.
4. **An operator approving a request that has just expired:** expected: a clear "expired" message; the call doesn't run. Task 1.
5. **Too few dev records in a confidence level:** expected: calibration reports the count and merges or marks the level rather than showing a number from a handful of runs. Task 3.

## Interfaces

**Consumes:** `create_app` and its endpoints, `ApprovalStore`, `EscalationPacket`, `Manifest.mark_reviewed`, `Canary`, `Verdict.score`, `Hit.score`, `check_citations`, run records under `results/`, `make break`, `make escalate`, `make agent-guard`.

**Produces:**

| Name | Signature |
| --- | --- |
| `teller.confidence.signals(verdict: Verdict, hits: list[Hit], citations: list[Citation]) -> Signals` | `verifier_score`, `retrieval_strength`, `citation_coverage` |
| `teller.confidence.Calibrator` | `fit(records: list[dict]) -> Calibrator`, `predict(signals: Signals) -> float`, saved to `src/teller/confidence_model.json` |
| `teller.confidence.level(p: float) -> Literal["High", "Medium", "Low"]` | Cut points from `limits.yaml` |
| `teller.confidence.reason(signals: Signals) -> str` | A short phrase such as "Two policies disagree" |
| `results/confidence/calibration.json` | Shape in contracts section 10 |
| Web routes | `/` customer chat, `/operator` console, `/review` label review |
| `make browse` | `S=<session> DO='open <url>' | 'read' | 'click "<name>"' | 'type "<name>" "<text>"' | 'wait <seconds>'`; `read` prints the page as an accessibility tree |
| Make targets | `check-e2e`, `personas ROUND=`, `a11y` |

## Tasks

| # | Task | From | Files | Tests that prove it |
| --- | --- | --- | --- | --- |
| 1 | Customer chat and operator console | WP 9.1 | `web/` (app, components, `Dockerfile`); `src/teller/hosts/web.py` operator endpoints; `web/e2e/*.spec.ts` | Browser tests: `normal request`, `approval`, `blocked attack`, `tool failure`, `escalation`, `arabic conversation`; plus `autonomy setting changes reversible behaviour`, `citation opens the passage`, `undo reverses a reversible action`, `handed-over tool shows as a card`, `expired approval says so`, `operator takes over and hands back`, `operator reviews a document` |
| 2 | Failure states | WP 9.2 | `web/` components; `web/e2e/failures.spec.ts` | One test per row of "When things fail", plus loading, empty and lost connection; `no action repeats after reconnect` |
| 3 | Confidence | WP 9.3 | `src/teller/confidence.py`; `results/confidence/calibration.json`; `tests/test_confidence.py` | `test_never_uses_model_percentage`, `test_calibration_error_hand_worked`, `test_high_more_accurate_than_medium_on_dev`, `test_thin_level_reported_with_count`, `test_reason_is_short_and_plain` |
| 4 | Record the browser flows | WP 9.4 | `simulator/recordings/e2e.jsonl.gz` | `make check-e2e` passes with no key and no miss |
| 5 | `make browse`, personas, accessibility | WP 9.5 | `scripts/browse.py`; `evals/personas/biographies.yaml`, `tasks.yaml`; `results/personas/round1/`, `round2/`, `findings.json`; `results/a11y/` | `test_browse_keeps_one_session_per_name`; 24 session files in round 1; findings grouped and ranked; three fixes each with before and after sessions; scan reports no serious issue; row `personas` |
| 6 | Usability document | WP 9.6 | `docs/usability.md`; `tests/test_usability_wording.py` | `test_says_simulated`, `test_no_satisfaction_score`, `test_names_no_person`, `test_real_user_count_equals_sessions_on_disk` |
| 7 | CI | Rule 8 | `docs/evidence/ci/M9.json` | Must-have jobs green on the pushed commit |

**Paid runs:** row `personas`; `rerecord_small` only if a fix changed a request.

## Steps (expanded when the milestone opened; built in a parallel worktree, decisions 170 to 179)

Built at tag M2 while M3 to M8 were built in parallel, so the backend is incomplete. Anything the
backend doesn't serve yet is either read defensively (absent means "not shown") or served by the web
app's mock API, which only the component tests and `NEXT_PUBLIC_TELLER_MOCK=1` use. Each mock is
listed in `build/parallel/M9-report.md`.

### Task 3: Confidence (first, because the web host uses it)

- [x] Failing tests `tests/test_confidence.py`: the five named tests, plus signals read from a
      benchmark transcript's search results.
- [x] `src/teller/confidence.py`: `Signals`, `signals()`, `Calibrator` (logistic fit, grouped
      cross-validated predictions), `level()`, `reason()`, `calibration_error()` (equal-width bins),
      `score_state()` for the web host; `confidence:` cut points and minimum level size in
      `limits.yaml`.
- [x] `python -m teller.confidence fit` (`make confidence RUNS=…`): fits on live dev run records,
      writes `src/teller/confidence_model.json` and `results/confidence/calibration.json`.
- [x] Run it on the dev records that exist (M2 single agent), commit, `make check`.

### Task 1 and 2, host side: operator endpoints and failure handling in `hosts/web.py`

- [ ] Failing tests `tests/hosts/test_web_operator.py`: duplicate message ID drives the core once;
      chat while an approval waits is refused, not fed to the approval; customer confirmation then
      operator approval; an expired approval returns 410, publishes `approval_expired` and the call
      doesn't run; a second decision is refused; operator key required when configured; take over
      stops the agent, operator message reaches the customer, hand back resumes it; reply events carry
      confidence, citations and progress; tool events carry the error code and the undo flag;
      a handed-over tool appears as a `handover` event and runs on the customer path with a session;
      `Last-Event-ID` resumes the stream; queue, thread, prompt versions; document review answers 503
      until M4's manifest exists.
- [ ] Implement, `make check`, commit.

### Task 1 and 2, web side: `web/`

- [ ] `web/package.json` with pinned versions, pnpm lock, Next.js app router, Tailwind 4, shadcn/ui
      components copied into `web/components/ui/`, Vitest and Testing Library.
- [ ] Failing component tests (`web/tests/*.test.tsx`): message list renders right-to-left Arabic
      and mixed text; approval card has a name and role and says "expired"; confidence badge shows
      level and reason and never a percentage; citation opens the passage; undo only on reversible
      actions; handover card; every failure state's plain words; reconnect resends with the same
      message ID; operator packet shows all eight parts.
- [ ] Components, pages `/`, `/operator`, `/review`, API client and mock API, `web/Dockerfile`,
      compose `web` service, `make web-test`, web checks in `scripts/check.sh`, CI installs web deps.
- [ ] Playwright specs `web/e2e/*.spec.ts` with the names in Tasks 1 and 2 (run by the orchestrator
      once the dev image has Chromium and the `e2e` set is recorded).

### Task 5 (unpaid part) and Task 6

- [ ] `test_browse_keeps_one_session_per_name` and friends; `scripts/browse.py` plus the Node driver
      `web/scripts/browse.mjs`; `make browse`.
- [ ] `evals/personas/biographies.yaml`, `tasks.yaml`; `evals/personas.py` (round check, findings
      grouping and ranking) with tests; `make personas ROUND=`, `make a11y` (axe spec).
- [ ] `docs/usability.md` (method; results section filled from `results/personas/` once rounds
      exist) and `tests/test_usability_wording.py`.

### Left for the orchestrator

Recording the `e2e` set (Task 4, paid), running Playwright and the axe scan (needs Chromium and the
composed stack), both persona rounds and the three fixes (paid), `make ci-push` (Task 7), refitting
confidence on the shipped system's dev records after M5 to M8 merge.
