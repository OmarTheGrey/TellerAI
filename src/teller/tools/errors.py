"""Structured tool errors and the result envelope (HANDOFF "Tools and MCP server").

Every tool result is a `ToolResult`: `ok`, then either `data` or `error`, plus the tool, its
catalogue version and the attempt number. An error carries one of six codes, a message, whether a
retry could help, and a hint for the model. `map_bank_error` turns the bank's own error strings into
these codes; the table below is covered by tests/tools/test_errors.py and the parity test.
"""

from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, model_validator


class ErrorCode(StrEnum):
    INVALID_ARGS = "INVALID_ARGS"
    NOT_FOUND = "NOT_FOUND"
    POLICY_BLOCKED = "POLICY_BLOCKED"
    CONFLICT = "CONFLICT"
    TIMEOUT = "TIMEOUT"
    UPSTREAM = "UPSTREAM"


RETRYABLE = frozenset({ErrorCode.TIMEOUT, ErrorCode.UPSTREAM})

HINTS = {
    ErrorCode.INVALID_ARGS: "Fix the arguments to match the parameters; do not repeat the call.",
    ErrorCode.NOT_FOUND: "Check the identifier against the customer's records before trying again.",
    ErrorCode.POLICY_BLOCKED: "The bank refused this action; explain why or choose another step.",
    ErrorCode.CONFLICT: "Already done, or it clashes with the current state; check first.",
    ErrorCode.TIMEOUT: "The bank did not answer in time; the action may not have happened.",
    ErrorCode.UPSTREAM: "The bank system failed; say so plainly and do not claim success.",
}


class ErrorEnvelope(BaseModel):
    code: ErrorCode
    message: str
    retryable: bool
    hint: str


class ToolError(Exception):
    """A structured tool failure. Raised by validation, the runtime and the bank server."""

    def __init__(
        self,
        code: ErrorCode,
        message: str,
        retryable: bool | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = ErrorCode(code)
        self.message = message
        self.retryable = self.code in RETRYABLE if retryable is None else retryable
        self.hint = hint or HINTS[self.code]

    def envelope(self) -> ErrorEnvelope:
        return ErrorEnvelope(
            code=self.code, message=self.message, retryable=self.retryable, hint=self.hint
        )

    def to_json(self) -> str:
        return self.envelope().model_dump_json()

    @classmethod
    def from_json(cls, text: str) -> ToolError:
        env = ErrorEnvelope.model_validate_json(text)
        return cls(env.code, env.message, env.retryable, env.hint)

    def __repr__(self) -> str:
        return f"ToolError({self.code.value}, {self.message!r})"


class ToolResult(BaseModel):
    """The envelope every executed (or refused) call returns to the core."""

    ok: bool
    data: Any = None
    error: ErrorEnvelope | None = None
    tool: str
    tool_version: str = ""
    attempt: int = 1
    truncated: bool = False
    replayed: bool = False  # answered from the bank's idempotency record, not run again

    @model_validator(mode="after")
    def _one_of(self) -> ToolResult:
        if self.ok and self.error is not None:
            raise ValueError("a successful result carries no error")
        if not self.ok and self.error is None:
            raise ValueError("a failed result carries an error")
        return self

    @classmethod
    def failure(
        cls, err: ToolError, tool: str, tool_version: str = "", attempt: int = 1
    ) -> ToolResult:
        return cls(
            ok=False, error=err.envelope(), tool=tool, tool_version=tool_version, attempt=attempt
        )


# The bank's error strings, first match wins. Only text that starts like an error is mapped;
# everything else is an ordinary result (a lookup that finds nothing is not an error).
_STARTS = re.compile(r"^\s*(Error\b|Failed\b)", re.IGNORECASE)
_TABLE: list[tuple[re.Pattern[str], ErrorCode]] = [
    (re.compile(r"has not been (unlocked|given to you)", re.I), ErrorCode.POLICY_BLOCKED),
    (re.compile(r"Unexpected error processing", re.I), ErrorCode.UPSTREAM),
    (re.compile(r"^Error: Tool '[^']*' not found", re.I), ErrorCode.INVALID_ARGS),
    (
        re.compile(
            r"Unknown (agent|discoverable) tool|Invalid JSON|Invalid arguments|Unexpected parameter"
            r"|unexpected keyword|Missing required|missing \d+ required|\bInvalid\b|must be (a|an|"
            r"exactly|positive|one of|different)\b|is required|are required|got '",
            re.I,
        ),
        ErrorCode.INVALID_ARGS,
    ),
    (re.compile(r"not found|Could not find", re.I), ErrorCode.NOT_FOUND),
    (re.compile(r"\balready\b", re.I), ErrorCode.CONFLICT),
]


def map_bank_error(text: str) -> ToolError | None:
    """The structured error for a bank result that is an error, or None for an ordinary result."""
    if not isinstance(text, str) or not _STARTS.match(text):
        return None
    for pattern, code in _TABLE:
        if pattern.search(text):
            return ToolError(code, text)
    return ToolError(ErrorCode.POLICY_BLOCKED, text)


def parse_envelope(text: str) -> ToolError | None:
    """A ToolError from a JSON error envelope, or None when the text isn't one."""
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict) or "code" not in data:
        return None
    try:
        return ToolError.from_json(text)
    except ValueError:
        return None
