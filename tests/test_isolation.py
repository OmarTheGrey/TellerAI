"""Tests can't see the real key or reach the internet (M0 review I10): make check and make test run
in the dev service, where .env is masked by an empty read-only file, and tests/conftest.py strips
provider keys after imports and blocks connections beyond loopback and the compose services."""

import os
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "XAI_API_KEY",
)


def test_env_file_is_masked() -> None:
    env = ROOT / ".env"
    assert not env.exists() or env.read_bytes() == b"", ".env must be masked inside make check"


def test_no_provider_key_in_the_environment() -> None:
    assert not [k for k in KEYS if os.environ.get(k)]


def test_public_address_is_blocked() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(OSError, match="blocked by tests/conftest.py"):
            s.connect(("1.1.1.1", 443))
    finally:
        s.close()


def test_loopback_is_allowed() -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        client.connect(server.getsockname())
    finally:
        client.close()
        server.close()


def test_compose_network_address_is_allowed() -> None:
    own = socket.gethostbyname(socket.gethostname())  # this container's address on its network
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("0.0.0.0", 0))
    server.listen(1)
    client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        client.connect((own, server.getsockname()[1]))
    finally:
        client.close()
        server.close()
