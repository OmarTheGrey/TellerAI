# 131: The blind solves are audited, not sandboxed

**Context.** The dev solver (`scripts/solve_dev.sh`) and the held-out solver (`scripts/heldout.sh`
through `scripts/lib.sh`'s `run`) are separate `claude -p` sessions with `--permission-mode auto`,
on the same disk as the answers: the dev cases in the repo, and the author's cases in the vault next
to `solve/`. Nothing but the instruction "use only the files in this folder" kept them blind (M2
review I6). `heldout.sh` and `lib.sh` are locked, so the held-out session itself can't be changed.

**Options.** Run the solver in a container mounting only its folder (it would need Claude Code and
its sign-in inside the container, which the locked `lib.sh` doesn't do); audit what the session
did, from the transcript Claude Code keeps for every session.

**Evidence.** `tests/evals/test_solver_audit.py` (reads inside the solve folder, the temp folder and
Claude's plugins pass; a read of `../kit/cases`, of the vault's `kit/` or `sealed/`, or of the
repo's dev cases is refused; no transcript fails closed; nothing prints a path).
`tests/evals/test_vault.py::test_seal_refuses_a_solve_that_read_outside_its_folder`. A scratch run
on 2026-12-19 of `make seal` with `CLAUDE_PROJECTS` pointing at fake transcripts: refused for a read
of `kit/cases`, sealed onward for a read inside `solve/`, refused with no transcript. The two dev
solves were audited after the fact: 33 and 18 tool calls, none outside their scratch folders
(`results/solve_dev/`).

**Decision.**

- `evals/solver_audit.py` reads every tool call in a session transcript (file paths, glob and grep
  patterns, paths in shell commands) and counts any path outside the solve folder, the system temp
  folder and `~/.claude/plugins` or `skills`, or any `..` component. It prints counts only.
- `make seal` (`scripts/seal.sh`) takes the session ID from the solver's log in `solve/build/logs/`,
  finds its transcript folder under `~/.claude/projects`, mounts it read-only, and audits every
  session run in that folder before validating anything. A violation or a missing transcript
  refuses the seal; the result goes to `solver-audit.json` in the vault.
- `make solve-dev` audits its session the same way before using its solutions.

**What isolation remains.** None at run time: a solver could still read outside its folder; the
audit makes the seal refuse such a solve afterwards. The audit sees only paths it can recognise in a
call: a path built inside a script, or read by a program the solver wrote, could escape it. The
session's own transcript is the evidence, so the audit trusts Claude Code to record every tool call.

**What would change it.** A sandboxed runner for `claude -p` that `lib.sh` could use.
