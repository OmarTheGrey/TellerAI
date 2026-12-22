"""Record and replay through the real benchmark loop with a fake upstream (no network, no key):
what is recorded through the proxy replays byte for byte, and a miss is counted, never sent on."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from evals.record import make_app, recorded_settings, serve
from evals.runner import ExperimentSpec, tau_converse
from evals.schema import load_case
from teller.recorded.store import RecordingSet

os.environ.pop("OPENAI_API_KEY", None)
ROOT = Path(__file__).resolve().parents[2]
CASE = load_case(ROOT / "evals/cases/dev/dev_question_paper_statement.yaml")
PROFILE = {"pattern": "single", "prompt_version": "v001",
           "models": {"single": "openrouter/fake/agent", "user_sim": "openrouter/fake/user"},
           "fallback_model": ""}  # fmt: skip


def fake_upstream(calls: list[str]) -> Any:
    def forward(body: dict[str, Any]) -> dict[str, Any]:
        who = "user" if body["model"].endswith("fake/user") else "agent"
        calls.append(who)
        text = (
            "###STOP###"
            if who == "user" and len(calls) > 3
            else ("What is the paper statement fee?" if who == "user" else "It is $2.50 a month.")
        )
        return {
            "id": "x",
            "object": "chat.completion",
            "model": body["model"],
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": text},
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "cost": 0.0001},
        }

    return forward


def run(rec: RecordingSet, **kw: Any) -> list[dict[str, Any]]:
    with serve(make_app(rec, profile=PROFILE, **kw)) as url:
        spec = ExperimentSpec(experiment="t", arm="t", cases=[CASE], runs=1, pattern="single",
                              model_mode="recorded", max_steps=12)  # fmt: skip
        converse = tau_converse(spec, recorded_settings(url, PROFILE))
        return converse(spec, [(CASE, 1)])


def test_recorded_conversation_replays_without_a_miss(tmp_path: Path) -> None:
    rec = RecordingSet(tmp_path / "t.jsonl.gz")
    calls: list[str] = []
    first = run(rec, forward=fake_upstream(calls))
    assert calls and "agent" in calls and "user" in calls
    rec.save()
    again = RecordingSet(tmp_path / "t.jsonl.gz")
    misses: list[dict[str, Any]] = []
    second = run(again, misses=misses)
    assert misses == []
    strip = [(m.get("role"), m.get("content")) for m in first[0]["messages"]]
    assert [(m.get("role"), m.get("content")) for m in second[0]["messages"]] == strip


def test_a_miss_is_counted_not_forwarded(tmp_path: Path) -> None:
    misses: list[dict[str, Any]] = []
    run(RecordingSet(tmp_path / "empty.jsonl.gz"), misses=misses)
    assert misses and misses[0]["type"] == "recording_miss"


def test_two_sessions_sending_the_same_request_at_once_share_the_first_reply(
    tmp_path: Path,
) -> None:
    """Decision 216: sessions of one case start alike. When both went live, the second reply took
    the place of the first, whose session could then not be replayed."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    both = threading.Barrier(2, timeout=10)
    n = iter(range(2))

    def forward(body: dict[str, Any]) -> dict[str, Any]:
        both.wait()  # both requests are upstream before either is answered
        return {"id": f"reply-{next(n)}", "choices": []}

    rec = RecordingSet(tmp_path / "t.jsonl.gz")
    body = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    with serve(make_app(rec, forward=forward, profile=PROFILE)) as url:
        with ThreadPoolExecutor(2) as pool:
            post = lambda _: httpx.post(f"{url}/v1/chat/completions", json=body).json()  # noqa: E731
            got = [r["id"] for r in pool.map(post, range(2))]
    assert len(set(got)) == 1
    assert [e["reply"]["id"] for e in rec.entries.values()] == got[:1]
