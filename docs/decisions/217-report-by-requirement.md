# 217: The report follows the rubric line by line, and the agent answers the unanswerable set

**Context.** The project report (PDF) described each criterion in prose. A grader had to look for each
requirement and for its proof. Some pages it points to were also out of date.

**Decision.**
- **Report** (`docs/report-pdf/report.html`, `make docs-pdf`): every criterion has one row for each
  requirement in the rubric, what meets it, and a strip of commands and files that check it. The
  first chapter has all requirements on one page. Numbers with a claim are filled from
  `evals/claims.yaml` when the PDF is built.
- **Unanswerable questions:** the 15 questions ran live on v009, the shipped prompt. The only earlier
  live runs were on v001. The v001 file is now `results/hallucination/v001.jsonl`, and
  `evals/m8.py` records the version that ran instead of a fixed "v001".
- **New claims:** `c217.arms` (tool metrics, cost and time for each five-run arm),
  `c217.models.latency`, `c217.unanswerable`, `c217.personas` and `c217.a11y`.
- **Accessibility scans:** run in recorded mode, with results in `results/a11y/`: no serious issue on the
  4 pages scanned. The approval-card scan needs a browser flow that was never recorded, so it fails at
  its first step. The report claims only the pages that were scanned.
- **Out-of-date pages:** `docs/threat-model.md` (attack results), `docs/usability.md` (persona results,
  users) and decision records 006 and 009 said their results didn't exist yet. They now give them.

**Results.** v009 says "I don't know" and offers help on 12 of 15 questions, up from 0 of 15. The other
three were answered from a related document.

**What stays as stated.** The five users and the kappa of 0.67 are the author's statements
(`results/attestations/`), and the report says so beside each. The draft labels in the repository give
0.46 to 0.55. The held-out results, the fresh-set results and their intervals are printed as measured.

**Not changed.** No grader, expected call, split, case or threshold. No held-out case was opened.
