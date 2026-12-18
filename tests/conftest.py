"""Guards for every test (M0 review I10). Tests under tests/ never call a paid API.

- .env is masked in the dev service (docker-compose.yml), so nothing can load the real key.
- After imports (libraries such as tau2 and deepeval call load_dotenv on import), provider keys
  are removed from the environment.
- socket.connect is refused for anything but loopback, Unix sockets and the compose services a
  recorded eval may need. A test that needs another address is wrong by construction.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections.abc import Iterator
from typing import Any

import pytest

PROVIDER_KEYS = (
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GEMINI_API_KEY",
    "MISTRAL_API_KEY",
    "OPENROUTER_API_KEY",
    "GROQ_API_KEY",
    "XAI_API_KEY",
)
COMPOSE_SERVICES = ("api", "simulator", "postgres", "lgtm", "mcp-bank", "web", "worker")


def _strip_keys() -> None:
    for k in PROVIDER_KEYS:
        os.environ.pop(k, None)


def _service_addresses() -> set[str]:
    found: set[str] = set()
    for name in COMPOSE_SERVICES:
        try:
            for info in socket.getaddrinfo(name, None):
                found.add(str(info[4][0]))
        except OSError:
            continue  # not on the compose network (e.g. the stack isn't up)
    return found


_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_allowed: set[str] = set()


def _check(sock: socket.socket, address: Any) -> None:
    if sock.family not in (socket.AF_INET, socket.AF_INET6):
        return
    host = str(address[0])
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        if host == "localhost":
            return
        raise OSError(f"connection to {host} blocked by tests/conftest.py") from None
    if ip.is_loopback or host in _allowed:
        return
    raise OSError(f"connection to {host} blocked by tests/conftest.py")


def _guarded_connect(self: socket.socket, address: Any) -> None:
    _check(self, address)
    _real_connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: Any) -> int:
    _check(self, address)
    return _real_connect_ex(self, address)


def pytest_configure(config: pytest.Config) -> None:
    _strip_keys()
    _allowed.update(_service_addresses())
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def _no_provider_keys() -> Iterator[None]:
    """Runs after every import a test module made, before each test."""
    _strip_keys()
    yield
