"""`search_policy` as both hosts answer it (contracts sections 5 and 9).

The bank server serves it over MCP; from M4 the benchmark host answers it itself, with the same
function, so both hosts return the same results. The answer keeps the shape it had before M4: a
JSON list of `{id, title, score, content}`, best first, score rounded to 4 places, the whole
document as content (decision 142). A query that matches nothing returns `[]`.

`KB_SEARCH` names the pre-M4 behaviour in the benchmark host: hand the search to the benchmark's
own `KB_search` tool. Recordings made before M4 carry it in their profile (`bm25 (KB_search)`), so
they still replay.
"""

from __future__ import annotations

from typing import Any

KB_SEARCH = "kb_search"
_PROFILE_NAMES = {"bm25 (KB_search)": KB_SEARCH, "KB_search": KB_SEARCH, KB_SEARCH: KB_SEARCH}


def retriever_from_profile(value: str | None) -> str:
    """A run or recording profile's retriever: one of the four names, or `kb_search`."""
    v = (value or "").strip()
    return _PROFILE_NAMES.get(v, v)


def search_policy(query: str, k: int, retriever: str, settings: Any = None) -> list[dict[str, Any]]:
    """`settings` gives the model mode and endpoint for the model-backed retrievers (default: the
    process's Settings)."""
    from teller.knowledge.corpus import all_documents
    from teller.knowledge.retrievers import get_retriever

    hits = get_retriever(retriever, settings).search(query, k)  # type: ignore[arg-type]
    content = {d.id: d.content for d in all_documents()}
    return [
        {"id": h.doc_id, "title": h.title, "score": round(h.score, 4), "content": content[h.doc_id]}
        for h in hits
    ]


def search_errors() -> tuple[type[Exception], ...]:
    """What a model-backed search raises when it can't answer: hosts turn these into a structured
    tool error instead of an answer from another retriever."""
    from teller.knowledge.embeddings import EmbeddingsUnavailable
    from teller.knowledge.ingest import IndexMissing
    from teller.knowledge.rerank import RerankFailed
    from teller.llm import ModelUnavailable

    return (EmbeddingsUnavailable, IndexMissing, RerankFailed, ModelUnavailable)
