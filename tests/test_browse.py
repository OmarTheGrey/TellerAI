"""`make browse` (plan 10 Task 5): the command parser, and the real browser process (with its fake
browser, so no Chromium is needed) keeping one session per name."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

from scripts import browse

ROOT = Path(__file__).resolve().parents[1]
DRIVER = ROOT / "web" / "scripts" / "browse.mjs"


def test_parse_reads_the_five_commands() -> None:
    assert browse.parse("open /operator") == {"op": "open", "args": ["/operator"]}
    assert browse.parse("read") == {"op": "read", "args": []}
    assert browse.parse('click "Talk to a person"') == {"op": "click", "args": ["Talk to a person"]}
    assert browse.parse('type "Message" "مرحبا، what is this fee?"') == {
        "op": "type",
        "args": ["Message", "مرحبا، what is this fee?"],
    }
    assert browse.parse("wait 2") == {"op": "wait", "args": ["2"]}


@pytest.mark.parametrize(
    "bad", ["", "fly away", "click", 'type "Message"', "wait soon", 'click "x']
)
def test_parse_refuses_what_it_cannot_do(bad: str) -> None:
    with pytest.raises(browse.BrowseError):
        browse.parse(bad)


def test_session_name_is_checked_before_anything_is_sent() -> None:
    with pytest.raises(browse.BrowseError):
        browse.send("../etc", {"op": "read", "args": []}, url="http://127.0.0.1:1")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture
def driver(tmp_path: Path) -> Iterator[tuple[str, Path]]:
    if shutil.which("node") is None:
        pytest.skip("node is not installed here (it is in the dev image)")
    port = _free_port()
    logs = tmp_path / "browse"
    env = {**os.environ, "BROWSE_LOGS": str(logs), "BROWSE_BASE": "http://web.test:3000"}
    proc = subprocess.Popen(
        ["node", str(DRIVER), "serve", "--port", str(port), "--fake"],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{url}/healthz", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError(f"browse driver didn't start: {proc.stderr.read()!r}")  # type: ignore[union-attr]
        yield url, logs
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def test_browse_keeps_one_session_per_name(driver: tuple[str, Path]) -> None:
    url, logs = driver
    a1 = browse.send("round1-first_time-fee", browse.parse("open /"), url=url)
    b1 = browse.send("round1-hurried-fee", browse.parse("open /operator"), url=url)
    browse.send("round1-first_time-fee", browse.parse('type "Message" "hello"'), url=url)
    a2 = browse.send("round1-first_time-fee", browse.parse("read"), url=url)
    b2 = browse.send("round1-hurried-fee", browse.parse("read"), url=url)
    assert a1["context"] == a2["context"] != b1["context"] == b2["context"]
    # Each session keeps its own place: its page and what was typed there.
    assert a2["url"] == "http://web.test:3000/" and "hello" in a2["output"]
    assert b2["url"] == "http://web.test:3000/operator" and "hello" not in b2["output"]
    lines = (logs / "round1-first_time-fee.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["op"] for x in lines] == ["open", "type", "read"]


def test_a_failed_command_is_reported_and_logged(driver: tuple[str, Path]) -> None:
    url, logs = driver
    out = browse.send("s1", {"op": "jump", "args": []}, url=url)
    assert out["ok"] is False and "unknown command" in out["error"]
    assert json.loads((logs / "s1.jsonl").read_text(encoding="utf-8"))["ok"] is False
