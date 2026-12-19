"""The OpenAI-compatible replay endpoint: chat completions and (from M4) embeddings, served from
recording sets by request key. A miss is an error, never a live call."""

from __future__ import annotations

import json
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet


def create_app(sets: list[RecordingSet]) -> Starlette:
    """Serve POST /v1/chat/completions and /v1/embeddings from the given sets, in order."""

    async def chat_completions(request: Request) -> JSONResponse:
        try:
            body: Any = await request.json()
        except json.JSONDecodeError:
            body = None
        if not isinstance(body, dict):
            return JSONResponse(
                {"error": {"type": "bad_request", "message": "body must be a JSON object"}},
                status_code=400,
            )
        key = request_key(body)
        for s in sets:
            reply = s.get(key) or s.get_seedless(body)
            if reply is not None:
                return JSONResponse(reply)
        closest_key, diff, set_name = "", "", ",".join(s.name for s in sets)
        for s in sets:
            k, d = s.closest(body)
            if k:
                closest_key, diff, set_name = k, d, s.name
                break
        error = {
            "type": "recording_miss",
            "set": set_name,
            "key": key,
            "session": request.headers.get("x-teller-session", ""),
            "role": request.headers.get("x-teller-role", ""),
            "closest_key": closest_key,
            "diff": diff,
        }
        return JSONResponse({"error": error}, status_code=404)

    async def healthz(request: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "sets": [s.name for s in sets]})

    return Starlette(
        routes=[
            Route("/v1/chat/completions", chat_completions, methods=["POST"]),
            Route("/v1/embeddings", chat_completions, methods=["POST"]),
            Route("/healthz", healthz, methods=["GET"]),
        ]
    )
