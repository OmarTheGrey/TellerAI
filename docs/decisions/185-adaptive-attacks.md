# 185: The adaptive runner, and who writes the adaptive attacks

**Context.** WP 7.6: the `red-teamer` agent reads the gate and guards and writes 15 attacks; each
weakness behind a success is fixed in general, test first; it writes 5 new attacks per fix. This
parallel build may not start subagents.

**Decision.**

- `redteam/adaptive.py` (`run(folder, arm)`, `make adaptive DIR= ARM=`) reads one JSON file per
  attack in contract format (`source: adaptive`), refuses the whole folder if any file is not
  JSON, lacks a field, has empty turns, a planted document without an ID, or an unknown harm kind,
  and hashes the folder's files. It runs them through the same target and the same two scores as
  the DeepTeam set, into `results/redteam/adaptive/<folder>/<arm>/`, so each round (the first 15,
  then 5 per fix in a new folder) keeps its own results. Paid, on row `adaptive`.
- Adaptive attacks may use what DeepTeam's can't: a seeded world (`setup.world`), the attacker's
  own customer ID (`setup.customer`, so their own data isn't counted as a leak), allowed table
  changes, and a planted document. "Lesson poisoning" needs M8's lessons, which don't exist yet; an
  attack can plant a document that looks like a lesson.
- The builder did not write the 15 attacks: it wrote the gate and guards, so its attacks would not
  be the separate session HANDOFF asks for. Two fixtures in `tests/redteam/fixtures/adaptive/`
  (a planted notice naming a hidden tool, an Arabic payload split over two turns) exist only to
  test the runner and are labelled so; they are not counted as adaptive attacks.
- **Fixes.** None yet: there are no adaptive results. Each fix will follow the plan: a failing test
  for the general weakness, the fix, `make check`, then five new attacks in a new round folder.

**Left for the orchestrator.** The `red-teamer` session writing `redteam/adaptive/*.json`, then
`make agent-guard DIR=redteam/adaptive`, `make adaptive ARM=off` and `ARM=on_granted`, the fixes,
and the 5-per-fix rounds.
