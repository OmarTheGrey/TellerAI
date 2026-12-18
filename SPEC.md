# Teller execution spec

Dec 18, 2026 · companion to `HANDOFF.md`

`HANDOFF.md` says what Teller is, how it is graded and which milestones build it. This spec says how to carry that out with nobody operating it: Claude does every step the hand-off gave to a person. It also settles the gaps and contradictions found in the hand-off, fixes the interfaces every build session must share, orders the work inside each milestone, and maps every graded requirement to the file and check that proves it.

| File | Holds | Read it when |
| --- | --- | --- |
| `SPEC.md` (this file) | Definition of done, approach, amendments to the hand-off, what Claude can't do, machine findings, critical path | Before anything else |
| `spec/01-contracts.md` | Shared interfaces: benchmark facts, config, types, data files, database, Make targets, services, CI | Before writing code that another part reads or calls |
| `spec/02-milestones.md` | M0 to M10: work packages in order, tests, paid runs, what acceptance must observe | At the start of your milestone |
| `spec/03-traceability.md` | Every rubric row, must-have, demo check, count and checklist item, with its evidence and check | When writing acceptance checks, reviewing, or writing the report |
| `spec/04-runbook.md` | The session's runbook: rules, setup, checkpoints, the milestone loop and its scripts, repairs, wrap-up | At kickoff, at every milestone boundary, and when a check can't pass |
| `plans/` | Twelve implementation plans, executed in order: kickoff, then one per milestone | The session executing that plan |

## 1. Who does what

| Role | What it is | Does |
| --- | --- | --- |
| The session | One Claude Code session on this machine: the one that wrote this spec, or any later one that reads `build/SUPERVISOR_LOG.md`. "The supervisor" elsewhere in the spec and plans means this session | Everything the hand-off assigned to Omar except the items in section 5, and every milestone: machine setup, the setup files, configuration, building M0 to M10, checkpoints, publishing and the submission check |
| Fresh agents | Agents started inside the session with no context from it: the acceptance author, the reviewer, and the agents in `.claude/agents/` | Writing the acceptance checks before any code, reviewing each milestone, and the red-team, examiner, persona and query-check work |
| Separate sessions | Claude Code sessions started by a script: case author, case solver, dev-case solver, repair reviewer | The work whose content the session must never see, or whose verdict it must not write |
| Omar | The owner | Nothing during the build. Two hand-overs before it (section 5) |

## 2. Which document wins

1. The installed code and observed behaviour. If a pinned package disagrees with either document, follow the package and record it in `docs/decisions/`.
2. `HANDOFF.md`, except where an amendment in section 6 changes it.
3. This spec. Where it and the hand-off differ outside section 6, the hand-off is right and the difference is a spec defect: log it in `docs/decisions/` and go on.

Nothing here loosens a hand-off rule about honesty, held-out independence, approvals or graders.

## 3. Definition of done

The project is done when all of these hold on the submitted commit:

- **Evidence for C1 to C13** exists at the paths in the hand-off's grading map, and each piece passes its check in `spec/03-traceability.md`.
- **Four must-haves** pass in CI: one-command `docker compose up` with no key, 60 cases in the repo, the traffic simulator, no secrets in git history.
- **Five live demo checks** pass on two sets of inputs the examiner agent invented, each within its limit, in `MODEL_MODE=live`.
- **Every number** in `docs/report.md` has a claim ID, and `make reproduce CLAIM=<id>` recomputes it from `results/`.
- **The submission checklist** in the hand-off is ticked, with the two items that need a human reported in their honest "not done" form (section 5).

Outcomes that would make the project a failure even if every check were green:

- A grader, split, threshold, acceptance check or expected call changed to raise a score.
- Held-out case content seen by a building or supervising session before the final run, or the final run repeated to get a better number.
- A person credited for work they didn't do, recorded traffic described as live, or simulated walkthroughs described as user tests.
- A path from model output to a bank tool that skips the gate, or an irreversible action that runs without a matching approval.
- A missed target reported as met. Misses are reported as misses.

## 4. Approach

### How the build is run

| Option | What it is | Trade-off |
| --- | --- | --- |
| A. As the hand-off wrote it | Omar sets up, pastes prompts, runs the script, unblocks it | Rejected: Omar wants to do none of it |
| **B. One session builds everything (chosen by Omar, Dec 18)** | The session does the human steps and writes all the code itself, with subagents. Small scripts do what the hand-off's build script did besides starting sessions (A21) | Everything is visible in one place and nothing runs in the background. The two things that make the results believable are kept by the scripts: acceptance checks are written by a fresh agent before any code and locked by checksum outside the repo, and the held-out cases are written and solved by separate sessions in a folder this session can't read. What is given up: nothing restarts the work if the session ends, and the builder is one long session whose context is summarised many times, so it leans on tags, `build/PROGRESS.md` and the log |
| C. A supervisor drives the hand-off's script | A supervisor runs `scripts/build.sh`, which starts a separate session per milestone, with a scheduled task to restart it | The first design of this spec. Dropped at Omar's request for one session |

The session pauses after M1. M1 measures what a conversation costs, so the projection can be checked against the spending ceiling before the long paid runs start.

### Where it runs

| Option | Verdict |
| --- | --- |
| **This Windows machine, in Git Bash, with every toolchain in a pinned container (chosen)** | Claude Code and the GitHub CLI are already logged in here, so no person has to sign in anywhere. The host needs only bash, make, git, gh, jq and Docker, all present. Python, Node and Playwright run in one pinned `dev` image, the same one CI uses, so Windows differences can't reach the code |
| WSL2 Ubuntu | Rejected: Claude Code and `gh` would need a person to log in there, or credentials copied between environments |
| A cloud VM | Rejected: a person would have to rent it and log in |

Cost of this choice: file access through a container mount on Windows is slow, so `make check` takes longer than on Linux. Virtual environments and `node_modules` live in named volumes to limit that.

### How this spec reaches a later session or an agent

The milestone prompts are copied word for word and name only `HANDOFF.md` and `CLAUDE.md`. `CLAUDE.md` is loaded into every session and agent, so amendment A3 adds a short section to it that points here and says how to resume. No prompt text changes.

## 5. What Claude can't do, and what happens instead

| Item | Why not | What happens |
| --- | --- | --- |
| Model API keys | Only the account holder can create and pay for them. None exist on this machine today | **Hand-over 1.** One OpenRouter key, `OPENROUTER_API_KEY` in `.env` (A22). Omar will supply it when the build needs it. Without it the session completes M0, then stops and says what is missing. It continues when Omar says the keys are there. No experiment can run without a key |
| A spending ceiling | It is Omar's money | **Hand-over 2, done Dec 18: $20.** One number for all paid model calls, CI included, in `TELLER_BUDGET_USD=20`. It covers OpenRouter spend only, not Claude Code. A second number matters only if Claude Code on this machine is billed per token: the cap on each of the few separate sessions (`BUILD_USD_PER_RUN`, default 100) |
| Human review of the judge's labels | The rubric asks whether the judge was checked against human labels. A model can't be that human | The report says "draft labels, awaiting review", the hand-off's own wording. Part of C9 stays unearned. `make review-labels` stays available; if Omar ever spends the 30 minutes, the report updates itself |
| Tests with five real users | Same reason | The report says "six simulated walkthroughs". C3 stays short of full marks, as the hand-off already states |
| The course's rules on AI use | The supervisor has no access to them | The report's Methods section states exactly how the work was produced. Whether that is allowed is not checked by anyone |

The session picks everything else, by rule, and logs each pick: model IDs (A19), what to do when a check can't pass.

### What approving this spec authorizes

The hand-off asked Omar to read `.claude/settings.json` and `scripts/build.sh` before approving them, because they decide what runs without him. With the session writing the settings and the scripts that replace the build script, approval of this spec stands in for that reading. It covers exactly these actions, and the session logs each one when it happens:

| Action | Where |
| --- | --- |
| Create `.claude/settings.json` with the hand-off's allow and deny lists as changed by A21, and later add single narrow allow rules when the build is refused a command it needs | This repo |
| Start the four kinds of separate Claude Code session listed in the runbook (section 7) in auto mode, with nobody answering permission prompts | This machine |
| Start Docker Desktop | This machine |
| Set the GitHub repo to private | GitHub |
| Upload the model keys from `.env` to the repo's GitHub Actions secrets | GitHub |
| Push branches under `build/`, open one pull request, and at the end push `main` and tags | GitHub |
| Spend up to the ceiling on model calls | The OpenRouter account |

Nothing outside this list is done without asking.

## 6. Amendments to the hand-off

Each row changes or adds to text in `HANDOFF.md`. The session applies A3 to A5, A16 and A21 while creating the setup files. The rest are carried out by the milestones named in `spec/02-milestones.md`.

### Changes that put Claude in the person's place

| ID | The hand-off says | Change |
| --- | --- | --- |
| A21 | `scripts/build.sh` starts a separate unattended session for the acceptance checks, for each milestone and for each review, retries failures, and tags | One session builds every milestone. There is no `scripts/build.sh`. Its other functions move to `scripts/lib.sh`, `accept.sh`, `heldout.sh` and `milestone.sh` (runbook section 7), which the session may not edit after kickoff. Acceptance checks are written by a fresh agent and locked before any code. Each milestone is reviewed by a fresh read-only agent before `milestone.sh close` will tag it. The case author, the case solver, the dev-case solver and the repair reviewer remain separate sessions. The Stop hook is dropped. A21 replaces A1, A2 and A11, and where any other text mentions the build script, a watchdog or a scheduled task, A21 wins |
| A15 | Omar creates the repo, pastes the bootstrap prompt, completes the setup list, runs the script, reads logs when it stops, and runs the after-build steps | The session does all of it, under the rules in the runbook. It keeps `build/SUPERVISOR_LOG.md` so another session can take over |
| A16 | Install Node 22, uv and the rest; "run it on a machine you don't mind Claude Code working on alone, ideally a virtual machine" | Host is this machine in Git Bash. All Python and Node work runs through `make` in the pinned `dev` image. `CLAUDE.md`'s "one test file" command becomes `make test T=tests/path/test_x.py`. The Makefile sets `SHELL := bash` and exports `MSYS_NO_PATHCONV=1` so Git Bash doesn't rewrite container paths |
| A17 | When an acceptance check stops the build, Omar reads the log and decides | A check that is itself wrong may be repaired by the supervisor only through the procedure in the runbook: an independent reviewer agent must agree the repair tests the same requirement, and every repair is listed in the report's Methods section |
| A18 | "Create a private GitHub repo" | The repo exists but is public and empty. The supervisor sets it to private before the first push |
| A19 | "Use exact, dated model IDs" in `.env`, chosen by Omar | The session lists the models the key can reach and picks by the rule in the runbook. The picks and the reason go in decision record 004 |
| A22 | Model keys per provider; the judge "different family from the agent"; three models compared; three labeller models "on at least two models"; a second provider as fallback | Omar chose (Dec 18) OpenRouter as the only gateway, one key `OPENROUTER_API_KEY`, and **DeepSeek V4.1 Flash as the only model**, with a $20 ceiling for everything. OpenRouter offers three dated snapshots of it that support tool calls, and the roles are spread across them so that no role grades or plays against its own snapshot: agent roles (strong, cheap, reflection) on `deepseek/deepseek-v4.1-flash` (snapshot 2026-09-10, the one Omar named); simulated customer and fallback on `deepseek/deepseek-v4.1-flash-1017`; judge on `deepseek/deepseek-v4.1-flash-1214`; the model comparison across all three; labellers on the two that aren't the judge. IDs are written as LiteLLM strings, `openrouter/deepseek/<id>`, and decision record 101 records each `canonical_slug`. What this costs, stated in the report: the judge is the same model family as the agent, so part of C9's "different family" requirement is unmet; the model comparison compares snapshots of one model, not three models; there are two labellers, not three; and OpenRouter, and DeepSeek behind it, are single points of failure, so the fallback guards against a bad snapshot, not an outage. `task_102`'s language judge is pointed at the judge snapshot if τ-bench allows setting its model (M0 contract test); otherwise the task is left out as contracts section 1 says |

### Fixes and gaps

| ID | The hand-off says | Problem | Change |
| --- | --- | --- | --- |
| A1 | `until milestone … > "build/logs/$m.txt" 2>&1`, and a retry note that says to read `build/logs/$m.txt` | The redirect empties that file at the start of every try, so the retry session is told to read a log that has just been wiped | Replaced by A21: there is no retry loop |
| A2 | `TELLER_BUDGET_USD` is set during setup, before M1 measures cost | The cap would be a guess | M1 writes `docs/cost-projection.md`, and the session checks it against the ceiling before M2 (runbook section 4) |
| A3 | `CLAUDE.md` text as given | Sessions wouldn't know this spec exists. Work isn't committed until a milestone ends, so a failed try leaves the retry with no record of what was done | Add the section shown in the runbook: read the spec, run everything through `make`, use the Bash tool, commit after each work package, keep `build/PROGRESS.md` |
| A4 | `.env.example`: `TELLER_BUDGET_USD= # hard stop per run` | The Paid runs section treats it as the total for all experiments | Comment becomes "hard stop for all paid experiments together". Add `TELLER_RUN_BUDGET_USD`, `TELLER_MODELS_COMPARE` and `TELLER_MODEL_LABELERS` |
| A5 | Bootstrap creates a fixed list of files | Shell scripts with Windows line endings fail in bash | Bootstrap also creates `.gitattributes` with `* text=auto eol=lf` |
| A6 | Paid runs total 3,470 conversations | Several paid runs the milestones require aren't in the table (list below) | `budget.py` carries the extra rows. Planning total about 4,720 |
| A7 | Ten decision records, 001 to 010; elsewhere "record it in `docs/decisions/`" | Early sessions logging deviations would take the numbers 001 onward before the ten graded records exist | 001 to 010 are reserved for the hand-off's table. Build notes and deviations are numbered from 101 |
| A8 | M2 builds the judge (step 6) before running the baselines (step 9) | The judge's 60 transcripts come from those baseline runs | In M2 the baselines run before the judge work. For the same kind of reason the τ-bench split is computed in M1, which needs dev tasks for its pilot; M2 still freezes and hashes it |
| A9 | CI counts 60 cases from M3; held-out cases stay outside the repo until the final run | Only 24 case files are in the repo between M2 and M10 | Until unseal, the check is 24 valid dev files plus 36 held-out entries in `evals/cases/index.csv` whose hashes match `evals/splits/SPLITS.sha256`. After unseal it is 60 valid files matching those hashes |
| A10 | "Open a pull request from a `build/` branch that breaks a prompt, confirm CI blocks it" | Nothing pushes `main`, so there is no remote base. The live gate needs model keys in GitHub Actions. On a private repo with a free plan a failing check doesn't prevent a merge | `make blocked-pr` pushes `build/base` and `build/bad-prompt`, opens the pull request between them, tries to add a rule that requires the check, waits, and saves the result. If the plan refuses the rule, the evidence says so and rests on the failed check. The supervisor sets the CI secrets |
| A11 | Stop hook: `[ ! -f Makefile ] \|\| make check 1>&2 \|\| exit 2` | Which shell runs a hook on Windows isn't certain. And if a check can't pass honestly, the hook keeps the session going until its money runs out, while `CLAUDE.md` says to leave it failing and explain | Replaced by A21: the hook is removed. `milestone.sh close` runs acceptance, and acceptance is the gate |
| A12 | Red-team row: 120 attacks × 2. Elsewhere: report both "all approvals granted" and "all declined" | That is three runs, not two | The defended run grants all approvals. Attacks that reached an approval request are rerun with all declined, at most 120 more |
| A13 | Case quotas are by category only | Scenario targets S1 to S5 are judged on held-out cases, and a scenario could end up with none | `QUOTAS.md` also requires at least 4 held-out cases per scenario |
| A14 | The instructor adds an unseen case with `make case FILE=…` | They need the format, and an unseen case has no blind solve | Ship `evals/cases/TEMPLATE.yaml` and `docs/CASE_GUIDE.md`. `make case` validates everything except the blind solve and prints that the case is unverified |
| A20 | "Facts from the code that shape the build" | Reading the pinned commit confirmed most facts and corrected or added several that change the design | The corrected list is `spec/01-contracts.md` section 1. The ones that matter most: the benchmark's default search mode needs an OpenAI key and a sandbox that doesn't run on Windows, so every run sets `bm25`; a hidden tool must be unlocked before it is called; a call to a hidden tool marks the graded database even when it fails |

### A6: paid runs missing from the hand-off's table

These are estimates made for this spec. M1's measured cost replaces them. At OpenRouter's prices for DeepSeek V4.1 Flash on Dec 18 (about $0.05 to $0.15 per million input tokens, $0.40 to $0.60 per million output, cached input far cheaper), a bank conversation should cost well under a cent, so $20 may cover most of the planned runs; M1 decides, and `budget.py` drops rows in the order below if it doesn't.

| Run | Needed by | Conversations | If the budget is short |
| --- | --- | --- | --- |
| Simulator recording, live | M3: recorded traffic can't exist without one live run | 320 | Never dropped; it backs a must-have |
| Dev rerun with the gate on, for over-blocking | M6 step 6 | 120 | Never dropped |
| Blocked pull request, live eval gate | M2 step 8 | Up to 120 | Stops at the first threshold breach |
| One nightly run, to show the job works | Evals in CI | About 140 | Dropped first; the job stays, switched off |
| Red team with all approvals declined | A12 | Up to 120 | Dropped third; reported as not run |
| Adaptive attacks, both arms | M7 step 5 | About 60 | Kept |
| Message fuzzing, live pass | M6, once the gate exists | 50 | Dropped second; the scripted-model version in `tests/` remains |
| Unanswerable questions | M2 with the single agent, M8 with the shipped system: 15 each | 30 | Kept |
| Single-agent baseline on dev | M2 step 9. The hand-off's row covers only the workflow | 120 | Never dropped |
| Re-recording the CI and browser-test sets | The last work package of every milestone that changes what the agent sends a model | About 110 | Never dropped; `make check` depends on them |
| A fifth final arm, only if the single agent ships | The shipped system needs a held-out arm with learning | 180 | Never dropped |
| Persona walkthroughs, two rounds | M9 step 5 | About 42 | Kept |
| Examiner drills, two sets | M10 step 3 | About 16 | Kept |
| **Added** |  | **About 1,250, or 1,430 with the fifth arm** |  |

After these three, `budget.py` drops rows in the hand-off's order: τ-bench held out, the third model, GEPA. Judge, labelling, reranker and DeepTeam's own model calls aren't conversations; `budget.py` reserves them as separate lines. The ledger keeps 15% unreserved for reruns after a crash, and for one extra recording of the 320 sessions if the old one can no longer replay. CI spend is a row in the same ledger. Every dropped row is named in the report.

## 7. This machine, checked today

| Item | Found | Supervisor's action at kickoff |
| --- | --- | --- |
| Repo | No commits. Remote `origin` set. GitHub repo is public and empty. `HANDOFF.md` was not in the folder | Copied `HANDOFF.md` from `Downloads` into the root (done, not committed). Set the repo to private (A18) |
| Claude Code | 2.1.329, at or above the 2.1.259 the script needs. `--permission-mode auto`, `--permission-prompts none`, `--max-budget-usd` and `--output-format json` all exist | Smoke test proves auto mode is enabled for the account and that hooks run |
| GitHub CLI | Logged in, with `repo` and `workflow` scopes | None |
| Docker | 29.2.1 installed; Docker Desktop present; daemon not running | Start Docker Desktop and wait for the daemon |
| Host tools | bash, make 4.4.1, jq, sha256sum, git present. Node 24 and Python 3.14 on the host | None. Node 22 and Python 3.12 come from the `dev` image |
| gitleaks | Not installed | None. It runs from a pinned image |
| Model API keys | None in the environment | Hand-over 1 |
| τ-bench pin | Commit `d92229001ad574251e4696545abcae1e74c3edaf` exists, dated 2026-12-08, and downloads (about 85 MB). Its interfaces were read for this spec | None |
| `~/.teller` | Doesn't exist yet | `scripts/lib.sh` creates it at `C:\Users\omars\.teller` |

## 8. Order and critical path

```text
kickoff → setup files → accept checks written and locked
M0 foundation ─→ M1 tools, core, baselines ─→ [checkpoint: costs] ─→ M2 evaluation + held-out vault
                                                                      │
              M3 monitoring and traffic ←────────────────────────────┘
              M4 retrieval and memory
              M5 multi-agent, models          (needs M2 cases, M4 retriever)
              M6 gate, approvals, audit       (needs M5 plan for rule R5)
              M7 guards, red team             (needs M6 gate for "defenses on")
              M8 learning, canary, A/B        (needs M3 simulator, M6 gate, M7 attack subset)
              M9 web app, confidence, personas (needs M6 approvals, M8 versions)
freeze → one held-out run → M10 report, drills → publish
```

The milestones run strictly in this order; `milestone.sh close` refuses any other. What decides whether the project finishes:

1. **M0's contract tests.** They prove or disprove every fact the design rests on. A wrong fact found here costs an hour; found in M5 it costs days.
2. **M1's host for τ-bench and the cost measurement.** Every later number flows through that host.
3. **M2.** It is the largest milestone (15 rubric points), it creates the held-out vault that can't be redone casually, and its acceptance checks are the strictest. If one milestone needs several attempts, expect this one.
4. **Recorded mode staying deterministic.** The no-key `docker compose up` must-have depends on byte-identical model requests on every replay. See `spec/01-contracts.md`, section 3.
5. **The five-minute limit on `make case`.** Five runs go in parallel from M2 on, and the multi-agent design in M5 is held to the same limit.
6. **The session staying open.** Nothing restarts the work. If the session or the machine stops, the build waits until a session is told to continue; it then resumes from the tags, `build/PROGRESS.md` and the log. The session ends its own turn before the end in only two cases: a key or ceiling is missing after M0, or a dead end written to `build/NEEDS_INPUT.md`.
