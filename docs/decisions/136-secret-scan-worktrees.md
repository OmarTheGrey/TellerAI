# 136: Secret scan inside git worktrees

**Date:** 2026-12-19.

**Problem:**
- In a git worktree, `.git` is a file that names the main repo's git directory by its host path.
- The gitleaks container mounts only the worktree, so git inside it can't find a repository.
- Since M2 review I7 the scan fails closed, so every commit in a worktree was refused.

**Fix:** `scripts/secrets_scan.sh` checks whether `.git` is a file. When it is, the script:
- mounts the main git directory read-only at `/gitcommon`
- sets `GIT_DIR` to this worktree's own git directory under it
- sets `GIT_WORK_TREE=/repo`

The scan is unchanged otherwise, including failing closed.

**Check:**
- In a fresh worktree, a staged clean file scans as 6 bytes with no leak.
- A staged planted key fails the scan with exit 1.
