# 130: Held-out set sealed

**Date:** 2026-12-19.

**What happened:**
- `bash scripts/heldout.sh write` ran a separate case-author session and a separate blind-solver session in the vault.
- The case-author session got no agent code or prompts, and the blind solver got no answers.
- The first seal attempt stopped at the solver audit (decision 131): two calls named paths outside the solve folder.
- Decision 132 sets out which of those places can't leak. Once that change was made, `make seal` ran round 2:
  - 50 cases authored and 50 agreed between author and solver
  - 36 cases sealed to fill the quotas
- The IDs and hashes are in `evals/cases/index.csv` and `evals/splits/SPLITS.sha256`. The cases themselves stay in the vault.

**Before the seal:**
- Rule 5's near-copy check compares tool sequences and argument patterns without values (decisions 124 to 126).
- The author kit runs the same check.

**No session in the build saw case content.** The building session saw only the counts and path classes the seal prints.

**The held-out run** happens once, through `bash scripts/heldout.sh final`, after tag M9.
