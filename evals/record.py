"""Recording sets and their replay (contracts section 3; WP 2.14).

`make record SET=ci12` runs the 12 CI cases once, live, through a **recording proxy**: the agent's
model client and the simulated customer both run in recorded mode and send their requests to it;
the proxy forwards each request to OpenRouter (adding the key, the billed-cost flag and provider
routing), stores the reply under the request's replay key, and returns it. Because the requests are
the recorded-mode requests, replay sends exactly the same bytes.

`replay_cases()` serves a set from memory on a local port and runs the cases again; every request
must hit (a miss is counted and named, never sent live). `make check` runs it through
`tests/evals/test_ci12_replay.py`.
"""

from __future__ import annotations

import hashlib
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from teller.recorded.keys import KEY_FIELDS, request_key
from teller.recorded.store import RecordingSet

ROOT = Path(__file__).resolve().parents[1]
RECORDINGS = ROOT / "simulator" / "recordings"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
OPENROUTER_EMBEDDINGS = "https://openrouter.ai/api/v1/embeddings"

Forward = Callable[[dict[str, Any]], dict[str, Any]]


def tools_hash(body: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(body.get("tools") or [], sort_keys=True).encode("utf-8")
    ).hexdigest()[:16]


def make_app(
    rec: RecordingSet,
    *,
    forward: Forward | None = None,
    profile: dict[str, Any] | None = None,
    misses: list[dict[str, Any]] | None = None,
    forward_embeddings: Forward | None = None,
) -> Starlette:
    """Replay from `rec`; with `forward` (chat) and `forward_embeddings` (/v1/embeddings, M4),
    record what is missing instead of failing. Both paths share one key space and one set."""
    lock = threading.Lock()
    misses = misses if misses is not None else []

    async def chat(request: Request) -> JSONResponse:
        return await serve_one(request, forward)

    async def embeddings(request: Request) -> JSONResponse:
        return await serve_one(request, forward_embeddings)

    async def serve_one(request: Request, forward: Forward | None) -> JSONResponse:
        body: Any = await request.json()
        key = request_key(body)
        with lock:
            hit = rec.get(key)
            if hit is None and forward is None:
                hit = rec.get_seedless(body)
        if hit is not None:
            return JSONResponse(hit)
        if forward is None:
            closest, diff = rec.closest(body)
            miss = {"type": "recording_miss", "set": rec.name, "key": key,
                    "role": request.headers.get("x-teller-role", ""),
                    "session": request.headers.get("x-teller-session", ""),
                    "closest_key": closest, "diff": diff}  # fmt: skip
            with lock:
                misses.append(miss)
            return JSONResponse({"error": miss}, status_code=404)
        import anyio

        reply = await anyio.to_thread.run_sync(lambda: forward(body))
        with lock:
            # Another session may have sent this exact request meanwhile; the first reply is the
            # recorded one for both, or the other's later requests could never be replayed.
            earlier = rec.get(key)
            if earlier is not None:
                return JSONResponse(earlier)
            rec.put(key, reply, prompt_version=str((profile or {}).get("prompt_version", "")),
                    tools_hash=tools_hash(body), profile=profile or {}, request=body)  # fmt: skip
        return JSONResponse(reply)

    return Starlette(routes=[Route("/v1/chat/completions", chat, methods=["POST"]),
                             Route("/v1/embeddings", embeddings, methods=["POST"])])  # fmt: skip


def openrouter_forward(api_key: str, provider: dict[str, Any] | None) -> Forward:
    """Send a recorded-mode request to OpenRouter as a live call would go."""
    import httpx

    client = httpx.Client(timeout=60.0)

    def forward(body: dict[str, Any]) -> dict[str, Any]:
        live = {k: v for k, v in body.items() if k in KEY_FIELDS or k in ("stream",)}
        live["model"] = str(body["model"]).removeprefix("openrouter/")
        live["usage"] = {"include": True}
        if provider:
            live["provider"] = provider
        live.pop("stream", None)
        r = client.post(OPENROUTER, json=live, headers={"Authorization": f"Bearer {api_key}"})
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        return data

    return forward


def openrouter_embeddings_forward(api_key: str, url: str = OPENROUTER_EMBEDDINGS) -> Forward:
    """Send a recorded-mode embeddings request to OpenRouter unchanged; its reply carries usage."""
    import httpx

    client = httpx.Client(timeout=60.0)

    def forward(body: dict[str, Any]) -> dict[str, Any]:
        r = client.post(url, json=body, headers={"Authorization": f"Bearer {api_key}"})
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        return data

    return forward


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextmanager
def serve(app: Starlette) -> Iterator[str]:
    """Run the app on a local port in a thread; yields its base URL."""
    import uvicorn

    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def set_path(name: str) -> Path:
    return RECORDINGS / f"{name}.jsonl.gz"


def recorded_settings(url: str, profile: dict[str, Any]) -> Any:
    """Settings for replay: recorded mode at `url`, the models the set was recorded with."""
    from teller.config import Settings

    models = dict(profile["models"])
    return Settings(model_mode="recorded", recorded_url=url,
                    models={**Settings().models, **models},
                    fallback_model=str(profile.get("fallback_model", "")))  # fmt: skip


def replay_cases(name: str, cases: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Replay every case once from the set. Returns (conversations, misses)."""
    from evals.runner import ExperimentSpec, tau_converse
    from teller.knowledge.search import KB_SEARCH as KB

    rec = RecordingSet(set_path(name))
    misses: list[dict[str, Any]] = []
    with serve(make_app(rec, misses=misses)) as url:
        settings = recorded_settings(url, rec.profile)
        # A set recorded before M4 has no retriever in its profile, or "bm25 (KB_search)": its
        # searches went to the benchmark's KB_search, and so must the replay's.
        spec = ExperimentSpec(experiment="replay", arm=name, cases=cases, runs=1,
                              pattern=str(rec.profile.get("pattern", "single")),
                              model_mode="recorded", concurrency=len(cases),
                              retriever=str(rec.profile.get("retriever") or KB))  # fmt: skip
        converse = tau_converse(spec, settings)
        convs = converse(spec, [(c, 1) for c in cases])
    return convs, misses


def record_cases(name: str, cases: list[Any], row: str, profile: dict[str, Any]) -> Path:
    """Run the cases once, live, through the recording proxy, on a reserved row (paid)."""
    from evals.runner import ExperimentSpec, run_experiment, tau_converse
    from teller.config import Settings

    live = Settings(model_mode="live")
    if live.openrouter_api_key is None:
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    rec = RecordingSet(set_path(name))
    rec.entries.clear()
    from teller.knowledge.search import retriever_from_profile

    retriever = retriever_from_profile(str(profile.get("retriever") or live.retriever))
    profile = {**profile, "retriever": retriever,
               "models": {"single": live.model_for("single"),
                                     "user_sim": live.model_for("user_sim"),
                                     "reader": live.model_for("reader"),
                                     "cheap": live.model_for("cheap")},
               "fallback_model": live.fallback_model}  # fmt: skip
    forward = openrouter_forward(live.openrouter_api_key.get_secret_value(),
                                 live.openrouter.get("provider"))  # fmt: skip
    embed = openrouter_embeddings_forward(live.openrouter_api_key.get_secret_value())
    with serve(make_app(rec, forward=forward, profile=profile, forward_embeddings=embed)) as url:
        settings = recorded_settings(url, profile)
        spec = ExperimentSpec(experiment="record", arm=name, cases=cases, runs=1,
                              pattern=str(profile["pattern"]), prompt_version=str(
                                  profile["prompt_version"]), budget_row=row,
                              concurrency=4, model_mode="live", retriever=retriever)  # fmt: skip
        out = run_experiment(spec, converse=tau_converse(spec, settings))
    from evals.results import read_runs

    outcomes = {r["case_id"]: {"tau_reward": r["tau_reward"], "termination": r["termination"]}
                for r in read_runs(out / "runs.jsonl")}  # fmt: skip
    rec.profile = {**profile, "outcomes": outcomes}
    for e in rec.entries.values():
        e["profile"] = rec.profile
    rec.save()
    return set_path(name)
