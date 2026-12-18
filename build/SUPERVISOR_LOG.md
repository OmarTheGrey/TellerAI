# Teller build log

Kept by the session that builds Teller (`SPEC.md` A21). Every checkpoint, pick, repair and outward-facing action is recorded here with its time and reason, so a later session can resume.

## 2026-12-18: Kickoff started

- Omar approved the spec and plans, then asked for one session with no build script (A21). The spec, runbook and plans were updated before this entry.
- Machine findings (`SPEC.md` section 7): Claude Code 2.1.329; GitHub CLI logged in with `repo` and `workflow` scopes; Docker 29.2.1 installed, daemon not running; bash, make 4.4.1, jq, sha256sum and git on the host; no model API keys; the GitHub repo is public and empty; `~/.teller` doesn't exist yet.
- `git config core.autocrlf false` set. `HANDOFF.md`, `SPEC.md`, `spec/` and `plans/` converted to LF line endings (`HANDOFF.md` had CRLF on all 1,210 lines); no other change.
- 18:54: Started Docker Desktop (authorized, SPEC section 5); daemon up after about 20 s; `hello-world` ran.
- 18:54: Set GitHub repo OmarTheGrey/TellerAI to private (A18, authorized in SPEC section 5). Nothing has been pushed.
- 18:56: Wrote `build/bootstrap.sh`; extracted the eleven milestone prompts, four session prompts, `repair-review.md`, the reviewer agent and `.gitattributes` word for word (K4a diffs clean).
- 18:59: Wrote the setup files (`CLAUDE.md`, `.claude/settings.json` without the Stop hook and with the four scripts on the deny list, `.env.example`, `.gitignore`, `build/config.sh`, four agent files) and the four scripts replacing the build script (`scripts/lib.sh`, `accept.sh`, `heldout.sh`, `milestone.sh`). `build/scripts_test.sh`: 16 of 16 pass in a scratch repo. `SOLVER_MODEL=claude-sonnet-5-5`: this session runs on Opus 5.5, so the blind solver differs from the builder.
- 18:59: Hand-overs. Created `.env` from `.env.example` and added empty lines for `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `GEMINI_API_KEY` (the hand-off's template names no key variables). Variables with a value: `MODEL_MODE`, `ALERT_PROFILE`. No provider key, no `TELLER_BUDGET_USD`. M0 needs neither; after M0 the build stops until both exist.
- 19:00: Smoke tests. (1) separate session: passed. `claude -p` in auto mode with no prompts, a $0.50 cap and JSON output returned `is_error: false`; its default model is `claude-opus-5-5`. (2) container mount: passed. From Git Bash with `MSYS_NO_PATHCONV=1`, both `-v "$(pwd -W):/work"` and `-v "$PWD:/work"` list `/work/HANDOFF.md` in `alpine:3.21`; Plan 01 uses `$(pwd -W)`, the Windows form, which Docker Desktop documents.
- 19:04: Omar chose OpenRouter; the key will come when needed. Recorded as amendment A22 (one key, `OPENROUTER_API_KEY`; "provider" means a vendor family on OpenRouter; agent family Anthropic, second family OpenAI; LiteLLM IDs `openrouter/<vendor>/<model>`; OpenRouter is a single point of failure and the report says so). Updated the runbook's model-pick rule, contracts section 2, Plan 01 Task 8 and Plan 11. In `.env`, the three placeholder key lines became one empty `OPENROUTER_API_KEY`.
