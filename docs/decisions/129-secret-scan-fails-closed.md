# 129: The secret scan fails closed, and the broken-prompt commit is scanned before its push

**Context.** On this host gitleaks can't read a git worktree from its container: it logs "fatal: not
a git repository" and still exits 0. The commit hook (`make secrets-staged`) therefore let the
broken-prompt commit through, unscanned, before `scripts/blocked_pr.sh` pushed it (M2 review I7).

**Options.** Trust gitleaks' exit code; treat any scanner error as a failure. Keep building the
commit in a worktree; build it with git plumbing in the main checkout.

**Evidence.** `tests/compose/secrets_fail_closed.sh`: inside a worktree with a staged file, `make
secrets-staged` now fails; the main checkout still scans cleanly. `tests/compose/secrets.sh` (a
planted secret caught when staged, by the hook and by the history scan) still passes. A dry run of
the new build in `blocked_pr.sh` produced the four-file commit and scanned it ("1 commits scanned,
no leaks found") without pushing.

**Decision.** `scripts/secrets_scan.sh` wraps every gitleaks scan (`make secrets-staged`,
`secrets-history` and the new `secrets-range RANGE=base..head`): a non-zero exit, a finding, or any
`ERR`, `FTL` or `fatal:` line in the scanner's output fails the scan. The hook runs it, so the hook
fails closed too. `blocked_pr.sh` builds its commit with `read-tree`, `update-index`, `write-tree`
and `commit-tree` in a temporary index (no worktree, no hook bypass) and runs `make secrets-range`
on it before `git push`.

**What would change it.** A gitleaks version that reports read errors through its exit code.
