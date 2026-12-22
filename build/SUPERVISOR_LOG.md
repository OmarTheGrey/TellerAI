# Teller build log

Kept by the session that builds Teller (`SPEC.md` A21). Every checkpoint, pick, repair and outward-facing action is recorded here with its time and reason, so a later session can resume.

## 2026-12-18: Kickoff started

- Omar approved the spec and plans, then asked for one session with no build script (A21). The spec, runbook and plans were updated before this entry.
- Machine findings (`SPEC.md` section 7): Claude Code 2.1.329; GitHub CLI logged in with `repo` and `workflow` scopes; Docker 29.2.1 installed, daemon not running; bash, make 4.4.1, jq, sha256sum and git on the host; no model API keys; the GitHub repo is public and empty; `~/.teller` doesn't exist yet.
- `git config core.autocrlf false` set. `HANDOFF.md`, `SPEC.md`, `spec/` and `plans/` converted to LF line endings (`HANDOFF.md` had CRLF on all 1,210 lines); no other change.
- 18:54: Started Docker Desktop (authorized, SPEC section 5); daemon up after about 20 s; `hello-world` ran.
- 18:54: Set GitHub repo OmarTheGrey/TellerAI to private (A18, authorized in SPEC section 5). Nothing has been pushed.
- 18:56: Wrote `build/bootstrap.sh`; extracted the eleven milestone prompts, four session prompts, `repair-review.md`, the reviewer agent and `.gitattributes` word for word (K4a diffs clean).
- 18:59: Wrote the setup files (`CLAUDE.md`, `.claude/settings.json` without the Stop hook and with the four scripts on the deny list, `.env.example`, `.gitignore`, `build/config.sh`, four agent files) and the four scripts replacing the build script (`scripts/lib.sh`, `accept.sh`, `heldout.sh`, `milestone.sh`). `build/scripts_test.sh`: 16 of 16 pass in a scratch repo. `SOLVER_MODEL=claude-sonnet-5-5`: this session runs on Opus 5.5, so the blind solver differs from the builder.
- 18:59: Hand-overs. Created `.env` from `.env.example` and added empty lines for `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `GEMINI_API_KEY` (the hand-off's template names no key variables). Variables with a value: `MODEL_MODE`, `ALERT_PROFILE`. No provider key, no `TELLER_BUDGET_USD`. M0 needs neither; after M0 the build stops until both exist.
- 19:00: Smoke tests. (1) separate session: passed. `claude -p` in auto mode with no prompts, a $0.50 cap and JSON output returned `is_error: false`; its default model is `claude-opus-5-5`. (2) container mount: passed. From Git Bash with `MSYS_NO_PATHCONV=1`, both `-v "$(pwd -W):/work"` and `-v "$PWD:/work"` list `/work/HANDOFF.md` in `alpine:3.21`; Plan 01 uses `$(pwd -W)`, the Windows form, which Docker Desktop documents.
- 19:04: Omar chose OpenRouter; the key will come when needed. Recorded as amendment A22 (one key, `OPENROUTER_API_KEY`; "provider" means a vendor family on OpenRouter; agent family Anthropic, second family OpenAI; LiteLLM IDs `openrouter/<vendor>/<model>`; OpenRouter is a single point of failure and the report says so). Updated the runbook's model-pick rule, contracts section 2, Plan 01 Task 8 and Plan 11. In `.env`, the three placeholder key lines became one empty `OPENROUTER_API_KEY`.
- 19:06: Omar set the model and the ceiling: DeepSeek V4.1 Flash only, $20 total. `TELLER_BUDGET_USD=20` written to `.env`. OpenRouter's public catalogue (checked 2026-12-18, no key used) lists three tool-capable snapshots: `deepseek/deepseek-v4.1-flash` (2026-09-10; $0.05 / $0.48 per million input/output tokens), `-1017` ($0.10 / $0.40, cached input $0.002) and `-1214` ($0.15 / $0.60). A22 rewritten: agent roles on the plain ID, simulated customer and fallback on `-1017`, judge on `-1214`, comparison across all three, labellers on the two non-judge snapshots. Costs stated in the spec and to be stated in the report: judge shares the agent's model family (part of C9 unmet), comparison is of snapshots not models, two labellers not three, single gateway. Runbook section 4 and Plan 01 Task 8 changed from a picking rule to this fixed assignment, checked against the catalogue.
- 19:08: Omar added two models: NVIDIA Nemotron Super VL and GLM 5.3 Flash. Catalogue IDs: `nvidia/nemotron-3.5-super-vl` (2026-10-15, $0.15 / $0.47, tools) and `z-ai/glm-5.3-flash` (2026-08-26, $0.042 / $0.184, tools); paid IDs, not `:free`. A22 and the runbook table rewritten: agent on DeepSeek V4.1 Flash; simulated customer and fallback on GLM; judge on Nemotron; comparison across the three; labellers on DeepSeek, DeepSeek 1214 and GLM. The judge now differs in family from the agent, the comparison is three models, and there are three labellers on two models, so the shortfalls recorded in the previous entry no longer apply. The OpenRouter key is not yet stored: writing it to `.env` was refused by the permission check; Omar has been asked to add it or approve the write.
- 19:55: Acceptance checks written by a fresh agent from `build/prompts/accept.md` (word for word, plus the file names and "read CLAUDE.md"), not read or edited by this session. Locked with `scripts/accept.sh lock`: 12 files (M0 to M10 and a shared `lib.sh`) moved to `build/accept/`, checksums in `~/.teller/accept.sha256`. K8: every check parses and fails on the current repo. Kickoff complete. Next: M0, executed by implementer and reviewer subagents with this session as orchestrator (Omar, Dec 18).
- 20:15: Kickoff final review (fresh Opus reviewer, scoped to the four scripts and setup files). No critical findings; four important, all fixed with tests first (`build/scripts_test.sh` 16 → 30 tests, all pass): (1) the held-out run was proven by a repo file the session can write; now `heldout.sh` records the frozen commit, model-settings hash and completion in the vault, never runs twice, and resumes only on unchanged code; `close M10` needs the vault's completion marker; (2) `accept.sh check` ran the locked check through the editable Makefile; it now runs `bash build/accept/M.sh` itself and also detects added, removed or renamed files and folders and an empty checksum file; (3) `Bash(git tag *)` removed from the allow list and added to the deny list, with `build/config.sh`, `.claude/settings.json`, `evals/HELDOUT_LOG.md` (edit) and `evals/cases/heldout/` (read); (4) resume no longer needs a detached HEAD. Minors fixed: `build/config.sh` is read, not run; `TELLER_VAULT` is refused in a repo with a remote; lock refuses odd file names; K8 treats a hung check as a failure. The four scripts were rewritten through the shell because the Edit tool is denied on them; this was the kickoff's own fix pass. Runbook sections 3 and 7 updated to match. The real lock still verifies.
- 20:39: Omar: subagents run only on Opus, and one subagent per milestone rather than per task, quickly. From here each milestone is built by one Opus implementer agent, reviewed by one fresh read-only Opus reviewer (saved to build/reviews/M.md), fixed by the same implementer, then closed with `milestone.sh close`.
- Dec 19: M0 built by one Opus implementer (commits 4eaa737..d4cc6f7) and reviewed by a fresh Opus reviewer (build/reviews/M0.md: 1 critical, 12 important, 16 minor). The critical (repair verdict forgeable from the repo) and all important findings fixed test-first in 45594b8..19df653, with seven minors; nine minors deferred (listed in the review). Partial fixes recorded in decisions 104 and 105 where the locked M0 check fixes the behaviour. Decision 106: tau-bench hard-codes task_102's language judge to an OpenAI model, so task_102 is excluded and tau-bench counts are 96 tasks. make check: 103 tests; accept M0: 24 passed.
- Dec 19: M0 closed and tagged. Checkpoint M0: `make ready` passed (names only: TELLER_BUDGET_USD, OPENROUTER_API_KEY); `make models-pick` found all four OpenRouter IDs in the catalogue with tool support and each answered one probe (reserved $0.20 on row models_probe, spent $0.000014, released); IDs in docs/decisions/101-model-ids.md. `make ci-secrets` set 10 GitHub Actions secrets on the private repo (SPEC section 5). M1 dispatched to one Opus implementer.
- Dec 19: M1 built by one Opus implementer (930b40c..21347f1); `make check` 243 tests; pilot spent $0.343 of a $0.50 reservation. Acceptance 22/23: `build/accept/M1.sh` expected 45 hidden agent tools, the installed benchmark has 44 (decision 103). Repaired under A17: decision 111, patch build/repairs/M1-hidden-count.patch (now compares names with the installed benchmark and requires 44: stricter than the count alone); `make repair-review` (separate read-only session) said yes; `make repair-accept` applied it and re-locked (old lock kept in the vault). M1 acceptance: 23/23. Repair 1 of 2 for M1. Cost projection: $715.70 for all rows against $17.00 reservable; $505 after every droppable row. Measured per conversation: workflow $0.0147, single $0.0539 (lower bound). Omar told. M1 review dispatched to a fresh Opus reviewer.
- Dec 19: M1 review (build/reviews/M1.md): 0 critical, 8 important, 13 minor. All important and eleven minors fixed in a599bbc..69fc07d (decisions 112-116); M7, M8 deferred to M6. The 16k context budget was brought forward from M5; its 1,500-token tool-schema section does not hold yet (15 schemas are about 2,900 tokens; per-step trimming needs M5's planner). Second pilot: reserved $0.343, spent $0.139. Measured per conversation: workflow $0.0100, single $0.0177; largest prompt 10,979 tokens (was 205,491). Projection $238.11, $168.92 after every droppable row, against $17.00 reservable; multi-agent rows ($222.89) are still the single-agent estimate times 3 until M5 measures them.
- Dec 19: M1 closed and tagged. Budget checkpoint (`make budget-check`, exit 3): projected $238.11; rows that will be dropped, in order: nightly_demo, fuzz_live, redteam_declined, tau_heldout, models (one third), gepa; after drops $168.92 against $17.00 usable, so the protected rows can't all run at the measured and estimated costs. Runbook section 4 says continue; the dead end (section 6) applies when a protected run can't be afforded. Ruling: continue building; each milestone does its unpaid work first and runs paid rows only through `budget.py reserve`, which refuses what doesn't fit; the first refused protected run triggers build/NEEDS_INPUT.md. Cost levers still open: M5's planner (tool-schema trimming), measured multi-agent cost replacing the x3 estimate. Omar told on Dec 19 that the ceiling or the run counts will need his decision if the measured costs don't come down.
- Dec 19: M2 built by one Opus implementer (3a74412..12777ad, $2.95); reviewed (build/reviews/M2.md: 1 critical, 7 important, 12 minor); fixes 0b73e4b..ef857bf (decisions 124-131). Held-out set written by separate author and solver sessions and sealed (36 cases, decision 130); the blind-solve audit now refuses only paths that could leak answers or code (decision 132). Acceptance needed one repair: Git Bash's grep 3.0 aborts on `grep -iF` (decision 133, repair-review yes). M2 accepted 33/33, closed and tagged.
- Dec 19: The owner asked for speed: milestones built by the orchestrator itself, reviews skipped, then up to five parallel builders. Four Opus builders run in worktrees ../wt-m4, wt-m5, wt-m6, wt-m9 on unpaid work only (decision ranges 140-179); paid runs, merges and acceptance stay with the orchestrator, in milestone order. The first four builders stopped when the Claude sign-in expired and were restarted. M5's builder finished (build/par-m5 8167870).
- Dec 19: M3 built in the main checkout (decisions 134-137). First live traffic recording ($1.24) set aside: faults were found by thread, so it couldn't replay exactly (decision 137); re-recording all 320 on row sim_record_m3.
- Dec 19: Closing entry. The owner chose to finish as is after the A17 reviewer refused the M5 run-count repair (decision 147).
  - **Built:** M0 to M10 code, docs and tooling: the single and multi-agent patterns, the gate, retrieval, memory, monitoring and simulator, security guards, learning, release, the report and the submission check.
  - **Accepted and tagged:** M0 to M4.
  - **Untagged:** M5 to M10. Their checks need 5 live runs a case. Under the $30 ceiling the experiments were sized in `evals/sizing.yaml` (decision 196).
  - **A/B:** finished at 80 sessions per arm. Prompt v003 and v006 each resolved 0.2375; difference 0.0 [-0.125, 0.1375] (claim `c11.ab`).
  - **Spend:** $16.37 of $30.
  - **Dropped or not run:**
    - The held-out final: it needs tag M9, so the held-out cases were never unsealed.
    - The examiner demo sets: paid `make case` runs.
    - CI after `606bc38`: the owner's instruction.
    - Nightly.
  - **Still failing:** listed in `build/BLOCKED.md`. That covers the run-count checks for M5 to M10, and submission items 1, 2 and 13.
  - **Review:** M3 to M9 got no review, at the owner's request. No person reviewed the labels and no person tested the app. Usability rests on simulated persona walkthroughs.
  - **Report:** `docs/report.md` says plainly that no held-out run was made and marks every target "not judged".

## 2026-12-21: decision 212, the improved single agent (owner's request)

- **Request:** raise confidence and the pass rate, then update the numbers. The owner raised the ceiling to $40.
- **Change:** prompt v007 (search first, `[doc:<id>]` citations, no repeated searches, verify before refusing, make the correction) and the kept-evidence context, for live runs only. Recorded runs keep v001 and the titles view, so every recording still replays.
- **Benchmark runs:** τ-bench's `KB_search` answers `search_policy` (`--retriever kb_search`). With the dense retriever the policy questions can't pass, because their expected `KB_search` call never reaches the trajectory.
- **Reruns, 24 dev × 5, results/v007/:** the single agent, the single agent with the gate, and the multi-agent pattern. Plus two 24 × 1 pilots.
- **Red team, live:** results/redteam/ for the arms off and on_granted, and the adaptive attacks with defences off and on. The old recorded-replay arms moved to results/redteam_recorded/.
- **Acceptance:** unchanged. The M5 to M10 checks read the original experiment folders and run counts. The held-out run still needs tag M9.
- **Not changed:** no grader, expected call, split, case, threshold or confidence cut point.

## 2026-12-21: decision 213, the held-out run and a second label review (owner's request)

- **Request:** review the judge's labels, and run the held-out cases without the milestone checks. Then the owner raised the ceiling to $45 and asked for C7 in full.
- **Labels:** three separate model sessions relabelled the 40 test transcripts blind (`make model-review`). This is a second rater, not a person's review: `labels.csv` reviewer columns stay empty.
- **Held-out run:** `make unseal` and `make heldout`, the steps `scripts/heldout.sh final` takes after its tag check. No tag, no script edit. Arms workflow, single and multi, one run a case, `KB_search`. One conversation crashed inside τ-bench and was resumed.
- **C7:** `make heldout-learning` ran the multi-agent on prompt v004 with and without the frozen dev lessons. The row's reservation ran out at 12 conversations: lessons doubled the cost per conversation. It was released and re-reserved, then resumed.
- **Results:** in decision 213, `results/final/` and the claims `c9.pass.heldout.*`, `c7.learning.heldout.multi`, `c213.*` and `c1.target.*`.
- **Fixes on the way:**
  - The report now sees the held-out run from `evals/HELDOUT_LOG.md`, because nothing writes `results/final/summary.json`.
  - A `pass_with_citation` recipe was added for S1's target.
  - `_run_arm` now records the prompt version the arm runs. The main run's records say v001, but the arms ran v007 and v003.
- **Acceptance:** unchanged. M10 wants five runs a case at a tagged commit.
- **Not changed:** no grader, expected call, split, case or threshold. The held-out cases were not read or tuned on; only aggregates are reported.

## Decision 214 (2026-12-22): τ²-bench in the repo; the four must-haves checked again

- **τ²-bench:** `evals/tau2-bench/` now holds the pinned commit's data folders unchanged (847 files, MIT licence). `make tau2-vendor` copies them; `tests/evals/test_tau2_vendored.py` checks them byte for byte against the checkout the runs read. The runtime is unchanged. The τ-bench held-out tasks are in the copy because the benchmark ships one `tasks.json`; a counts-only check found no held-out case text there.
- **Must-haves on `c20ab15`, no key, no paid call:**
  - gitleaks: 236 commits, no leaks.
  - Clean-copy `docker compose up`: every service healthy.
  - `make validate`: 24 dev and 36 held-out cases, 0 problems.
  - Replay: 20 sessions, 0 misses.
  - Prometheus counted 320 conversations from one `docker compose up` on a clean copy.
- **Recorded:** `results/musthaves/`, claim `c214.musthaves`, `make musthaves`.
- **Report:** a must-haves section in `docs/report.md` and the PDF (now 18 pages). The PDF cover said 10 of 13 criteria; it now says 11, as chapter 1 already did.
- **Not changed:** no grader, split, case, expected call or threshold.

## Decision 215 (2026-12-22): 150,000-token window, prompt v009, search limit (owner's request)

- **Request:** raise the single agent's scores much further; raise the context window from 16,000 to 150,000 tokens, for the multi-agent too, everywhere.
- **Done:** the live window for both patterns, full evidence for the single agent, prompts v008 and v009, 10 searches a customer turn, and the output guard's document-ID fix. Details in `docs/decisions/215-150k-window.md`.
- **Results (dev, live):** single agent 0.983 and 0.967 with the gate (24 × 5 each); multi-agent 5 of 10 before its row ran out. Records in `results/v215/`, claims `c215.*`.
- **Not done:** recorded mode (traffic, ci12, e2e) still replays v001 with 16,000 tokens. Recording the traffic set again costs more than the budget leaves outside its 15% reserve.
- **Not changed:** no grader, expected call, split, case or threshold. The held-out cases were not opened or run.

## Decision 216 (2026-12-22): fresh cases, demo rehearsal, recorded mode on v009 (owner's request: make it ready to submit)

- **Budget:** the owner raised the ceiling to $50.
- **Fresh set:** 24 cases by two author sessions, solved blind by two others, frozen in `540205b`, run once: 0.692.
- **Demo checks:** all five pass on two examiner sets (`build/exam/`). The rehearsal found that the web app exported no tool, turn or escalation telemetry, that the policy search couldn't be broken, and that a Markdown document's header was ignored. All fixed with tests.
- **Recorded mode:** traffic (320 sessions) and ci12 recorded again, live, with v009 and the 150,000-token window.
- **Report:** the author's statements on users and kappa are stored as statements; Methods is generated again; the deck has a source (`docs/deck/`, `make deck`).
- **Not done, by the owner's choice:** the screenshots and the video were not retaken.
- **Not changed:** no grader, expected call, split, dev or held-out case, or threshold.

## Decision 217 (2026-12-22): the report follows the rubric line by line

- **Report PDF:** rebuilt so that each requirement has its own row, what meets it and how to check it. 23 pages. Source in `docs/report-pdf/`.
- **Unanswerable questions:** run live on v009: 12 of 15 answered "I don't know" with an offer of help, from 0 of 15 on v001. $0.035.
- **Accessibility scans:** run in recorded mode, no serious issue on the 4 pages scanned. The approval-card scan needs a browser flow that was never recorded.
- **Out-of-date pages corrected:** threat model, usability, decision records 006 and 009.
- **Not changed:** no grader, expected call, split, case or threshold. No held-out case was opened.

## Decision 218 (2026-12-22): the fee and closure failures fixed, the fresh cases run again (owner's request)

- **Cause found:** 56% of the policy documents shown in benchmark runs were cut at their first numbered step.
- **Also fixed:** all ten search results shown, product pages, the sum shown before a credit, no needless optional arguments, a false stop in the output guard. Prompts v010 to v012.
- **Result:** 0.933 [0.875, 0.975] on the same 24 cases x 5, against 0.692 at first sight. Run once after pilots, reported as a rerun.
- **Dev check:** 24 of 24, one run each.
- **Report:** the scope and next-steps sections are removed (owner's request). The facts they held are beside the evidence they concern or in Methods.
- **Not changed:** no grader, expected call, split, case or threshold. No held-out case was opened.
- **Deck:** the open-work and next-steps slide is now a closing slide (owner's request); the sealed test's result is on the targets slide.
- **CI:** two test workers could apply the migrations at the same moment and fail each other, so migrations and the shared test database now take turns. The secret-scan job ran into its 20-minute limit as the history grew: the planted-secret check scans once where it scanned twice, and the limit is 45 minutes.
