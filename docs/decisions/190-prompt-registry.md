# 190: The prompt registry, and how versions released before it are pinned

**Context.** Plan 09 task 4 fixes `teller.improve.registry.release(version, parent, reason,
analysis)` and `verify_released()`, and contracts section 15 says CI fails when a released folder no
longer matches its hash. v003 has a manifest (M5). v000, v001 and v002 were released before any
manifest existed, and released folders never change, so none of them can be given one.

**Options.** Check only folders that have a manifest (an edit to v001 would then pass, and so would
deleting v003's manifest before editing it); or keep one ledger of every released version and its
hash outside the version folders (chosen).

**Decision.**
- `prompts/RELEASED.json` lists every released version with the hash of its folder
  (`teller.prompts.folder_hash`: every file but the manifest, names and bytes, line endings
  normalized) and whether it has a manifest. The four entries were taken from the folders as
  committed; git shows no change to v001 or v002 since they were added, and v000's last change
  was in M1 before v001 existed. v003's entry is the hash in its manifest after the integration
  branch (68d54e4) folded M4's rerank prompt into it; from this ledger on, any further change to
  v003 fails `make check`.
- `release()` refuses a bad name, a version already in the ledger or already holding a manifest, a
  parent that isn't released, an empty reason, a folder without `single.md`, and a folder with some
  but not all four multi-agent prompts. It writes the manifest (version, parent, reason, analysis,
  model IDs, lesson snapshot with its path and SHA-256, scores before and after, content hash) and
  adds the version to the ledger.
- `verify_released()` reports a version whose folder is gone, whose hash changed (an edited, added
  or removed file), whose manifest is gone or disagrees with the ledger, and any folder holding a
  manifest that the ledger doesn't list. `tests/improve/test_registry.py::
  test_no_released_version_changed` runs it on the real folder in `make check`, so CI fails on a
  changed release. `make prompts-verify` runs it alone.
- Model IDs come from the settings; a role with no model set is recorded by the name of the
  variable that would hold it, as v003's manifest did.

**New version number.** M8's own release is `prompts/v004/`: v003's agent prompts with one planner
line on how to use lessons, a `memory` block of notices, the reflexion prompt and the GEPA
reflection template. M7 is built in parallel and may also add a version; if both use v004 the
later merge renames its folder (a draft has no hash yet, so renaming before release is free).

**Evidence.** `tests/improve/test_registry.py` (10 tests).

**What would change it.** A signed ledger, if someone able to edit the folder and the ledger
together had to be caught too; the same limit the audit log's head has (decision 166).
