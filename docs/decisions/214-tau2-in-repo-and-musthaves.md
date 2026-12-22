# 214: τ²-bench's data in the repo, and the four must-haves checked again

**Date:** 2026-12-22. **Asked by the owner:** state in the report that the four must-haves are met,
and put τ²-bench in the repo, since it is a main eval set.

## τ²-bench in the repo

**Before.** The images fetched τ²-bench at commit `d92229001ad574251e4696545abcae1e74c3edaf` with a
sparse checkout (decision 102). The data the runs read lived only inside the images, so a reader of
the repo could not see the benchmark's tasks.

**Now.** `evals/tau2-bench/` holds the same `data/tau2/` folders the images keep
(`domains/banking_knowledge`, `domains/mock`, `benchmarks`, `judge_catalog`, `task_subsets`,
`multilingual/en`), unchanged, with the MIT licence and a README that gives the source. That is 847
files and about 9 MB. `make tau2-vendor` copies them from the image's pinned checkout.
`.gitattributes` marks them `-text`, so git keeps their bytes as they are.

**What proves it.** `tests/evals/test_tau2_vendored.py` (in `make check`) compares every file with the
pinned checkout the runs read through `TAU2_DATA_DIR`, byte for byte, and fails on any missing,
extra or changed file. It also checks that every task named in `evals/splits/tau_*.txt` is in the
copy, and that no code under `src/` reads the copy.

**What did not change.** The runtime still reads `TAU2_DATA_DIR` in the images, so no recording,
result or claim changes. Copying the data didn't require opening any held-out file.

**The safer choice, and its cost.** τ²-bench ships all its banking tasks in one `tasks.json`, so the 65
tasks of the τ-bench held-out split (decision 107) are now in the repo as well. They were already in
every image, so nothing became readable that wasn't before. The README says not to read or tune on
them. A counts-only comparison, the method the acceptance checks use, found no line of the 36
held-out cases in `evals/tau2-bench/`.

## The four must-haves, checked again

These checks ran on commit `c20ab15` with no key and no paid call. `make musthaves` repeats all of
them and writes `results/musthaves/`. The claim is `c214.musthaves`.

| Must-have | Check | Result |
| --- | --- | --- |
| One-command `docker compose up` | `tests/compose/up.sh`: a clean copy, no `.env`, `docker compose up --wait` | every service healthy |
| Eval set in the repo | `make validate`; `evals/tau2-bench/` | 24 dev and 36 held-out cases, 0 problems; 97 τ²-bench tasks |
| Traffic simulator, 300+ sessions with faults, live monitoring | `tests/compose/sessions300.sh`: one `docker compose up` on a clean copy, then Prometheus through Grafana; `make traffic N=20` | 320 conversations counted (80 sessions carry one of 8 faults); 20-session replay with 0 misses |
| No secrets in git | `make secrets-history` (gitleaks over every commit) | 236 commits, no leaks; `.env` never committed |

`evals/musthaves.py` reads the logs into `summary.json`. A must-have counts as met only when its log
shows that it passed; a missing line counts as a failure.

`tests/compose/sessions300.sh` is new. It does what M3's acceptance check "300+ sessions are visible
in Prometheus" does, but on today's commit: the last time that check ran was at M3, on 2026-12-19.

The τ²-bench count in the summary comes from the copy this decision adds. The other three
must-haves ran on `c20ab15`, before that copy existed. The copy doesn't change the stack, because
the runtime doesn't read it.
