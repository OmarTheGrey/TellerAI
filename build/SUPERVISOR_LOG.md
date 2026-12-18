# Teller build log

Kept by the session that builds Teller (`SPEC.md` A21). Every checkpoint, pick, repair and outward-facing action is recorded here with its time and reason, so a later session can resume.

## 2026-12-18: Kickoff started

- Omar approved the spec and plans, then asked for one session with no build script (A21). The spec, runbook and plans were updated before this entry.
- Machine findings (`SPEC.md` section 7): Claude Code 2.1.329; GitHub CLI logged in with `repo` and `workflow` scopes; Docker 29.2.1 installed, daemon not running; bash, make 4.4.1, jq, sha256sum and git on the host; no model API keys; the GitHub repo is public and empty; `~/.teller` doesn't exist yet.
- `git config core.autocrlf false` set. `HANDOFF.md`, `SPEC.md`, `spec/` and `plans/` converted to LF line endings (`HANDOFF.md` had CRLF on all 1,210 lines); no other change.
- 18:54: Started Docker Desktop (authorized, SPEC section 5); daemon up after about 20 s; `hello-world` ran.
- 18:54: Set GitHub repo OmarTheGrey/TellerAI to private (A18, authorized in SPEC section 5). Nothing has been pushed.
- 18:56: Wrote `build/bootstrap.sh`; extracted the eleven milestone prompts, four session prompts, `repair-review.md`, the reviewer agent and `.gitattributes` word for word (K4a diffs clean).
