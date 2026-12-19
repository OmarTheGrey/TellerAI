# 111: Acceptance repair, M1 hidden tool count

**Check:** `build/accept/M1.sh`, `tools_probe`, "catalogue covers the 14 visible and 45 hidden agent tools".

**What it tested.** That the tool catalogue lists exactly 45 hidden agent tools (`if len(hidden) != 45`).

**Why that is wrong.** The count came from `spec/01-contracts.md` section 1, which counted the placeholder tool twice. The installed benchmark (tau2-bench d92229001) declares 44 discoverable agent tools: 31 write, 10 read, 3 generic, and the placeholder `example_agent_tool_0000` is one of the 31 writes. Decision 103 records this, and `tests/test_contracts.py::test_hidden_tools` pins it. The check contradicts the installed code, so it can't pass honestly (runbook section 6, step 1). `build/BLOCKED.md` has the details.

**Corrected test.** The catalogue's hidden agent tools must be exactly the installed benchmark's discoverable tools, compared by name, and there must be 44 of them. This checks the same requirement, that the catalogue covers every hidden tool, and is stricter than the old check, which compared only a count. The label changes from "45 hidden" to "all 44 hidden". Nothing else in the check changes.

**Patch:** `build/repairs/M1-hidden-count.patch`. It goes through `make repair-review`, then `make repair-accept`.
