"""The `hybrid_rerank` retriever's reranker: one cheap-role model call a query (decision 141).

The fused top candidates go to `Settings.model_for(role)` (`limits.yaml` `retrieval.rerank_role`,
the cheap role) through the shared model client, so live, recorded and fallback behaviour and
OpenRouter's billed cost are the client's. The instructions are `prompts/<version>/rerank.md`.
Candidates are labelled `c1`, `c2`, ... and the model answers `{"ranking": [...]}` with the labels
that help, best first; an empty ranking means nothing matched. A reply that isn't such a ranking
raises `RerankFailed` instead of falling back to another order.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from teller.prompts import load_prompts

_LABEL = re.compile(r"^c(\d+)$")


class RerankFailed(RuntimeError):
    pass


class RerankAnswer(BaseModel):
    ranking: list[str] = Field(default_factory=list)


class LLMReranker:
    def __init__(self, llm: Any, settings: Any) -> None:
        cfg = dict(settings.retrieval or {})
        self.llm = llm
        self.role = str(cfg.get("rerank_role") or "cheap")
        self.prompt = load_prompts(str(cfg.get("rerank_prompt_version") or "v003"))["rerank"]
        self.name = f"{self.role}:{settings.model_for(self.role)}"
        self.cost_usd = 0.0
        self.calls = 0

    def messages(self, query: str, candidates: Sequence[tuple[str, str]]) -> list[dict[str, Any]]:
        lines = [f"Question: {query}", "", "Candidates:"]
        for i, (title, text) in enumerate(candidates, start=1):
            lines += [f"c{i}. {title}", text.strip(), ""]
        return [{"role": "system", "content": self.prompt},
                {"role": "user", "content": "\n".join(lines).strip()}]  # fmt: skip

    def rank(self, query: str, candidates: Sequence[tuple[str, str]]) -> list[int]:
        """Indexes into `candidates` that help, best first. [] when none does."""
        if not candidates:
            return []
        reply = self.llm.complete(self.role, self.messages(query, candidates), schema=RerankAnswer)
        self.calls += 1
        self.cost_usd += float(reply.cost_usd)
        answer = reply.parsed
        if answer is None and reply.text:
            try:
                answer = RerankAnswer.model_validate(json.loads(reply.text))
            except (ValueError, TypeError):
                answer = None
        if not isinstance(answer, RerankAnswer):
            raise RerankFailed(f"the reranker's reply is not a ranking: {str(reply.text)[:200]!r}")
        out: list[int] = []
        for label in answer.ranking:
            m = _LABEL.match(str(label).strip())
            i = int(m.group(1)) - 1 if m else -1
            if not 0 <= i < len(candidates):
                raise RerankFailed(f"the reranker named {label!r}, which wasn't a candidate")
            if i not in out:
                out.append(i)
        return out
