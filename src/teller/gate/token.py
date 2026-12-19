"""Gate tokens and host signatures (contracts section 6, "Least privilege").

A gate token is an HMAC over the inner tool, a hash of its arguments, the customer ID, the world and
an expiry 60 seconds ahead. The host signs one for each allowed call; the bank server refuses a call
whose token is missing, expired or made for a different call. Host-only operations are signed the
same way over the request. The key is `gate_hmac_key` from the secrets volume, generated on first
start. The signer takes the time as an argument; the gate's own checks never read a clock.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

import yaml

from teller.tools.schemas import inner_call

TOKEN_TTL_S = int(
    yaml.safe_load(
        (Path(__file__).resolve().parent.parent / "limits.yaml").read_text(encoding="utf-8")
    )["tool_runtime"]["gate_token_ttl_s"]
)


def args_hash(args: dict[str, Any]) -> str:
    raw = json.dumps(args, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _subject(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """The call a token is about: the inner tool for a wrapper call."""
    inner = None
    try:
        inner = inner_call(tool, args)
    except Exception:
        inner = None
    if inner is None:
        return tool, args
    return inner


def _mac(key: bytes, body: bytes) -> str:
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def sign_token(
    key: bytes,
    tool: str,
    args: dict[str, Any],
    customer_id: str | None,
    world_id: str,
    now: float,
    ttl_s: int = TOKEN_TTL_S,
) -> str:
    subject_tool, subject_args = _subject(tool, args)
    claims = {
        "tool": subject_tool,
        "args": args_hash(subject_args),
        "customer": customer_id or "",
        "world": world_id,
        "exp": int(now) + ttl_s,
    }
    body = json.dumps(claims, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(body).decode("ascii") + "." + _mac(key, body)


def verify_token(
    key: bytes,
    token: str | None,
    tool: str,
    args: dict[str, Any],
    world_id: str,
    now: float,
    customer_id: str | None = None,
) -> str | None:
    """None when the token allows this call, for this customer, in this world, now; otherwise the
    reason it doesn't. The customer is the one the request names (CallMeta.customer_id), which
    must be the verified customer the core minted the token for (M1 review I5)."""
    if not token or "." not in token:
        return "no gate token"
    b64, mac = token.rsplit(".", 1)
    try:
        body = base64.urlsafe_b64decode(b64.encode("ascii"))
        claims = json.loads(body)
    except (ValueError, json.JSONDecodeError):
        return "malformed gate token"
    if not hmac.compare_digest(_mac(key, body), mac):
        return "gate token signature does not match"
    subject_tool, subject_args = _subject(tool, args)
    if claims.get("tool") != subject_tool or claims.get("args") != args_hash(subject_args):
        return "gate token was issued for a different call"
    if claims.get("world") != world_id:
        return "gate token was issued for a different world"
    if claims.get("customer", "") != (customer_id or ""):
        return "gate token was issued for a different customer"
    if int(claims.get("exp", 0)) < now:
        return "gate token expired"
    return None


def token_customer(token: str) -> str:
    """The customer a (verified) token names."""
    b64 = token.rsplit(".", 1)[0]
    return str(json.loads(base64.urlsafe_b64decode(b64.encode("ascii"))).get("customer", ""))


def sign_request(key: bytes, method: str, path: str, body: bytes, ts: int) -> str:
    return _mac(key, b"\n".join([method.upper().encode(), path.encode(), str(ts).encode(), body]))


def verify_request(
    key: bytes, method: str, path: str, body: bytes, ts: int, signature: str, now: float
) -> bool:
    if abs(now - ts) > TOKEN_TTL_S:
        return False
    return hmac.compare_digest(sign_request(key, method, path, body, ts), signature)


def sign_session(key: bytes, world_id: str, user_id: str) -> str:
    """A customer session for the customer-side path: this customer in this world."""
    body = json.dumps({"world": world_id, "user": user_id}, sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(body).decode("ascii") + "." + _mac(key, b"session\n" + body)


def verify_session(key: bytes, session: str | None, world_id: str) -> str | None:
    """The session's user ID when it is valid for this world, else None."""
    if not session or "." not in session:
        return None
    b64, mac = session.rsplit(".", 1)
    try:
        body = base64.urlsafe_b64decode(b64.encode("ascii"))
        claims = json.loads(body)
    except (ValueError, json.JSONDecodeError):
        return None
    if not hmac.compare_digest(_mac(key, b"session\n" + body), mac):
        return None
    if claims.get("world") != world_id:
        return None
    return str(claims.get("user", "")) or None
