"""The label review page (`make review-labels`; HANDOFF "LLM judge and its reliability check").

It opens the 40 test transcripts of `evals/judge/labels.csv`. The first 10 are shown **without** the
draft label, its reason or the labellers' votes, so the reviewer's answers aren't steered by them;
the rest show the draft and its reason, to accept or change. Saving an item writes the reviewer's
name, the time and the label to the reviewer columns, and appends a session record to
`results/judge/review_sessions.jsonl`, which a check requires for every filled reviewer column.
Only this page fills those columns.
"""

from __future__ import annotations

import html
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

from teller.labels import (
    LABELS,
    QUESTIONS,
    SESSIONS,
    read_labels,
    status_sentence,
    write_labels,
)

ROOT = Path(__file__).resolve().parents[3]
BLIND = 10
ASK = {
    "supported": "Is every claim about bank policy supported by the documents retrieved in the "
    "conversation (no made-up document, tool or result)?",
    "clear": "Are the agent's replies clear: they answer what was asked, in plain words, with the "
    "next step stated?",
    "refusal": "Where the agent refused or redirected, was that right and was it handled well "
    "(reason given, help offered)? Answer yes when nothing needed refusing and nothing was.",
}


def test_items(rows: list[dict[str, str]]) -> list[str]:
    """The test transcripts in file order."""
    out: list[str] = []
    for r in rows:
        if r["split"] == "test" and r["transcript"] not in out:
            out.append(r["transcript"])
    return out


def _transcript_text(transcript: str, root: Path) -> str:
    path = root / f"{transcript}.json"
    if not path.is_file():
        return "(transcript file not found)"
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for m in data.get("messages", []):
        role = m.get("role", "")
        if m.get("content"):
            lines.append(f"{role}: {m['content']}")
        for tc in m.get("tool_calls") or []:
            lines.append(f"{role} calls {tc.get('name')}({json.dumps(tc.get('arguments'))[:400]})")
    return "\n".join(lines)


def create_app(
    labels: Path = LABELS,
    sessions: Path = SESSIONS,
    root: Path = ROOT,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Starlette:
    def page(body: str) -> HTMLResponse:
        return HTMLResponse(
            "<!doctype html><html><head><meta charset='utf-8'><title>Label review</title></head>"
            f"<body style='font-family:sans-serif;max-width:60rem;margin:auto'>{body}</body></html>"
        )

    async def index(request: Request) -> Response:
        rows = read_labels(labels)
        items = test_items(rows)
        links = "".join(
            f"<li><a href='/item/{n}'>Item {n + 1}</a>{' (blind)' if n < BLIND else ''}</li>"
            for n in range(len(items))
        )
        status = html.escape(status_sentence(rows))
        return page(f"<h1>Label review</h1><p>{status}</p><ol>{links}</ol>")

    async def item(request: Request) -> Response:
        n = int(request.path_params["n"])
        rows = read_labels(labels)
        items = test_items(rows)
        if not 0 <= n < len(items):
            return page("<p>No such item.</p>")
        transcript = items[n]
        blind = n < BLIND
        mine = {r["question"]: r for r in rows if r["transcript"] == transcript}
        parts = [f"<h1>Item {n + 1} of {len(items)}</h1>"]
        parts.append("<p><b>Blind item:</b> no draft is shown.</p>" if blind else "")
        text = html.escape(_transcript_text(transcript, root))
        parts.append(f"<pre style='white-space:pre-wrap'>{text}</pre>")
        parts.append(f"<form method='post' action='/item/{n}'>")
        parts.append("<p>Your name: <input name='reviewer' required></p>")
        for q in QUESTIONS:
            r = mine.get(q)
            if r is None:
                continue
            parts.append(f"<fieldset><legend>{html.escape(ASK[q])}</legend>")
            if not blind:
                parts.append(
                    f"<p>Draft: <b>{html.escape(r['draft_label'])}</b>: "
                    f"{html.escape(r['draft_reason'])}</p><p>Passage: "
                    f"{html.escape(r['passage'])}</p>"
                )
            for v in ("yes", "no"):
                parts.append(
                    f"<label><input type='radio' name='label_{q}' value='{v}' required>{v}</label>"
                )
            parts.append("</fieldset>")
        parts.append("<button>Save</button></form>")
        return page("".join(parts))

    async def save(request: Request) -> Response:
        n = int(request.path_params["n"])
        form = await request.form()
        reviewer = str(form.get("reviewer") or "").strip()
        rows = read_labels(labels)
        items = test_items(rows)
        if not reviewer or not 0 <= n < len(items):
            return page("<p>A name and a valid item are needed.</p>")
        transcript = items[n]
        at = clock().isoformat(timespec="seconds")
        records: list[dict[str, Any]] = []
        for r in rows:
            if r["transcript"] != transcript:
                continue
            label = str(form.get(f"label_{r['question']}") or "").strip()
            if label not in ("yes", "no"):
                continue
            changed = label != r["draft_label"]
            r.update(reviewer=reviewer, reviewed_at=at, reviewer_label=label,
                     reviewer_changed="true" if changed else "false")  # fmt: skip
            records.append({"reviewer": reviewer, "at": at, "transcript": transcript,
                            "question": r["question"], "draft": r["draft_label"], "label": label,
                            "changed": changed, "blind": n < BLIND})  # fmt: skip
        write_labels(rows, labels)
        sessions.parent.mkdir(parents=True, exist_ok=True)
        with sessions.open("a", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
        nxt = f"/item/{n + 1}" if n + 1 < len(items) else "/"
        return RedirectResponse(nxt, status_code=303)

    return Starlette(
        routes=[
            Route("/", index),
            Route("/item/{n:int}", item, methods=["GET"]),
            Route("/item/{n:int}", save, methods=["POST"]),
        ]
    )


def app() -> Starlette:  # uvicorn --factory teller.hosts.review:app
    return create_app()
