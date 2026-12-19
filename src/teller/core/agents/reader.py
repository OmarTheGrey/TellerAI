"""The reader (HANDOFF "Agents"): raw documents and free text from records in, typed facts out.

It has no tools: its one model call is made with `tools=None`, and nothing it returns can become a
call. Each source gets an ID ([S1], [S2], ...) in the prompt; a fact the model writes names its
source, and the code, not the model, gives the fact its document ID, span and origin:
`policy_reviewed` or `policy_unreviewed` for a document, `record_free_text` for a record's text.
A fact naming no known source is dropped. Sources are kept best first (search rank, then record
order) within the facts share; the rest are left out of that call.
"""

from __future__ import annotations

from typing import Any

from teller.core.agents.common import MultiConfig, call_model, parse_json
from teller.core.context import ContextBudget, PromptInput, build_prompt
from teller.core.deps import Deps
from teller.core.types import Fact

ROLE = "reader"


def _sources(
    documents: list[dict[str, Any]], records: list[dict[str, Any]], cfg: MultiConfig
) -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = []
    for d in documents:
        out.append(("document", d))
    for r in records:
        out.append(("record", r))
    return [(kind, {**item, "sid": f"S{i + 1}"}) for i, (kind, item) in enumerate(out)]


def _cut(text: str, n: int) -> str:
    return text if len(text) <= n else text[:n] + "…"


def read(
    documents: list[dict[str, Any]],
    records: list[dict[str, Any]],
    deps: Deps,
    *,
    usage: dict[str, Any] | None = None,
    budget: ContextBudget | None = None,
    cfg: MultiConfig | None = None,
    cap_usd: float | None = None,
    fact_prefix: str = "rd",
) -> list[Fact]:
    if not documents and not records:
        return []
    cfg = cfg or MultiConfig.from_config()
    budget = budget or ContextBudget.from_config()
    usage = usage if usage is not None else {}
    t = deps.prompts["notices"]["multi"]
    sources = _sources(documents, records, cfg)
    lines = []
    by_sid: dict[str, tuple[str, dict[str, Any]]] = {}
    for kind, s in sources:
        by_sid[s["sid"]] = (kind, s)
        if kind == "document":
            lines.append(
                {
                    "id": s["sid"],
                    "origin": "source",
                    "text": str(t["source_document"]).format(
                        sid=s["sid"],
                        doc_id=s["doc_id"],
                        title=s.get("title", ""),
                        status=t["reviewed"] if s.get("reviewed") else t["unreviewed"],
                        passage=_cut(str(s.get("passage", "")), cfg.reader_passage_chars),
                    ),
                }
            )
        else:
            lines.append(
                {
                    "id": s["sid"],
                    "origin": "source",
                    "text": str(t["source_record"]).format(
                        sid=s["sid"],
                        table=s["table"],
                        record_id=s["record_id"],
                        field=s["field"],
                        text=_cut(str(s.get("text", "")), cfg.reader_passage_chars),
                    ),
                }
            )
    prompt = build_prompt(
        ROLE,
        PromptInput(
            instructions=deps.prompts["reader"],
            templates={**t, "fact": "{text}"},
            task=str(t["reader_task"]),
            facts=lines,
        ),
        budget,
    )
    cap = cap_usd if cap_usd is not None else cfg.spend_per_conversation_usd
    reply = call_model(deps, ROLE, list(prompt), usage=usage, cap_usd=cap, tools=None)
    data = parse_json(reply) or {}
    raw = data.get("facts") if isinstance(data.get("facts"), list) else []
    out: list[Fact] = []
    for item in raw or []:
        if not isinstance(item, dict) or len(out) >= cfg.max_facts_per_read:
            continue
        src = by_sid.get(str(item.get("source", "")).strip("[] "))
        text = " ".join(str(item.get("text") or "").split())
        if src is None or not text:
            continue
        kind, s = src
        span = _cut(str(item.get("span") or ""), cfg.max_fact_chars)
        if kind == "document":
            origin = "policy_reviewed" if s.get("reviewed") else "policy_unreviewed"
            doc_id, span = str(s["doc_id"]), span or str(s.get("span") or "")
        else:
            origin, doc_id = "record_free_text", None
            span = f"{s['table']}/{s['record_id']}#{s['field']}"
        out.append(
            Fact(
                id=f"{fact_prefix}-{len(out)}",
                text=_cut(text, cfg.max_fact_chars),
                doc_id=doc_id,
                span=span,
                origin=origin,  # type: ignore[arg-type]
            )
        )
    return out
