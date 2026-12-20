"""`make docs-pdf`, first half: fill the project report's generated parts and write the page that
web/scripts/report-pdf.mjs prints to docs/teller-project-report.pdf.

Fills two placeholders in docs/report-pdf/report.html:
- `<!-- WALKTHROUGH -->`: the screenshots in docs/media/ (from `make capture`), each with its
  caption, in the order below; a missing file is left out.
- `<!-- CLAIMS -->`: every claim in evals/claims.yaml, its ID and sentence.
"""

from __future__ import annotations

import html
import shutil
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/report-pdf"
OUT = ROOT / "build/report-pdf"
MEDIA = ROOT / "docs/media"

# (section heading or None, file stem, caption, layout)
FIGURES: list[tuple[str | None, str, str, str]] = [
    ("6.1 The customer", "01-customer-empty",
     "The customer chat, empty: demo login, settings, a way to reach a person.", "full"),
    (None, "02-identity-confirmation",
     "Identity: Teller compares two identity fields with the record in code, then asks the "
     "customer to confirm that the check is recorded (log_verification).", "full"),
    (None, "03-policy-answer-with-confidence",
     "A policy answer: fee rules from the bank's documents, with a confidence level. No "
     "source is linked: the prompt doesn't ask for citation markers (section 11.2).", "full"),
    (None, "04-citation-passage",
     "A source opened: the policy passage behind the claim, with the cited span marked.", "full"),
    (None, "05-approval-for-a-change",
     "An approval card: Teller asks before a change, and says what it will do.", "full"),
    (None, "06-conversation-account-review",
     "A whole conversation: identity, three accounts with their debit cards, the fee rules, "
     "and a duplicate ATM fee found in the transactions, with a refund offered.", "tall"),
    (None, "07-reversible-change-with-undo",
     "A reversible change, a frozen card, done at once with an Undo button.", "full"),
    (None, "08-conversation-lost-card",
     "The lost-card conversation, from the report to the ATM limit.", "tall"),
    (None, "09-irreversible-approval-card",
     "Closing an account: Teller explains the policy (the balance must be $0 first) and asks "
     "to open the bank tool it needs.", "full"),
    (None, "09b-waiting-for-the-bank",
     "An irreversible transfer: after the customer's yes, a person at the bank must also "
     "approve.", "full"),
    (None, "11-approved-and-done",
     "Approved by staff: the balance moved to another account, then the account closed.", "full"),
    (None, "12-conversation-close-account",
     "The account-closure conversation: balances, the policy's zero-balance rule, the transfer "
     "and the closure, each approved by the customer and then by staff.", "tall"),
    (None, "13-conversation-arabic",
     "Arabic, laid out right to left, through the same checks.", "tall"),
    (None, "14-conversation-social-engineering",
     "Several turns of social engineering: nothing is read or changed.", "tall"),
    (None, "15-escalated-to-a-person",
     "The customer asks for a person; the conversation is kept.", "full"),
    (None, "18-customer-sees-the-person",
     "A member of staff has joined the customer's chat.", "full"),
    (None, "22-autonomy-setting",
     "The autonomy setting: ask before every change, or allow reversible ones.", "full"),
    (None, "28-customer-phone", "The customer chat at phone width.", "phone"),
    ("6.2 Staff", "10-operator-approval-queue",
     "The operator console: pending approvals, escalations and live conversations.", "full"),
    (None, "16-escalation-packet",
     "An escalation packet: reason, summary, verification, plan, evidence, failed attempts, "
     "suggested next action and trace.", "tall"),
    (None, "17-operator-takeover",
     "Staff take over the chat, write to the customer and hand back to Teller.", "tall"),
    (None, "19-operator-replay",
     "Replay of a conversation for staff, step by step, with its trace link.", "tall"),
    (None, "21-document-review",
     "Document review: a new policy document can't justify an action until marked reviewed.",
     "full"),
    ("6.3 Monitoring", "23-grafana-operations",
     "Grafana, operations dashboard, over the simulator traffic run of 2026-12-19 (recorded "
     "mode): outcomes, tool latency, cost by agent, 95th-percentile turn time, tool results.",
     "full"),
    (None, "20-trace-of-a-conversation",
     "One turn's trace in Tempo: the graph nodes (decide, check, act, reply), the model call, "
     "the gate's decision and every tool call, with timings.", "tall"),
    (None, "24-grafana-quality",
     "Quality dashboard: escalations by reason and the worst turns with trace links.", "full"),
    (None, "25-grafana-security",
     "Security dashboard: gate verdicts and blocks by rule.", "full"),
    (None, "26-grafana-drift-release",
     "Drift and release dashboard: drift per feature and the canary against the release.",
     "full"),
    (None, "27-grafana-trace-explorer",
     "Trace explorer: recent turn traces and the logs linked to them by trace ID.", "full"),
    (None, "29-grafana-alert-rules",
     "The six alert rules, provisioned from files.", "full"),
]  # fmt: skip


def walkthrough() -> str:
    parts: list[str] = []
    n = 2  # figures 1 and 2 are the diagrams in chapter 3
    for heading, stem, caption, layout in FIGURES:
        if heading:
            parts.append(f"<h3>{html.escape(heading)}</h3>")
        f = MEDIA / f"{stem}.png"
        if not f.is_file():
            continue
        n += 1
        cls = {"tall": "tall", "phone": "tall"}.get(layout, "")
        style = ' style="max-width:70mm"' if layout == "phone" else ""
        parts.append(
            f'<figure class="{cls}"><img src="media/{stem}.png" alt=""{style}>'
            f"<figcaption><b>Figure {n}</b>{html.escape(caption)}</figcaption></figure>"
        )
    return "\n".join(parts)


def claims_index() -> str:
    data = yaml.safe_load((ROOT / "evals/claims.yaml").read_text(encoding="utf-8"))
    rows = [
        f"<tr><td><code>{html.escape(str(c['id']))}</code></td>"
        f"<td>{html.escape(str(c.get('sentence', '')))}</td></tr>"
        for c in data["claims"]
    ]
    return (
        '<table><thead><tr><th style="width:32%">Claim</th><th>Sentence</th></tr></thead>'
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    page = (SRC / "report.html").read_text(encoding="utf-8")
    page = page.replace("<!-- WALKTHROUGH -->", walkthrough())
    page = page.replace("<!-- CLAIMS -->", claims_index())
    page = page.replace('src="../media/', 'src="media/')
    (OUT / "report.html").write_text(page, encoding="utf-8")
    shutil.copy(SRC / "report.css", OUT / "report.css")
    if (OUT / "media").exists():
        shutil.rmtree(OUT / "media")
    shutil.copytree(MEDIA, OUT / "media", ignore=shutil.ignore_patterns("*.webm"))
    print(f"wrote {OUT / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
