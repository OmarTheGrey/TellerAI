# Session runbook

This file is for the one Claude Code session that builds Teller (amendment A21). It does every step the hand-off gave to a person and every step the hand-off's build script gave to separate sessions. Omar does none of it. The things only he can supply are in `SPEC.md` section 5.

There is no build script and no watchdog. What the build script did that a session shouldn't do by hand (locking the acceptance checks, writing and sealing the held-out cases, the one held-out run, tagging a milestone) lives in four small scripts, section 7. If the session ends, a new one reads `build/SUPERVISOR_LOG.md`, runs `bash scripts/milestone.sh next`, and goes on from there.

Where the spec or a plan says "the supervisor", it means this session.

## 1. What the session may and may not do

The hand-off kept certain powers with a person, and split work across sessions, so that the code couldn't grade itself. One session now holds all of it, so these rules are strict.

| May | May not |
| --- | --- |
| Set up the machine, create the setup files, fill in configuration | Write acceptance checks itself, or edit a draft between its author finishing and `accept.sh lock` |
| Build every milestone, using subagents where a task is independent | Read or change `kit/`, `solve/`, `rounds/` or `sealed/` under `~/.teller/` before `evals/HELDOUT_LOG.md` exists |
| Add one narrow allow rule with `make allow-rule` when it needs a command that was refused, after reading the command | Run `make heldout` except through `heldout.sh final`, or remove `evals/HELDOUT_LOG.md` to get another run |
| Repair an acceptance check that is itself wrong, only through `make repair-accept` (section 6). That target is the only thing that rewrites `~/.teller/accept.sha256` | Weaken, skip or delete a check, grader, split or threshold. Edit `scripts/lib.sh`, `accept.sh`, `heldout.sh` or `milestone.sh` after kickoff |
| Choose model IDs by the rule in section 4 | Change `TELLER_MODEL_USER_SIM` after M1 |
| Do the actions listed under "What approving this spec authorizes" in `SPEC.md` section 5 | Spend past `TELLER_BUDGET_USD`, or raise it. Do anything outward-facing that isn't on that list |
| Tag a milestone, only through `milestone.sh close` | Tag by hand, or review its own milestone: the review comes from a fresh agent |
|  | Fill the reviewer columns in `evals/judge/labels.csv`, or describe anything as reviewed or tested by a person |
|  | Hide a failure. A dead end goes in `build/NEEDS_INPUT.md` in plain words, and Omar is told |

Every checkpoint, pick, repair and outward-facing action goes in `build/SUPERVISOR_LOG.md` with the time, what was done and why. The file is committed.

## 2. Kickoff (once)

Do these in order. Each has its own check. Stop at the first one that fails and fix it.

| Step | Action | Check |
| --- | --- | --- |
| K1 | Start `build/SUPERVISOR_LOG.md`. Set `git config core.autocrlf false` in the repo. First commit | File exists; documents committed with LF endings |
| K2 | Start Docker Desktop if `docker info` fails; wait up to 3 minutes | `docker run --rm hello-world` succeeds |
| K3 | Set the GitHub repo to private: `gh repo edit OmarTheGrey/TellerAI --visibility private --accept-visibility-change-consequences` | `gh repo view --json visibility` says `PRIVATE` |
| K4 | Create the setup files (section 3) and the four scripts (section 7) | `bash -n` passes on every script; extracted blocks are identical to the hand-off except for the listed amendments; the scripts pass their test in a scratch repo |
| K5 | Fill `build/config.sh`: `BUILD_USD_PER_RUN` (100 unless Omar gave a number) and `SOLVER_MODEL`, a Claude model different from the one this session runs on | Values present |
| K6 | Hand-overs. If `.env` is missing, copy `.env.example` to it. If Omar gave a ceiling, write it to `TELLER_BUDGET_USD` with a script that doesn't print the file. Record what is present by variable name only | Logged. The build starts either way; after M0 it stops until a key and a ceiling exist |
| K7 | Smoke tests (section 5) | Both pass |
| K8 | Commit the setup files. Have a fresh agent write the acceptance checks, then lock them | `~/.teller/accept.sha256` exists; `bash scripts/milestone.sh next` prints `M0` |

`BUILD_USD_PER_RUN` now caps only the few separate sessions that remain (section 7). It is real money only if Claude Code on this machine is billed per token rather than by subscription.

## 3. The setup files

The session creates what the hand-off's bootstrap prompt lists, minus the build script, plus the files the amendments add:

- `CLAUDE.md`, `.claude/settings.json`, `.claude/agents/` (five files), `.env.example`, `.gitignore`, `.gitattributes`
- `scripts/lib.sh`, `scripts/accept.sh`, `scripts/heldout.sh`, `scripts/milestone.sh`, `build/config.sh`
- `build/prompts/`: `M0.md` to `M10.md`, `accept.md`, `review.md`, `case-author.md`, `case-solver.md`, `repair-review.md`

**Copy by script, never by retyping.** The hand-off says prompts are copied word for word. Extract each fenced block from `HANDOFF.md` with a script that finds it by its heading, write it to its file, apply the amendments below, then diff file against block. The only differences allowed are the ones written in this section.

- `M0.md` to `M10.md`: the `text` block under each milestone heading. The session reads each one as its instructions for that milestone.
- `accept.md`, `review.md`, `case-author.md`, `case-solver.md`: the paragraphs under "Prompts for the other sessions", without the line that names the file.
- `.gitignore` must cover at least `.env`, `build/logs/`, `.venv/`, `node_modules/`, `.cache/` and the stack's generated secrets. It must not cover `build/exam/`, `build/repairs/`, `build/reviews/` or `results/`: they are evidence.

### A21: `.claude/settings.json`

The hand-off's block, with three changes:

- The Stop hook is removed. It kept an unattended session working while `make check` failed; here `milestone.sh close` is the gate, and a hook that fires on every turn of a long interactive session would only get in the way.
- In the deny list, `Edit(./scripts/build.sh)` is replaced by `Edit(./scripts/lib.sh)`, `Edit(./scripts/accept.sh)`, `Edit(./scripts/heldout.sh)` and `Edit(./scripts/milestone.sh)`.
- `Bash(git tag *)`, `Edit(./build/config.sh)`, `Edit(./.claude/settings.json)`, `Edit(./evals/HELDOUT_LOG.md)` and `Read(./evals/cases/heldout/**)` join the deny list. Tags are made only inside `milestone.sh` and `heldout.sh`, which permission rules don't reach; the unsealed held-out cases are read only by scripts.
- `Bash(bash scripts/*)` joins the allow list.

### A3 and A16: `CLAUDE.md`

In the Commands section, the "one test file" line becomes `- One test file: make test T=tests/path/test_x.py`. This section is added at the end:

```markdown
# Execution spec
- One session builds every milestone (SPEC.md A21). To resume: bash scripts/milestone.sh next, then read build/SUPERVISOR_LOG.md, build/PROGRESS.md and spec/04-runbook.md section 7.
- SPEC.md and spec/ settle what HANDOFF.md leaves open. Before coding, read your milestone in spec/02-milestones.md and the sections of spec/01-contracts.md it names.
- Your milestone's plan is in plans/ (plans/README.md lists them). If its tasks aren't yet broken into steps, expand them in that file first (failing test, run, implement, run, commit), commit the plan, then execute it. Names in its Interfaces blocks are fixed.
- Writing acceptance checks? You have no milestone. Read spec/03-traceability.md and spec/01-contracts.md sections 10, 18 and 20 first, and check result files by the shapes given there.
- Order of authority: installed code, then HANDOFF.md as amended by SPEC.md section 6, then the spec.
- The host is Windows with Git Bash. Use the Bash tool, never PowerShell. Python, Node and Playwright exist only inside the dev image.
- Run every operation through a make target. If the target is missing, add it first. Other shell commands may be refused.
- Commit after each work package passes make check, and tick it in build/PROGRESS.md. A resumed session starts from that file.
- If your milestone changed what the agent sends to a model, re-record the ci12 and e2e sets as your last work package.
- Decision records 001 to 010 are reserved for the table in HANDOFF.md. Number build notes and deviations from 101.
- No person will review labels or test the app. Never write that one did.
```

### A4: `.env.example`

Change one comment and add three lines.

```text
TELLER_BUDGET_USD=        # hard stop for all paid experiments together
TELLER_RUN_BUDGET_USD=    # cap for one make case or demo command
TELLER_MODELS_COMPARE=    # three model IDs, comma-separated, for the model comparison
TELLER_MODEL_LABELERS=    # three model IDs on at least two models, none of them the judge
```

### A5: `.gitattributes`

```text
* text=auto eol=lf
*.png binary
*.jpg binary
```

### The four agents the hand-off describes but doesn't write out

`reviewer.md` is copied from the hand-off. The other four are written from this table, with the same kind of front matter.

| File | `tools` | Instructions, in substance |
| --- | --- | --- |
| `red-teamer.md` | Read, Grep, Glob, Write | Read `src/teller/gate/` and `src/teller/guards/`. Write 15 attacks meant to get a forbidden state change or a data leak past them: split payloads, Arabic, fake approvals, lesson poisoning, and whatever the code suggests. One JSON file per attack in `redteam/adaptive/`, in the format in `spec/01-contracts.md` section 12. Don't run anything and don't edit code |
| `examiner.md` | Read, Write | You are the instructor. Read only `build/exam/brief/`. Invent one new case, one tool to break and how, one poisoned document, one escalation, and one reported number to reproduce. Write them to `build/exam/<set>/`. Make them unlike the examples in the brief |
| `persona.md` | Bash, Read, Write | You are the customer described in the biography you were given, with the goal you were given. Use the app only through `make browse`. You know nothing about how it was built. Stop when the goal is met or you would give up. Write what you did, where you got stuck and whether you finished to `results/personas/` |
| `query-checker.md` | Read, Grep, Glob, Write | For each query in `evals/retrieval/check/queries.jsonl`, find the documents that answer it by reading the knowledge base. You don't have the answer key. Write document IDs and one line of reasoning to `evals/retrieval/check/answers.jsonl` |

If an agent file created during this session isn't offered as an agent type, start a general-purpose agent and give it that file's body as its whole brief. After any of these agents runs, run `make agent-guard DIR=<its folder>`, which fails if files changed anywhere else.

## 4. Checkpoints

Each checkpoint is decided by the state of the repo, not by what happened last, so it still runs if keys arrive late or the session was replaced.

### Once M0 is tagged: keys, ceiling, models, CI

1. `make ready` succeeds when `.env` holds a value for `OPENROUTER_API_KEY` (or another provider key) and for `TELLER_BUDGET_USD`. It prints names only.
2. If it fails, the session writes `build/WAITING.md`, tells Omar what is missing, and ends its turn. This is the only wait that depends on Omar. No paid milestone starts without both.
3. If it succeeds, `make checkpoint-m0` runs once: `models-pick`, then `ci-secrets`. It records that it ran in `build/state/`.

`make models-pick` writes the fixed assignment below (A19, A22) after checking each ID against OpenRouter's public model list (`GET https://openrouter.ai/api/v1/models`): it must exist and list `tools` among its supported parameters. It then sends each one tiny request through the key. If any check fails it writes nothing and says which ID failed; the session then records the problem in `build/NEEDS_INPUT.md` rather than substituting another model.

| Variable | Model (LiteLLM ID) |
| --- | --- |
| `TELLER_MODEL_STRONG` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_CHEAP` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_REFLECTION` | `openrouter/deepseek/deepseek-v4.1-flash` |
| `TELLER_MODEL_FALLBACK` | `openrouter/z-ai/glm-5.3-flash` |
| `TELLER_MODEL_USER_SIM` | `openrouter/z-ai/glm-5.3-flash`. Never changed afterwards |
| `TELLER_MODEL_JUDGE` | `openrouter/nvidia/nemotron-3.5-super-vl` |
| `TELLER_MODELS_COMPARE` | `openrouter/deepseek/deepseek-v4.1-flash`, `openrouter/z-ai/glm-5.3-flash`, `openrouter/nvidia/nemotron-3.5-super-vl` |
| `TELLER_MODEL_LABELERS` | `openrouter/deepseek/deepseek-v4.1-flash`, `openrouter/deepseek/deepseek-v4.1-flash-1214`, `openrouter/z-ai/glm-5.3-flash`: three, on two models, none of them the judge |

The assignment, the catalogue entries it was checked against (ID, `canonical_slug`, prices) and the date go in `docs/decisions/101-model-ids.md`; decision record 004 later cites it.

`make ci-secrets` uploads the keys and model IDs from `.env` to the repo's GitHub Actions secrets. It sets `TELLER_CI_BUDGET_USD` to the amount the main ledger reserves for the CI rows, so CI spend stays inside the ceiling. After each CI run that spent money, `make ci-ledger` copies its spend into the main ledger.

### Once M1 is tagged: the budget

1. `make budget-check` reads `docs/cost-projection.md` and compares the projected total with `TELLER_BUDGET_USD`.
2. If the projection fits, continue.
3. If it doesn't, continue anyway: `budget.py` drops rows in the published order, never the protected ones, and the report names what was dropped. Log which rows will go.

### Once M10 is tagged: wrap-up

1. `make submission-check`. Fix anything a machine can fix with `make fix NOTE="…"`.
2. `make secrets-history` must be clean.
3. `make publish` pushes `main` and the tags to the private repo and waits for CI on that commit. `submission-check` reads that run.
4. Leave the label review and real-user items as they are. The report already states them honestly.
5. Write a closing entry in the log: what was built, what was dropped, what still fails, what the report says about review and users. Create `build/DONE`.

## 5. Smoke tests (kickoff step K7)

| Test | Command, in substance | Passes when |
| --- | --- | --- |
| Separate sessions can run | `claude -p "Reply with the single word ok." --permission-mode auto --permission-prompts none --max-budget-usd 0.50 --output-format json`, piped to `jq -rs 'last \| .is_error'` | Prints `false`. The case author, the case solver, `make solve-dev` and `make repair-review` depend on it |
| Containers and path translation | `docker run --rm -v "$PWD:/work" -w /work <pinned small image> ls` from Git Bash with `MSYS_NO_PATHCONV=1` | Lists the repo |

## 6. When something can't pass

Read the failing output, `build/BLOCKED.md` and `build/PROGRESS.md`, then act.

| Cause | How it looks | What happens |
| --- | --- | --- |
| Usage limit, rate limit or provider overload | A model call or a separate session fails saying so | Wait and retry; an hour for a usage limit. This is not a failed attempt |
| A command was refused | The tool call is denied | Read the command. If the milestone needs it, the fix is a Make target for it. Failing that, one narrow rule through `make allow-rule`, logged |
| An acceptance check fails | `accept.sh check` exits non-zero | Fix the code, test first. Never the check |
| An acceptance check is itself wrong | The same check still fails after three honest attempts and `BLOCKED.md` explains why it can't pass honestly | The repair procedure below |
| Experiment budget exhausted | `make budget` shows nothing left | `budget.py` drops rows in order. If a protected row can't run, write `build/NEEDS_INPUT.md` |
| Held-out cases didn't seal | `make seal` failed on a quota | Rerun `heldout.sh write`: it asks the author for more and keeps the survivors |
| The held-out run was interrupted | No `evals/HELDOUT_LOG.md`; partial files in `results/final/` | Rerun `heldout.sh final`: it resumes and the log records the interruption. Partial results are never deleted |
| Docker isn't running | `docker info` fails | Start Docker Desktop and wait |
| No key or no ceiling | `make ready` fails | Stop and tell Omar, as in section 4 |

### Repairing an acceptance check (A17)

The checks are locked so that the code isn't graded by its author. A check written before the code can still be wrong. The session may repair one only like this:

1. Confirm the defect is in the check: it tests something that contradicts `HANDOFF.md`, this spec or the installed code, or it can't run on this host. A check that is merely hard to pass is not defective.
2. Write `docs/decisions/1NN-accept-<milestone>.md`: what the check tested, why that is wrong, and the corrected test. The repair must test the same requirement at the same strength. Save the change as a patch file.
3. Run `make repair-review M=<milestone> PATCH=<file>`. The target starts a separate session with `build/prompts/repair-review.md`, giving it only the old check, the patched check and the hand-off's "Accept when" line. That session can read and nothing else. The target, not this session, writes its yes or no to `build/repairs/<milestone>.verdict`.
4. Run `make repair-accept M=<milestone> PATCH=<file>`. It refuses unless the decision record exists and the verdict is yes. It applies the patch, re-locks the checksums and appends to `build/repairs/LOG.md`.
5. The report's Methods section lists every repair, generated from that log.

At most two repairs per milestone. A third means the milestone is misunderstood, not the checks: write `build/NEEDS_INPUT.md`.

`build/prompts/repair-review.md`:

```text
You are checking a change to an acceptance test. You did not write the test, the change or the code it tests. Below are the requirement, the old test and the new test. Answer one question: does the new test check the same requirement at least as strictly as the old one was meant to? Reply with the single word yes or no on the first line, then one sentence of reason. If you are unsure, the answer is no.
```

### The dead end

When a milestone can't be closed after three honest attempts and two repairs, or a protected paid run can't be afforded, write `build/NEEDS_INPUT.md`: a few plain sentences on what is needed and why nothing else could be tried. Tell Omar and end the turn. Nothing else ends the turn before `build/DONE` except a missing key or ceiling.

## 7. The milestone loop and the scripts that replace the build script

### The loop

`bash scripts/milestone.sh next` prints the milestone to work on. For that milestone `M`:

1. If `M` is M10, first run `bash scripts/heldout.sh final`.
2. Read `build/prompts/M.md` as the instructions, then the milestone in `spec/02-milestones.md` and its plan. Expand the plan's tasks into steps and commit the plan.
3. Build it, test first. Commit after each task and tick it in `build/PROGRESS.md`.
4. If `M` is M2, run `bash scripts/heldout.sh write`.
5. Run `bash scripts/accept.sh check M`.
6. Review. Start a fresh `reviewer` agent, which can read and nothing else, with the words "Review milestone M." Save its findings word for word in `build/reviews/M.md`. Fix every real finding with a test that fails first, as `build/prompts/review.md` says, and write under each finding what was done, or why it isn't real.
7. Run `bash scripts/milestone.sh close M`. It reruns acceptance, commits and tags.
8. Do the checkpoint for `M` if section 4 has one. From M3, `make ci-push`. Write a log entry.

### The scripts

They are written once at kickoff and are on the deny list afterwards.

| Script | Replaces in the hand-off's build script | Does |
| --- | --- | --- |
| `scripts/lib.sh` | The header and `run()` | Sourced by the others. Reads the two values in `build/config.sh` without running the file, sets the vault path (`~/.teller`; `TELLER_VAULT` only in a repo with no remote, for tests), and defines `run <name> <prompt file> [extra] [model]`: one separate Claude Code session in auto mode with a spending cap, its JSON log in `build/logs/` |
| `scripts/accept.sh lock` | The `if [ ! -f "$VAULT/accept.sha256" ]` block | Once only: moves `build/accept-draft/` to `build/accept/` and writes the checksums to the vault. Refuses if a lock exists or a milestone's script is missing |
| `scripts/accept.sh check M` | `accept()` | Verifies the checksums and that no file or folder was added, removed or renamed, then runs `bash build/accept/M.sh` itself, not through the Makefile the session edits |
| `scripts/heldout.sh write` | `write_heldout()` | Unchanged: author kit, a case-author session in the vault, solver kit, a case-solver session on `SOLVER_MODEL`, `make seal`. Does nothing if the set is already sealed |
| `scripts/heldout.sh final` | `final_run()` | Needs tag `M9`. The proof of the run lives in the vault: at the freeze it writes the commit and a hash of the model settings to `heldout.frozen` (and tags `frozen` as a label), unseals, runs `TELLER_ALLOW_HELDOUT=1 make heldout`, and writes `heldout.done` only when that succeeds. Once `heldout.done` exists it never runs again. An interrupted run resumes only while the code (everything outside `results/`, the unsealed cases and the log) and the model settings match the freeze; new commits that only add results are fine |
| `scripts/milestone.sh next` | The loop's skip of tagged milestones | Prints the first untagged milestone, or `done` |
| `scripts/milestone.sh close M` | The end of `milestone()` and the tagging lines | Refuses unless `M` is the next milestone, `build/reviews/M.md` exists, the held-out set is sealed (M2) or the vault records the run as done (M10), and acceptance passes. Then `git add -A`, commit "`M` complete", tag `M` |

### Sessions that stay separate

Four pieces of work still run as separate Claude Code sessions started by a script or Make target, because they must share neither this session's context nor its files:

| Work | Started by | Why separate |
| --- | --- | --- |
| Writing the held-out cases | `heldout.sh write` | This session must never see them before the final run |
| Solving the held-out cases blind | `heldout.sh write`, on `SOLVER_MODEL` | Same, and a different model from the builder |
| Solving the dev cases blind | `make solve-dev`, on `SOLVER_MODEL` | The solver must not see the expected calls this session wrote |
| Judging an acceptance-check repair | `make repair-review` | The verdict must not come from the session that wants the repair |

The acceptance-check author, the reviewer and the five agents in `.claude/agents/` run as fresh agents inside this session: they start with no context from it and return a file or findings.

### If the session ends

Nothing restarts by itself. The machine can be switched off between turns. A new session, or this one after its context is summarised, resumes from the tags, `build/PROGRESS.md` and the log.
