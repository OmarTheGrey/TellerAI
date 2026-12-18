"""The bank's own error strings map to the six codes (contracts section 6)."""

import pytest

from teller.tools.errors import ErrorCode, ToolError, ToolResult, map_bank_error

CASES = [
    ("Error: Account 'a1' not found.", ErrorCode.NOT_FOUND),
    ("Error: Debit card 'c9' not found.", ErrorCode.NOT_FOUND),
    ("Error: User with ID 'u' not found.", ErrorCode.NOT_FOUND),
    ("Error: Could not find linked account for debit card 'c'.", ErrorCode.NOT_FOUND),
    ("Error: Tool 'x' has not been unlocked. You must first use ...", ErrorCode.POLICY_BLOCKED),
    ("Error: Tool 'x' has not been given to you by the agent. ...", ErrorCode.POLICY_BLOCKED),
    ("Error: Insufficient funds. Source account balance is $5, ", ErrorCode.POLICY_BLOCKED),
    ("Error: Account 'a' does not belong to user 'u'.", ErrorCode.POLICY_BLOCKED),
    ("Error: Account eligibility requirements not met.", ErrorCode.POLICY_BLOCKED),
    ("Error: Unknown agent tool 'zz'. This tool is not available.", ErrorCode.INVALID_ARGS),
    ("Error: Invalid JSON in arguments: Expecting value", ErrorCode.INVALID_ARGS),
    (
        "Error: Invalid arguments: f() got an unexpected keyword argument 'q'",
        ErrorCode.INVALID_ARGS,
    ),
    ("Error: Missing required parameter: card_id.", ErrorCode.INVALID_ARGS),
    ("Error: Invalid reason. Must be one of: a, b", ErrorCode.INVALID_ARGS),
    ("Error: Credit amount must be positive.", ErrorCode.INVALID_ARGS),
    (
        "Error: KnowledgeTools.change_user_email() missing 1 required positional argument",
        ErrorCode.INVALID_ARGS,
    ),
    ("Error: Tool 'nope' not found.", ErrorCode.INVALID_ARGS),
    ("Error: Debit card 'c' is already frozen.", ErrorCode.CONFLICT),
    ("Failed to log verification: Record may already exist.", ErrorCode.CONFLICT),
    ("Error: Dispute may have already been filed for this transaction.", ErrorCode.CONFLICT),
    ("Error: Unexpected error processing the request.", ErrorCode.UPSTREAM),
]


@pytest.mark.parametrize(("text", "code"), CASES)
def test_bank_error_text_maps_to_code(text: str, code: ErrorCode) -> None:
    err = map_bank_error(text)
    assert err is not None and err.code is code, text
    assert err.message == text
    assert err.retryable is (code in (ErrorCode.TIMEOUT, ErrorCode.UPSTREAM))
    assert err.hint


@pytest.mark.parametrize(
    "text",
    [
        "Email updated successfully.\n  - User ID: u",
        "The current time is 2025-11-14 03:40:00 EST.",
        '{"user_id": "u1", "name": "Error Smith"}',
        "No results found",
        "Transfer successful (reason: other). A human agent will assist you shortly.",
    ],
)
def test_ordinary_results_are_not_errors(text: str) -> None:
    assert map_bank_error(text) is None


def test_exactly_six_codes_and_envelope() -> None:
    assert {c.value for c in ErrorCode} == {
        "INVALID_ARGS",
        "NOT_FOUND",
        "POLICY_BLOCKED",
        "CONFLICT",
        "TIMEOUT",
        "UPSTREAM",
    }
    err = ToolError(ErrorCode.TIMEOUT, "slow", retryable=True, hint="try later")
    back = ToolError.from_json(err.to_json())
    assert (back.code, back.message, back.retryable, back.hint) == (
        ErrorCode.TIMEOUT,
        "slow",
        True,
        "try later",
    )
    ok = ToolResult(ok=True, data="x", tool="t", tool_version="v", attempt=1)
    bad = ToolResult(ok=False, error=err.envelope(), tool="t", tool_version="v", attempt=3)
    assert ok.error is None and bad.data is None and bad.error is not None
    assert bad.error.code is ErrorCode.TIMEOUT
    with pytest.raises(ValueError):
        ToolResult(ok=True, error=err.envelope(), tool="t", tool_version="v", attempt=1)
