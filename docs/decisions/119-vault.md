# 119: How the vault tooling seals, unseals and runs the held-out set

**Context.** Contracts section 10 ("The vault") and `scripts/heldout.sh` (locked) fix the targets and
how they are called: `make author-kit DIR=$VAULT/kit`, `make solver-kit FROM=$VAULT/kit
DIR=$VAULT/solve`, `make seal DIR=$VAULT`, later `make unseal DIR=$VAULT` and
`TELLER_ALLOW_HELDOUT=1 make heldout`. Several behaviours were left open.

**Options and decision.**

| Question | Decision |
| --- | --- |
| How a host folder reaches the container | The compose service `vault` mounts only the parent of `DIR` (and of `FROM`) at `/vault` (`/from`), with `.env` masked and no network. Windows paths go through `cygpath -m`; the container paths live in the compose file |
| What the kits hold | Author: `CASE_RULES.md`, `QUOTAS.md` (the category table and at least 4 per scenario, A13), `FORMAT.md`, `TEMPLATE.yaml`, the author prompt, the tool catalogue, `POLICY.md`, the 698 documents, and a `Makefile` whose `validate` runs the `teller-kit` image with no network. Solver: each case reduced to `id`, `language`, `state`, `conversation`, `customer_tools`, the solver prompt, `SOLUTIONS.md`, catalogue, policy, documents |
| The kit image | `docker/kit.Dockerfile`, built by `make kit-image` from a context holding only `pyproject.toml`, `uv.lock`, the validator modules and the catalogue; the benchmark is installed at the versions `uv.lock` pins. No `src/`, no prompts |
| Which 36 | Agreed cases only (rules 0 to 5 with the blind solve); earlier survivors first, then by ID; fill 12/6/5/5/4/4, then swap within a category until each scenario has at least 4. If that is impossible, nothing is sealed, `rounds/round-N.json` records the survivors and what is missing, and the next `make author-kit` appends a round note to the author prompt (keeping `cases/`) |
| What reaches the repo | `index.csv` rows with ID, category, scenario, hash and split only, and `cases/heldout/<id>.yaml` hashes in `SPLITS.sha256`. Sealed files get `verified: true` before hashing |
| Output | Counts and rule numbers only; not even case IDs are printed (`test_no_case_text_in_output`) |
| Unseal twice | Copies only files that aren't in place; a file whose hash matches is left alone; one that differs is never overwritten and the target fails |
| `make heldout` | Refuses without the flag, with the log present, with any arm not built yet (until M5 the multi-agent arms), or with unsealed files that don't match their frozen hashes. Appends a start line to `results/final/sessions.jsonl`, reserves each row once (an open reservation from an interrupted run is kept), runs each arm through the resumable runner, and writes `evals/HELDOUT_LOG.md` only when every arm has 36 × 5 runs, with the number of interruptions |

**Evidence.** `tests/evals/test_vault.py` (twelve tests in a scratch vault, with an injected
validator); a dry run of `make author-kit`, the kit's `make validate`, `make solver-kit` and
`make seal` against a scratch folder (never `~/.teller`) on 2026-12-19.

**What would change it.** M5 adding the multi-agent patterns (the held-out arms then become
available); M8 defining "multi plus learning" and the fifth arm.
