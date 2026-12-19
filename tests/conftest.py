"""Guards for every test (M0 review I10). Tests under tests/ never call a paid API.

- .env is masked in the dev service (docker-compose.yml), so nothing can load the real key.
- After imports (libraries such as tau2 and deepeval call load_dotenv on import), provider keys
  are removed from the environment.
- socket.connect is refused for anything but loopback, Unix sockets and addresses on the compose
  networks this container is attached to (the services a recorded eval may need). Anything reached
  through the default route, the internet, is refused.
"""

from __future__ import annotations

import ipaddress
import os
import socket
from collections.abc import Iterator
from pathlib import Path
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
LOCAL_ROUTES = Path("/proc/net/route")


def _strip_keys() -> None:
    for k in PROVIDER_KEYS:
        os.environ.pop(k, None)


def _compose_subnets() -> list[ipaddress.IPv4Network]:
    """The subnets this container is directly attached to: its compose networks. Resolving each
    service name instead costs seconds per name when the stack is down."""
    nets: list[ipaddress.IPv4Network] = []
    try:
        rows = LOCAL_ROUTES.read_text().splitlines()[1:]
    except OSError:
        return nets
    for row in rows:
        f = row.split()
        if len(f) < 8 or f[1] == "00000000":  # skip the default route: that is the internet
            continue
        dest = ipaddress.IPv4Address(bytes.fromhex(f[1])[::-1])
        mask = ipaddress.IPv4Address(bytes.fromhex(f[7])[::-1])
        nets.append(ipaddress.IPv4Network(f"{dest}/{mask}", strict=False))
    return nets


_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex
_subnets: list[ipaddress.IPv4Network] = []


def _allowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip.is_loopback or (ip.version == 4 and any(ip in n for n in _subnets))


def _check(sock: socket.socket, address: Any) -> None:
    if sock.family not in (socket.AF_INET, socket.AF_INET6):
        return
    host = str(address[0])
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:  # a name: allowed when every address it resolves to is allowed
        try:
            addrs = {str(i[4][0]) for i in socket.getaddrinfo(host, None)}
        except OSError:
            addrs = set()
        if addrs and all(_allowed_ip(ipaddress.ip_address(a.split("%")[0])) for a in addrs):
            return
        raise OSError(f"connection to {host} blocked by tests/conftest.py") from None
    if _allowed_ip(ip):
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
    # Tests of the bank server and hosts search with BM25 unless they choose otherwise, so no test
    # loads the 1 GB embedding model by accident (decision 141). Tests of the dense retrievers
    # build them explicitly.
    os.environ.setdefault("TELLER_RETRIEVER", "bm25")
    _subnets.extend(_compose_subnets())
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]


@pytest.fixture(autouse=True)
def _no_provider_keys() -> Iterator[None]:
    """Runs after every import a test module made, before each test."""
    _strip_keys()
    yield
