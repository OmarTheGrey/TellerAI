"""Embeddings through OpenRouter (contracts section 9 as amended by the owner's decision; decision
141). Like every model call: live calls go to OpenRouter with the key, recorded runs send the same
request to the recorded-reply endpoint's `/v1/embeddings`, where a miss is an error, never a live
call. With neither a key nor recorded mode, the dense retrievers refuse with `EmbeddingsUnavailable`
instead of answering differently.

`OpenRouterEmbedder.documents(texts)` and `.query(text)` return float32 vectors; every call adds its
tokens and cost (OpenRouter's billed `usage.cost`, else tokens at the `pricing.yaml` price) to
`spent`, which the index build records on its budget row and the experiment reports per query.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

# (url, headers, body, timeout_s) -> the response's JSON. Tests pass a scripted fake.
Post = Callable[[str, dict[str, str], dict[str, Any], float], dict[str, Any]]


class EmbeddingsUnavailable(RuntimeError):
    """No way to embed a query: no key and not in recorded mode, or the endpoint refused."""


def _urllib_post(url: str, headers: dict[str, str], body: dict[str, Any], timeout: float) -> Any:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - fixed https URL
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:300]
        raise EmbeddingsUnavailable(f"{url} answered {e.code}: {detail}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise EmbeddingsUnavailable(f"{url} is unreachable ({type(e).__name__}: {e})") from e


@dataclass
class Spend:
    calls: int = 0
    tokens: int = 0
    cost_usd: float = 0.0
    log: list[dict[str, Any]] = field(default_factory=list)


class OpenRouterEmbedder:
    def __init__(self, settings: Any, post: Post | None = None) -> None:
        cfg = dict(settings.retrieval or {})
        self.settings = settings
        self.name = str(settings.embedding_model or cfg.get("embedding_model") or "")
        if not self.name:
            raise EmbeddingsUnavailable("no embedding model configured (limits.yaml retrieval)")
        self.batch = int(cfg.get("embedding_batch", 64))
        self.timeout = float(cfg.get("embedding_timeout_s", 30))
        self.mode = str(settings.model_mode)
        if self.mode == "recorded":
            self.url = str(settings.recorded_url).rstrip("/") + "/v1/embeddings"
            self.headers = {"Content-Type": "application/json"}
        else:
            key = settings.openrouter_api_key
            if key is None or not key.get_secret_value():
                raise EmbeddingsUnavailable(
                    "the dense, hybrid and hybrid_rerank retrievers embed the query through "
                    "OpenRouter: set OPENROUTER_API_KEY, use MODEL_MODE=recorded with a recording "
                    "that holds the query, or choose TELLER_RETRIEVER=bm25"
                )
            self.url = str(cfg.get("embedding_url") or "https://openrouter.ai/api/v1/embeddings")
            self.headers = {"Content-Type": "application/json",
                            "Authorization": f"Bearer {key.get_secret_value()}"}  # fmt: skip
        self.post: Post = post or _urllib_post
        self.spent = Spend()

    def request_body(self, texts: Sequence[str]) -> dict[str, Any]:
        """Exactly what is sent, live or recorded, so a recording's key matches a replay's."""
        return {"model": self.name, "input": list(texts), "encoding_format": "float"}

    def _cost(self, usage: dict[str, Any]) -> float:
        reported = usage.get("cost")
        if isinstance(reported, (int, float)) and reported >= 0:
            return float(reported)
        price = self.settings.price("openrouter/" + self.name)
        return float(usage.get("prompt_tokens", 0) or 0) * (price.input if price else 0.0)

    def _embed(self, texts: Sequence[str]) -> np.ndarray:
        body = self.request_body(texts)
        data = self.post(self.url, self.headers, body, self.timeout)
        if not isinstance(data, dict) or "data" not in data:
            err = data.get("error") if isinstance(data, dict) else data
            raise EmbeddingsUnavailable(f"{self.url}: no embeddings in the reply ({err})")
        rows = sorted(data["data"], key=lambda d: int(d.get("index", 0)))
        if len(rows) != len(texts):
            raise EmbeddingsUnavailable(f"{self.url}: {len(rows)} vectors for {len(texts)} texts")
        usage = dict(data.get("usage") or {})
        cost = self._cost(usage)
        self.spent.calls += 1
        self.spent.tokens += int(usage.get("prompt_tokens", 0) or 0)
        self.spent.cost_usd += cost
        self.spent.log.append({"texts": len(texts), "tokens": usage.get("prompt_tokens"),
                               "cost_usd": cost})  # fmt: skip
        return np.asarray([r["embedding"] for r in rows], dtype=np.float32)

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        parts = [self._embed(texts[i : i + self.batch]) for i in range(0, len(texts), self.batch)]
        return np.concatenate(parts)

    def query(self, text: str) -> np.ndarray:
        vec: np.ndarray = self._embed([text])[0]
        return vec
