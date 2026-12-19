# 182: Bank container hardening (WP 7.3)

**Context.** Contracts section 17: the bank server runs non-root, with a read-only disk, no added
privileges, memory and CPU limits, on a network with no route out. Most of this was already in
`docker-compose.yml` and `mcp_server/Dockerfile` from M1.

**Decision.**

- Kept: image `USER 10001`, `read_only: true` with a `tmpfs` at `/tmp`, `no-new-privileges`,
  `cap_drop: [ALL]`, `mem_limit: 1g`, `cpus: 1.0`, `pids_limit: 256`, network `back` only, which is
  `internal: true`, and no host port.
- Added `user: "10001"` in the compose service, so the sandbox holds even if a later image forgets
  its `USER` line. The group is left to the image (the secrets files are mode 0444).
- `tests/test_sandbox_config.py` checks the compose file and Dockerfile statically in `make check`.
  `tests/compose/sandbox.sh` checks from inside the running container: uid not 0, no DNS for an
  internet name, no outbound connection, writes to `/app`, `/` and `/etc` fail, `NoNewPrivs: 1`, no
  effective capabilities, and the memory, CPU and read-only settings Docker reports.

**Not run here.** The script starts `mcp-bank` (`make bank-up`), which builds the shared
`teller-mcp-bank` image; the parallel build leaves that to the orchestrator (as decision 168 did
for `direct_call.sh`).
