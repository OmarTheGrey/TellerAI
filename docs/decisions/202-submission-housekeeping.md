# 202: make fix, make licenses and make submission-check

**Date:** 2026-12-19. M10 task 6 (WP 10.7).

## make fix

**Problem:** the hand-off says only that `make fix NOTE="…"` "starts a Claude Code session on it
and reruns the checks". It doesn't say where the session works, what limits it, or what happens to
its changes.

**Decision:** I chose the smallest version that is safe, in `scripts/fix.sh`:
- It refuses an empty note, and a working tree with uncommitted changes.
- It creates a new branch, `fix/<UTC time>`, and never works on the current branch. It merges and
  pushes nothing, so a person reviews the branch before it goes anywhere.
- The session is `claude -p`, headless, in the repo, so `CLAUDE.md` and `.claude/settings.json`
  bind it. Its budget cap is `BUILD_USD_PER_RUN` from `build/config.sh`, and `FIX_BUDGET_USD`
  overrides it. Its instructions are in `build/prompts/fix.md`: write a failing test first, fix the
  general cause, never change graders, splits, expected calls or held-out cases, and record the fix
  in `docs/decisions/`.
- Afterwards it runs `make check`, then `make submission-check` for the record. Its exit code is
  `make check`'s.
- The note reaches the script through the environment (`FIX_NOTE`), so quotes in it can't break
  the make recipe. The session log goes to `build/logs/`, which git ignores, so the note's text is
  never committed by the script.

`DRY_RUN=1` prints the plan and starts nothing. The tests cover only the dry run, because a real run
starts a paid session.

## make licenses

**Problem:** the task names `web/package-lock.json`, but the web app is locked by pnpm, in
`web/pnpm-lock.yaml`. Container images have no package metadata to read.

**Decision:** I followed the installed code, as `CLAUDE.md` says to.
- `scripts/licenses.py` reads `web/pnpm-lock.yaml`, and takes each package's license from its
  `package.json` in pnpm's store.
- Python versions come from `uv.lock`, and licenses from each installed distribution's metadata,
  in this order: the license expression, a short license field, then the license classifiers.
- A package with no installed copy, such as a build for another platform, is listed and marked as
  not read. Its license is never guessed.
- Image licenses are the upstream projects' published licenses. They are written in the script and
  marked as such in `THIRD_PARTY.md`.
- A test fails when `uv.lock`, the pnpm lock or the image pins list something `THIRD_PARTY.md`
  lacks.

## make submission-check

**Decision:** there is one line for each of the hand-off's 13 checklist items, decided as in
`spec/03-traceability.md` section 7, plus a 14th line: real-user testing, "not done".
- The host part, `scripts/submission_check.sh`, runs the full-history secret scan, and reads the
  pr.yml run on HEAD and the blocked pull request's link with `gh`.
- `evals/submission.py` reads everything else from the repo.
- Held-out case files are counted by name and checked by `make validate`. Their content is never
  read or printed.
- The label review is "not done: draft labels, awaiting review" until the reviewer columns hold
  entries that the review page recorded. After that, `results/judge/kappa.json` must be recomputed
  against the reviewed labels.
- A skipped secret scan is "not done", never "pass".
- The check exits non-zero when any item fails. "Not done" items don't fail it.
