# 200: One CI run is the evidence for M3 to M9

**Date:** 2026-12-19. **Asked by:** the owner ("dont run ci for m4-m9"), who then chose "reuse M3's CI
run as evidence for M4–M9".

- `scripts/supervisor/ci_push.sh` ran once, for M3, on commit `606bc38`. GitHub Actions run
  50514300767 passed all four jobs: `check`, `musthaves`, `secrets` and `protected`.
- `606bc38` contains all of M4 to M9's code: every parallel branch had been merged before it.
- `docs/evidence/ci/M4.json` to `M9.json` are copies of `M3.json`. Each names that same run and
  commit.
- The acceptance check (`ci_evidence` in `build/accept/lib.sh`) asks for a green run on an ancestor
  of HEAD and confirms it with GitHub. This run meets that.
- No milestone after M3 has a CI run of its own. A change committed after `606bc38` was checked by
  `make check` locally, not by CI.
