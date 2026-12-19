"""The replay key: a hash of everything in a request that can change the reply."""

from __future__ import annotations

import hashlib
import json
from typing import Any

KEY_FIELDS = (
    "model",
    "messages",
    "tools",
    "tool_choice",
    "response_format",
    "temperature",
    "top_p",
    # max_tokens is left out (decision 199): Teller's replies have no fixed cap, so it is only the
    # spend clamp's room and doesn't pick a reply. Old recordings are re-keyed on load.
    "seed",
    # Also change the reply (contracts section 3; M0 review M6, decision 110).
    "stop",
    "max_completion_tokens",
    "parallel_tool_calls",
    "reasoning_effort",
    "n",
    "presence_penalty",
    "frequency_penalty",
    "logit_bias",
    "reasoning",  # OpenRouter's reasoning limit (decision 112)
    # Embeddings requests (/v1/embeddings, M4): absent from chat requests, so their keys are as
    # before.
    "input",
    "encoding_format",
    "dimensions",
)


def canonical(request: dict[str, Any]) -> bytes:
    """Canonical JSON of the key fields present: sorted keys, no whitespace, UTF-8."""
    picked = {k: request[k] for k in KEY_FIELDS if k in request}
    return json.dumps(picked, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def request_key(request: dict[str, Any]) -> str:
    """SHA-256 hex of the canonical JSON of the request's key fields."""
    return hashlib.sha256(canonical(request)).hexdigest()
