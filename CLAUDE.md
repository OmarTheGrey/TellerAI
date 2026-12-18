# Teller
Bank support agent graded on 13 criteria. Spec: HANDOFF.md. Read the section a task touches before coding.

# Commands
- Install: make setup
- Fast checks (lint, types, unit, contract, gate, recorded evals): make check
- One test file: make test T=tests/path/test_x.py
- Whole stack, no API key needed: docker compose up
- One case, 5 runs (costs money): make case FILE=path.yaml
- Recompute a reported number: make reproduce CLAIM=id

# Design rules
- src/teller/core never executes a tool and never imports tau2, mcp or fastapi. Hosts do.
- One interrupt() per LangGraph node. Model calls get their own node, because nodes re-run on resume.
- Every tool call goes through gate/. No model output can skip it or change rules.yaml.
- A tool is irreversible, and needs approval, unless rules.yaml names its undo action.
- Judge the tool inside call_discoverable_agent_tool, not the wrapper.
- Raw documents and free-text fields go to the reader only.
- Only documents on the reviewed list can justify a write or a tool unlock.
- Writes carry idempotency keys. Never retry a write without one.
- Prompts live in prompts/vNNN. Never inline a prompt or edit a released version.
- Redact personal data before spans, logs or files are written.
- Model names, limits and thresholds come from config.

# Evaluation rules
- Held-out cases are off limits: don't open them, tune on them, or quote them.
- Never change a grader, split or expected call to raise a score. Report the failure.
- Every number in docs/ comes from results/ and has an entry in evals/claims.yaml.
- Don't tag files or screens as AI-made. Describe the process once, in the report's Methods section.
- Never credit work to a person who didn't do it, and never describe recorded runs as live. A label has a reviewer only after make review-labels.

# Gotchas
- The bank's clock is fixed in 2025. Use get_current_time.
- A needless write or log_verification fails a case.
- Use deepeval.red_team, not deepteam. Use mcp.server.MCPServer, not the old FastMCP import.
- MCP calls have no default time limit. Always set one.
- Tests under tests/ never call a paid API.

# Working style
- Write the failing test first. Record design changes in docs/decisions/.
- If the spec and the installed code disagree, trust the code and record it in docs/decisions/.
- Nobody is available to answer questions. Choose the safer option, log it in docs/decisions/, and go on.
- If a check can't pass honestly, leave it failing and explain why in build/BLOCKED.md.

# Execution spec
- One session builds every milestone (SPEC.md A21). To resume: bash scripts/milestone.sh next, then read build/SUPERVISOR_LOG.md, build/PROGRESS.md and spec/04-runbook.md section 7.
- SPEC.md and spec/ settle what HANDOFF.md leaves open. Before coding, read your milestone in spec/02-milestones.md and the sections of spec/01-contracts.md it names.
- Your milestone's plan is in plans/ (plans/README.md lists them). If its tasks aren't yet broken into steps, expand them in that file first (failing test, run, implement, run, commit), commit the plan, then execute it. Names in its Interfaces blocks are fixed.
- Writing acceptance checks? You have no milestone. Read spec/03-traceability.md and spec/01-contracts.md sections 10, 18 and 20 first, and check result files by the shapes given there.
- Order of authority: installed code, then HANDOFF.md as amended by SPEC.md section 6, then the spec.
- The host is Windows with Git Bash. Use the Bash tool, never PowerShell. Python, Node and Playwright exist only inside the dev image.
- Run every operation through a make target. If the target is missing, add it first. Other shell commands may be refused.
- Commit after each work package passes make check, and tick it in build/PROGRESS.md. A resumed session starts from that file.
- If your milestone changed what the agent sends to a model, re-record the ci12 and e2e sets as your last work package.
- Decision records 001 to 010 are reserved for the table in HANDOFF.md. Number build notes and deviations from 101.
- No person will review labels or test the app. Never write that one did.
