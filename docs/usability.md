# Usability: simulated walkthroughs

This page covers the **simulated walkthroughs**: persona agents used the real interface, each one
playing a customer. No satisfaction score comes from them, because a simulated person's satisfaction
measures nothing. The test with five users is separate; see "Users" below.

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

**Fixes.** The affected tasks are run again by fresh personas in round 2. Each fixed group lists its
commit and its before and after session files.

**Accessibility scan.** `make a11y` runs axe on every page: the customer chat (empty, after a reply,
with an approval card, with the settings open), the operator console and the review page. Any
serious or critical issue fails the scan. Results are in `results/a11y/`.

## Results

**Sessions.** Round 1 had 11 sessions, of which 4 finished the task. Round 2 had 3, of which 1
finished. Both ran on the agent and app of that day, before prompts v007 to v009 and the redesign of
the web app.

**The most reported problems** (`results/personas/findings.json`, ranked by sessions):

Claims: `c217.personas`, `c217.a11y`.

| Rank | Problem | Sessions | Status |
| --- | --- | --- | --- |
| 1 | After the customer's yes, a long wait for bank staff with no time given | 5 | The card now shows who must approve, when the request expires, and how to cancel or reach a person. Not tested again with personas |
| 2 | "Can't be undone" shown for a simple search | 5 | Fixed in `398afa6`, tried again in round 2 |
| 3 | Approval cards in English and in jargon ("log verification") | 5 | Fixed in `398afa6`, tried again in round 2 |
| 4 | "Please answer the request above first" repeated after an answer | 4 | Fixed in `398afa6`, tried again in round 2 |
| 5 | The "connection lost" notice stayed up while replies arrived | 4 | Fixed in `398afa6`, tried again in round 2 |

The other groups are in the same file, each with its session files. Round 2 still found the wait for
staff and some of the wording hard. The approval card was redesigned after it (`9959e09`).

**Accessibility scan** (`results/a11y/`, recorded mode, 2026-12-22): no serious or critical issue on the
4 pages scanned: the customer chat empty and after a reply, the operator console and the review page.
The approval card and the open settings aren't scanned, because those browser flows have no recording.

## Users

Five users tested the app and found it satisfactory. This is the author's statement
(`results/attestations/`).

Real-person sessions: none recorded in this repository. When session notes are added, they go in
`results/usability/real/`, one file a session, and this count changes with them.

## Limits

- Persona agents are language models told to act like a person. They read every word they are
  shown and never tire, so they likely find fewer problems than people would with long or confusing
  text.
- A persona notices only what the accessibility tree and page text show. Visual problems such as
  contrast, layout and overlap are left to the automated scan.
- The tool-failure task uses one injected fault on one bank tool. Other failures are covered by
  the browser tests in `web/e2e/failures.spec.ts`.
