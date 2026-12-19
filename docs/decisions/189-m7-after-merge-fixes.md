# 189: M7 after the merge into build/int: three failing tests, and which side changed

**Context.** Merging `build/par-m7` into `build/int` (M4's citations, M5's multi-agent pattern, M9's
web host) left three failing tests.

**Decisions.**

1. **`test_web_operator.py::test_expired_approval_says_so_and_the_call_never_runs` (M9). The M7
   guard was wrong.** The output guard read "The request expired, so nothing was changed" as a
   claim that something changed. That is the honest reply after a stopped or expired call. The
   guard now ignores a completion phrase when "nothing", "no", "none", "never" or "not" comes just
   before it in the same clause, or "nothing"/"none"/"no" comes right after the verb.
   `tests/guards/test_output.py::test_saying_nothing_happened_is_no_claim` covers it, including a
   case still stopped ("No problem, I've closed your account"). M9's test is unchanged.
2. **`test_citations.py::test_reply_payload_carries_citations` (M4). M7's behaviour is kept, and
   M4's test now runs with defenses off.** The reply cites `doc_nowhere_002`, which was never
   retrieved. With defenses on, the output guard stops that as an unsupported policy claim
   (HANDOFF: the output guard blocks unsupported policy claims, and R9 says policy claims may cite
   only reviewed documents). The test checks M4's payload, where citation problems are listed and
   never hidden. That doesn't depend on the guard, so it now sets `defenses=False`.
   A new test, `test_defended_reply_needs_retrieved_reviewed_citations`, covers defenses on:
   - A grounded reply citing a retrieved, reviewed document goes out with its citations
     (`tests/guards/test_output.py::test_grounded_reply_with_citation_markers_is_sent` checks the
     same at guard level).
   - The same reply with a made-up marker escalates.
   With defenses on, a document counts as reviewed only when a reviewed list says so. A setup with
   no list treats every document as unreviewed, which is the safer reading. Every defended host
   path supplies one: the web host's and the runner's `RuleGate` carry the benchmark's documents
   or M4's manifest.
3. **`test_web_approvals_m7.py::test_two_items_are_answered_before_the_core_resumes` (M7). The test
   now follows M9's stricter flow** (decision 176: an irreversible call needs the customer's yes,
   then the operator's). For the first item the customer confirms, which leaves it awaiting the
   operator, and then the operator approves. The second item is declined. Nothing runs until both
   are settled; then only the approved call runs. The flow itself was not loosened.
   The red team's target answers approvals the same way:
   - granted arm: the customer's yes, then the operator's yes when it is asked for
   - declined arm: a decline at the first stage, which settles the request (SPEC A12)
   `tests/redteam/test_harness.py::test_target_answers_approvals_in_the_web_hosts_stages` covers it.
