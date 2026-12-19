# Usability: simulated walkthroughs

This page describes how the web app's usability was checked. The checks are **simulated
walkthroughs**: persona agents use the real interface, each one playing a customer. No real person
has used the app for this report, and no satisfaction score is reported, because a simulated
person's satisfaction measures nothing.

## Method

**Personas.** Six personas, defined in `evals/personas/biographies.yaml`:
- a first-time user
- a hurried user
- a non-native English speaker
- an Arabic speaker
- a distrustful user
- a screen-reader user

Each persona has a short biography and a seeded demo identity from the benchmark's bank.

**Tasks.** Each persona tries the four tasks in `evals/personas/tasks.yaml`:
- resolve a fee
- change the autonomy setting
- handle a tool failure (a fault is set on the bank server before the session; the persona isn't
  told)
- reach a person

**Fresh context.** Each session is a new persona agent. It gets only its brief: the biography, the
identity and one goal (`make personas ROUND=...` writes the briefs). It knows nothing about how the
app was built.

**The real interface.** Personas use the app only through `make browse`: open a page, read it as an
accessibility tree, click a named control, type into a named field, wait. The browser keeps one
session per persona, so each persona keeps its place between commands. The screen-reader persona
works from the accessibility tree alone, as its biography says.

**What is recorded.** Each session file in `results/personas/<round>/` records:
- whether the persona finished
- how many steps it took
- its wrong turns
- where it got stuck
- the full command transcript, with personal data redacted

`make personas-collect` builds each file from the browser's own log and the persona's notes.

**Findings.** `make personas-findings` groups the problems personas reported by category and by
the control or message involved. Groups are ranked by how many sessions hit them, then by the worst
severity. The result is in `results/personas/findings.json`.

**Fixes.** The top three groups are fixed, one commit each. The affected tasks are then run again
by fresh personas in round 2. Each fix lists its commit and its before and after session files.

**Accessibility scan.** `make a11y` runs axe on every page: the customer chat (empty, after a reply,
with an approval card, with the settings open), the operator console and the review page. Any
serious or critical issue fails the scan. Results are in `results/a11y/`.

## Results

Not run yet in this build. Both rounds of persona sessions, the fixes and the accessibility scan
need the composed stack and paid persona runs. This section is filled from `results/personas/` and
`results/a11y/` when they exist. Every figure here will come from those files.

## Real people

Real-person sessions: none. If real people try the app, their sessions go in
`results/usability/real/` and are reported here separately from the simulated walkthroughs.

## Limits

- Persona agents are language models told to act like a person. They read every word they are
  shown and never tire, so they likely find fewer problems than people would with long or confusing
  text.
- A persona notices only what the accessibility tree and page text show. Visual problems such as
  contrast, layout and overlap are left to the automated scan.
- The tool-failure task uses one injected fault on one bank tool. Other failures are covered by
  the browser tests in `web/e2e/failures.spec.ts`.
