import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

from teller.recorded.app import create_app
from teller.recorded.keys import request_key
from teller.recorded.store import RecordingSet

R: dict[str, Any] = {
    "model": "m",
    "messages": [{"role": "user", "content": "what is my balance?"}],
    "temperature": 0,
}
P: dict[str, Any] = {
    "id": "chatcmpl-1",
    "object": "chat.completion",
    "choices": [
        {
            "index": 0,
            "message": {"role": "assistant", "content": "recorded"},
            "finish_reason": "stop",
        }
    ],
}
OTHER: dict[str, Any] = {
    "model": "m",
    "messages": [{"role": "user", "content": "close my account"}],
}


@pytest.fixture
def client_with_one_recording(tmp_path: Path) -> Iterator[TestClient]:
    """A replay endpoint whose only recording is R -> P."""
    path = tmp_path / "ci12.jsonl.gz"
    s = RecordingSet(path)
    s.put(request_key(R), P, prompt_version="v001", tools_hash="h", profile={"pattern": "single"})
    s.save()
    with TestClient(create_app([RecordingSet(path)])) as client:
        yield client


def test_hit_returns_recorded_reply(client_with_one_recording: TestClient) -> None:
    client = client_with_one_recording
    assert client.post("/v1/chat/completions", json=R).json() == P


def test_miss_is_404_and_says_where(client_with_one_recording: TestClient) -> None:
    client = client_with_one_recording
    r = client.post(
        "/v1/chat/completions",
        json=OTHER,
        headers={"x-teller-session": "s7", "x-teller-role": "planner"},
    )
    err = r.json()["error"]
    assert r.status_code == 404 and err["type"] == "recording_miss"
    assert err["session"] == "s7" and err["role"] == "planner"
    assert err["key"] == request_key(OTHER) and err["closest_key"]
    assert err["set"] == "ci12"


def test_miss_makes_no_outbound_call(
    client_with_one_recording: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = client_with_one_recording

    def no_network(*a: object, **k: object) -> None:
        pytest.fail("network used")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    r = client.post("/v1/chat/completions", json=OTHER)
    assert r.status_code == 404
