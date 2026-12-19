from typing import Any

import pytest

from teller.recorded.keys import request_key


def scripted_request(i: int, *, seed: int) -> dict[str, Any]:
    """A request built from a seed and an index only: no clock, no random IDs."""
    return {
        "model": "openrouter/test/model",
        "messages": [
            {"role": "system", "content": f"session-{seed}"},
            {"role": "user", "content": f"turn {i} of session {seed}"},
        ],
        "temperature": 0,
        "seed": seed,
    }


def test_key_ignores_field_order() -> None:
    a = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "temperature": 0}
    b = {"temperature": 0, "messages": [{"content": "hi", "role": "user"}], "model": "m"}
    assert request_key(a) == request_key(b)


def test_key_changes_with_content_and_ignores_unknown_fields() -> None:
    base = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    assert request_key(base) != request_key(
        {**base, "messages": [{"role": "user", "content": "hi!"}]}
    )
    assert request_key(base) == request_key({**base, "user": "abc", "stream": False})


def test_same_requests_twice_give_same_keys() -> None:
    reqs = [scripted_request(i, seed=42) for i in range(3)]
    assert [request_key(r) for r in reqs] == [
        request_key(scripted_request(i, seed=42)) for i in range(3)
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("stop", ["\n"]),
        ("max_completion_tokens", 50),
        ("parallel_tool_calls", False),
        ("reasoning_effort", "low"),
        ("n", 2),
        ("presence_penalty", 0.5),
        ("frequency_penalty", 0.5),
        ("logit_bias", {"1": -100}),
        ("reasoning", {"max_tokens": 1024}),
    ],
)
def test_options_that_change_the_reply_change_the_key(field: str, value: object) -> None:
    base = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    assert request_key(base) != request_key({**base, field: value}), field


def test_max_tokens_is_not_part_of_the_key() -> None:
    """Decision 199: the agent's replies have no fixed cap, so max_tokens (set by the spend clamp
    alone) doesn't pick a recorded reply."""
    base = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}
    assert request_key(base) == request_key({**base, "max_tokens": 4096})
