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
