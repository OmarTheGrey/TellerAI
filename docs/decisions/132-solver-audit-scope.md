# 132: What the blind-solve audit refuses

**Context:**
- Decision 131 made `make seal` refuse a solve if the solver session's transcript names any path outside its solve folder, the temp folder or Claude's plugin folders.
- The first held-out solve made two such calls:
  - a `Read` in its own session folder, `~/.claude/projects/<solve folder>/`, where Claude Code keeps that session's large tool outputs
  - a `Bash` call naming a folder above the solve folder (a home listing)
- Neither place holds answers (the vault's `kit/`) or agent code (the repo).

**Decision:**
- Two kinds of path are warnings: the solver's own session folder, and a folder that contains the solve folder.
- Every other outside path still refuses the solve, including:
  - the vault outside `solve/`
  - the repo
  - any other `~/.claude` folder, which includes other sessions' transcripts
  - any other folder
  - a `..` component
- The seal prints each warning with the session, the tool and the class of the path, never a file name.

**Test:** `tests/evals/test_solver_audit.py::test_harmless_places_outside_the_folder_warn_but_do_not_refuse` covers both sides:
- The two harmless places pass.
- Another session's transcript folder still refuses.

**Cost if wrong:** a listing of a folder above the solve folder shows names only. It shows no file contents, and any read that followed would still be refused.
