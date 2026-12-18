# 102: tau2-bench installed from a pinned sparse checkout, not a git URL

**Plan text (plans/01-m0-foundation.md, Task 2):** "the benchmark as a git dependency at `COMMIT`".

**What was done instead.** The `dev` image checks out `sierra-research/tau2-bench` at
`d92229001ad574251e4696545abcae1e74c3edaf` with a shallow (`--depth 1`), blobless, sparse fetch,
verifies `git rev-parse HEAD` equals that commit, and keeps it at
`/opt/tau2-bench/d92229001ad574251e4696545abcae1e74c3edaf`. `pyproject.toml` installs `tau2[knowledge]==2.0.0`
from that path through `[tool.uv.sources]`, and the image sets `TAU2_DATA_DIR` to its `data/` folder.

**Why.**

1. A git dependency makes uv fetch the whole repository: about 457 MB packed, 1 GB at this commit,
   mostly `data/tau2/results/final` (604 MB) and other domains. On this host's connection that is
   hours per cold build, and CI would pay it on every image build.
2. The installed `tau2` package does not contain its data. `tau2.utils.utils` reads `TAU2_DATA_DIR`,
   or falls back to a `data/` folder beside the source tree, which a wheel install doesn't have. The
   benchmark can't load `banking_knowledge` without a checkout of `data/` either way.

**What is kept.** The checkout holds `src/`, the root files (`pyproject.toml`, `README.md`,
`LICENSE`), and `data/tau2/` folders `domains/banking_knowledge`, `domains/mock`, `benchmarks`,
`judge_catalog`, `task_subsets` and `multilingual/en`.

**Pin strength.** The commit is a content hash; the build fails if the fetched HEAD differs. The
commit appears in `pyproject.toml`, `uv.lock` (the source path) and the installed package's
`direct_url.json`, which `tests/test_pins.py` checks.

**Cost if wrong.** A later milestone that needs another domain's data or another language pack adds
its folder to the sparse-checkout list in `docker/dev.Dockerfile`.

**Side effect on language packs.** `tau2.multilingual.runtime.list_languages()` discovers packs by
folder, so in this checkout it returns only `en`. The repository at the pinned commit ships packs
for `en`, `es`, `hi`, `ko`, `pt` and `zh` (section 1 is right about that); none for `ar`. The run
language stays English, so nothing in the build needs the other packs.
