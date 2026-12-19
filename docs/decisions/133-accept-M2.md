# 133: Acceptance repair, M2 held-out hash lookup

**Check:** `build/accept/M2.sh`, `heldout_sealed`, "index.csv: 36 held-out entries filling every quota, hashes in SPLITS.sha256 and in the vault", line 129.

**What it tests:** that every held-out hash in `evals/cases/index.csv` appears in `evals/splits/SPLITS.sha256`. It looks each one up with `grep -qiF "$h" evals/splits/SPLITS.sha256`.

**Why it can't pass honestly:**
- On this host (Windows, Git Bash, GNU grep 3.0), `grep` with both `-i` and `-F` aborts with exit 134 on every input. That includes a one-line file holding `abc` and the pattern `abc`.
- `grep -F` alone works, and so does `grep -i` alone.
- So the check reports "a held-out hash is missing" even when all 36 are present. Counted with `comm`, 36 of 36 held-out hashes in `index.csv` are in `SPLITS.sha256`.
- The check can't pass on the only host it runs on (runbook section 6, step 1).

**Corrected test:** the same lookup, case-insensitive as before. `SPLITS.sha256` is lowercased with `tr 'A-F' 'a-f'` and searched with `grep -qF`. The hashes on the left are already lowercased at line 126.

**Pipe handling:** process substitution is used, not a pipe, so `set -o pipefail` can't turn an early `grep -q` exit into a failure.

**Scope:** nothing else in the check changes.

**Patch:** `build/repairs/M2-grep-iF.patch`. It goes through `make repair-review`, then `make repair-accept`.

**Also affected:** `build/accept/M10.sh:226` uses `grep -qiF` too. It will need the same repair when M10 is checked.
