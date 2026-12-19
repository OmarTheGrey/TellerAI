"""Signed gate tokens (contracts section 6; HANDOFF "Least privilege").

A token is an HMAC over the inner tool, a hash of its arguments, the customer, the world and an
expiry `tool_runtime.gate_token_ttl_s` (60 s) ahead. The core mints one only after the gate allowed
a call; the bank server refuses a call whose token is missing, expired, or made for another tool,
other arguments, another customer or another world. So a direct call to the bank server fails, even
from inside the network.

This module is the call-shaped face of `teller.gate.token`, which the bank server and the hosts
already use; both produce and accept the same tokens. The key is `gate_hmac_key` in the secrets
volume (TELLER_GATE_KEY_FILE), generated on first start, unless a key is passed.
"""

from __future__ import annotations

import os
from pathlib import Path

from teller.core.types import ToolCall
from teller.gate.token import TOKEN_TTL_S, sign_token, verify_token

KEY_FILE_VAR = "TELLER_GATE_KEY_FILE"
DEFAULT_KEY_FILE = "/run/teller-secrets/gate_hmac_key"


class TokenError(PermissionError):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def load_key(path: str | None = None) -> bytes:
    p = Path(path or os.environ.get(KEY_FILE_VAR, DEFAULT_KEY_FILE))
    return p.read_text(encoding="utf-8").strip().encode("utf-8")


def sign(
    call: ToolCall,
    customer_id: str,
    world_id: str,
    now: float,
    *,
    key: bytes | None = None,
    ttl_s: int = TOKEN_TTL_S,
) -> str:
    return sign_token(key or load_key(), call.tool, call.args, customer_id, world_id, now, ttl_s)


def verify(
    token: str | None,
    call: ToolCall,
    customer_id: str,
    world_id: str,
    now: float,
    *,
    key: bytes | None = None,
) -> None:
    """Returns when the token allows exactly this call; raises TokenError(reason) otherwise."""
    why = verify_token(
        key or load_key(), token, call.tool, call.args, world_id, now, customer_id=customer_id
    )
    if why is not None:
        raise TokenError(why)
