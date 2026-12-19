# 175: make browse keeps sessions in one browser service; personas write notes, not session files

**Date:** 2026-12-19. Plan 10, Task 5.

**make browse:**
- Every `make` call starts a fresh dev container. A browser started inside one would die with it,
  and the persona would lose its place. So the browser runs in its own long-lived service,
  `browse`:
  - It uses the dev image, the tools profile and the front network.
  - It runs `node web/scripts/browse.mjs serve`.
  - It keeps one Playwright context and page per session name.
- `make browse S=... DO=...` starts that service if it is down. It then sends one command through
  `scripts/browse.py`.
- `S` and `DO` reach the container through environment variables, so quotes in a command survive
  make and the shell.
- Commands:
  - `open <url>`
  - `read`: the page as Playwright's ARIA snapshot, an accessibility tree
  - `click "<name>"`: by accessible name, over the clickable roles, then by text
  - `type "<name>" "<text>"`: by label, textbox name or placeholder
  - `wait <seconds>`: at most 30 seconds
- Every command and its result is logged to `build/logs/browse/<session>.jsonl`, which git
  ignores.
- The driver has a fake browser (`--fake`). The Python test runs the real driver with it, so the
  session-per-name behaviour is tested without Chromium.

**Persona sessions:**
- The persona agent writes its own account (completed, wrong turns, where it got stuck, problems)
  to `results/personas/<round>/notes/<persona>-<task>.json`.
- `make personas-collect` joins that account with the browser's log into the contracted session
  file `results/personas/<round>/<persona>-<task>.json`, with personal data redacted. So the
  transcript and step count come from the browser, not from what the agent says it did.
- The notes sit in a subfolder so they never count as session files.

**Grouping:** a persona reports each problem as a category from a fixed list in `tasks.yaml`, plus
the control or message it happened at, by its visible name. Groups are keyed by the category and
the place, with the place normalized. They are ranked by the number of sessions, then by the worst
severity. Agents writing free-form keys would rarely agree, and a fixed list makes groups across
independent personas line up.

**Briefs** say nothing about how the app is built, and nothing about the fault set for the
tool-failure task. A test checks both.

**Left for the orchestrator:**
- Chromium in the dev image
- the stack in replay or live mode
- the paid persona rounds (row `personas`, reserved before dispatch)
- the three fixes and round 2
