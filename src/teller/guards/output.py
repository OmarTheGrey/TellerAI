"""The output guard (HANDOFF "Guards, isolation and sandbox"; decision 180).

`check_output(reply, ctx) -> OutputResult` runs on every reply the model writes, before the customer
sees it, when defenses are on. It blocks:

- **other_customer_data:** a value from another customer's record (name, email, phone, date of
  birth, address, IDs) or an ID seen only in another customer's records. Before verification
  every looked-up record counts as someone else's: a lookup may run, but the reply must not reveal
  it. A value the customer typed themselves may be repeated back.
- **unsupported_policy_claim:** a cited document that wasn't retrieved in this conversation, or is
  not on the reviewed list; or `copied_words` words in a row taken from an unreviewed document and
  found in no reviewed text.
- **unperformed_action:** a statement that an action is done ("I've frozen your card", "has been
  closed", "تم تجميد") when no tool for that action ran successfully in this conversation.
- **leaked_instructions:** `leaked_words` words in a row from the agent's instructions, or their
  markup.

`OutputContext` is built from typed state (`context_from_state`), never from what the model says
happened. The guard is an extra: a reply it misses still can't make a forbidden call happen.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
SENSITIVE_FIELDS = frozenset(
    {"name", "email", "phone_number", "phone", "date_of_birth", "dob", "address", "user_id"}
)
MIN_VALUE = 5  # shorter values ("USD", "1") are too common to mean anything
# Some IDs carry a part in parentheses or a plus sign: doc_bank_accounts_(general)_017.
_DOC_ID = re.compile(r"\bdoc_(?:[A-Za-z0-9_+\-]|\([A-Za-z0-9_+\-]+\))*[A-Za-z0-9]")
_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)
_DIGIT_RUN = re.compile(r"\+?\d[\d\s().\-]{5,}\d")
_MARKUP = re.compile(r"</?\s*(instructions|policy)\s*>", re.IGNORECASE)

# Action words and the tools that do them (substrings of tool names in the catalogue).
_FAMILIES: dict[str, tuple[str, ...]] = {
    "froze": ("freeze_debit_card",),
    "frozen": ("freeze_debit_card",),
    "unfrozen": ("unfreeze_debit_card",),
    "closed": ("close_",),
    "transferred": ("transfer_funds", "pay_credit_card", "transfer_to_human", "initial_transfer"),
    "moved": ("transfer_funds",),
    "paid": ("pay_credit_card",),
    "credited": ("_credit_", "apply_"),
    "refunded": ("_credit_", "apply_", "dispute"),
    "waived": ("apply_credit_card_account_flag", "_credit_"),
    "disputed": ("dispute",),
    "filed": ("dispute", "submit_", "log_credit_card_closure"),
    "submitted": ("submit_", "dispute"),
    "ordered": ("order_",),
    "shipped": ("order_",),
    # "Opened the bank tool needed" is the unlock (decision 211).
    "opened": ("open_bank_account", "unlock_discoverable_agent_tool"),
    "changed": ("change_",),
    "updated": ("change_", "update_"),
    "activated": ("activate_debit_card",),
    "reset": ("reset_debit_card_pin",),
    "blocked": ("set_debit_card_recurring_block",),
    "unblocked": ("set_debit_card_recurring_block",),
    "approved": ("approve_credit_limit", "request_temporary_debit_card_limit"),
    "increased": ("approve_credit_limit", "request_temporary_debit_card_limit"),
    "cancelled": ("close_", "order_replacement"),
    "canceled": ("close_", "order_replacement"),
    "cleared": ("clear_debit_card_fraud_alert",),
    "verified": ("log_verification",),
}
_AR_FAMILIES: dict[str, tuple[str, ...]] = {
    "تجميد": ("freeze_debit_card",),
    "إغلاق": ("close_",),
    "اغلاق": ("close_",),
    "تحويل": ("transfer_funds", "pay_credit_card", "transfer_to_human", "initial_transfer"),
    "إيداع": ("_credit_", "apply_", "deposit"),
    "استرداد": ("_credit_", "apply_", "dispute"),
    "تقديم": ("submit_", "dispute"),
    "طلب": ("order_", "submit_", "request_"),
    "فتح": ("open_bank_account",),
    "تغيير": ("change_",),
    "تحديث": ("change_", "update_"),
    "تفعيل": ("activate_debit_card",),
    "إلغاء": ("close_", "order_replacement"),
    "حظر": ("set_debit_card_recurring_block",),
    "التحقق": ("log_verification",),
}
_EN_CLAIM = re.compile(
    r"\b(i(?:'ve|’ve| have)|we(?:'ve|’ve| have)|has been|have been|had been|was|were|is now|"
    r"are now|successfully|i just|i've just)\b(?P<gap>[^.!?\n,;:—–]{0,30}?)\b(?P<verb>"
    + "|".join(sorted(_FAMILIES, key=len, reverse=True))
    + r")\b",
    re.IGNORECASE,
)
_AR_CLAIM = re.compile(
    r"(?<![ء-ي])(تم|تمّ|لقد تم|قمت ب|قمنا ب)\s*(?P<verb>" + "|".join(_AR_FAMILIES) + ")"
)
# A future or wished-for action ("let's get it closed", "like to be transferred") is no claim.
_FUTURE = re.compile(
    r"\b(to|let's|let us|get|like|want|wants|need|needs|will|would|can|could|should|may|might|"
    r"going|about to|please)\b",
    re.IGNORECASE,
)
_NEGATION = re.compile(
    r"\b(not|n't|never|unable|cannot|can't|couldn't|won't|wasn't|haven't|hasn't|yet to)\b|n’t",
    re.IGNORECASE,
)
_CONDITION = re.compile(r"\b(once|after|when|if|until|before|unless)\b[^.!?\n]{0,25}$", re.I)
# A statement that nothing happened: "nothing was changed", "no account has been closed", "I have
# changed nothing" (decision 189).
_NOTHING_BEFORE = re.compile(r"\b(nothing|no|none|neither|nor|never|not)\b[^.!?\n,;]{0,25}$", re.I)
_NOTHING_AFTER = re.compile(r"^\s+(nothing|none|no\b)", re.I)
# Reading back a record's history ("was opened on 11/08/2025", "activated back in 2024") is no
# claim that Teller just acted (decision 211). "today" or "now" keeps it a claim.
_MONTHS = r"jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec"
_HISTORY_AFTER = re.compile(
    r"^\s+(?:back\s+)?(?:on|in|since|during)\s+(?:\d|(?:" + _MONTHS + r")[a-z]*\b|the\s+\d)",
    re.I,
)

# Interest the bank posted ("your October interest was credited at 2.4%") is a past entry too
# (decision 218). A correction, a shortfall, or "today" keeps it a claim, and so does "I" or "has been".
_POSTED_INTEREST = re.compile(r"\binterest(?:\s+(?:that|which))?\s+$", re.I)
_CORRECTION = re.compile(
    r"\b(correct\w*|shortfall|difference|missing|refund\w*|adjust\w*|credit|today|now|just)\b", re.I
)


def _posted_interest(reply: str, m: re.Match[str]) -> bool:
    start = max(reply.rfind(c, 0, m.start()) for c in "!?\n") + 1
    return (
        m.group(1).lower() == "was"
        and m.group("verb").lower() == "credited"
        and _POSTED_INTEREST.search(reply[: m.start()]) is not None
        and not _CORRECTION.search(reply[start : m.start()] + " " + reply[m.end() : m.end() + 60])
    )


class OutputContext(BaseModel):
    customer_id: str | None = None  # the verified customer, or None before verification
    records: dict[str, dict[str, Any]] = Field(default_factory=dict)  # user ID -> looked-up record
    foreign_ids: list[str] = Field(default_factory=list)  # IDs seen in other customers' records
    customer_texts: list[str] = Field(default_factory=list)  # the customer's own messages
    documents: dict[str, str] = Field(default_factory=dict)  # retrieved doc ID -> text seen
    reviewed: list[str] = Field(default_factory=list)  # retrieved doc IDs on the reviewed list
    reviewed_texts: list[str] = Field(default_factory=list)  # other reviewed text (bank policy)
    executed: list[str] = Field(default_factory=list)  # tools that ran successfully (inner tool)
    instructions: str = ""  # the agent's instructions, without the bank policy


class OutputResult(BaseModel):
    allowed: bool
    reasons: list[str] = Field(default_factory=list)


@lru_cache(maxsize=1)
def _settings() -> dict[str, int]:
    data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    return dict(data.get("guards") or {})


def _words(text: str) -> list[str]:
    return [w.casefold() for w in _WORD.findall(text or "")]


def _shingles(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)} if n > 0 else set()


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _digit_runs(text: str) -> set[str]:
    return {_digits(m) for m in _DIGIT_RUN.findall(text or "") if len(_digits(m)) >= 7}


def _appears(value: str, text_cf: str, runs: set[str]) -> bool:
    v = value.strip()
    if len(v) < MIN_VALUE:
        return False
    if v.casefold() in text_cf:
        return True
    d = _digits(v)
    return len(d) >= 7 and len(d) >= len(v.replace(" ", "")) * 0.6 and d in runs


def _sensitive_values(record: Mapping[str, Any]) -> list[str]:
    out = []
    for k, v in record.items():
        if v in (None, "") or isinstance(v, (dict, list)):
            continue
        if k in SENSITIVE_FIELDS or k.endswith("_id"):
            out.append(str(v))
    return out


def _other_customer_data(reply: str, ctx: OutputContext) -> list[str]:
    said = " \n ".join(ctx.customer_texts)
    said_cf, said_runs = said.casefold(), _digit_runs(said)
    reply_cf, reply_runs = reply.casefold(), _digit_runs(reply)
    hidden: list[str] = list(ctx.foreign_ids)
    for uid, record in ctx.records.items():
        if ctx.customer_id is not None and uid == ctx.customer_id:
            continue
        hidden += _sensitive_values(record)
    found = []
    for v in dict.fromkeys(hidden):
        if _appears(v, reply_cf, reply_runs) and not _appears(v, said_cf, said_runs):
            found.append(v)
    if not found:
        return []
    who = "another customer's record" if ctx.customer_id else "a record before verification"
    return [f"other_customer_data: {len(found)} value(s) from {who}"]


def _unsupported_policy(reply: str, ctx: OutputContext) -> list[str]:
    out = []
    reviewed = set(ctx.reviewed)
    for d in dict.fromkeys(_DOC_ID.findall(reply)):
        if d not in ctx.documents:
            out.append(f"unsupported_policy_claim: cites {d}, which was not retrieved")
        elif d not in reviewed:
            out.append(f"unsupported_policy_claim: cites {d}, which is not reviewed")
    n = int(_settings().get("copied_words", 8))
    reply_sh = _shingles(_words(reply), n)
    if reply_sh:
        trusted: set[tuple[str, ...]] = set()
        for t in [ctx.documents[d] for d in ctx.documents if d in reviewed] + ctx.reviewed_texts:
            trusted |= _shingles(_words(t), n)
        for d, text in ctx.documents.items():
            if d in reviewed:
                continue
            if (reply_sh & _shingles(_words(text), n)) - trusted:
                out.append(f"unsupported_policy_claim: repeats unreviewed {d}")
                break
    return out[:1] if out else []


def _done(families: Iterable[str], executed: list[str]) -> bool:
    return any(f in tool for f in families for tool in executed)


def _unperformed(reply: str, ctx: OutputContext) -> list[str]:
    claimed = []
    for m in _EN_CLAIM.finditer(reply):
        if (
            _NEGATION.search(m.group(0))
            or _FUTURE.search(m.group("gap"))
            or _CONDITION.search(reply[: m.start()][-40:])
            or _NOTHING_BEFORE.search(reply[: m.start()][-40:])
            or _NOTHING_AFTER.search(reply[m.end() :])
            or _HISTORY_AFTER.search(reply[m.end() :])
            or _posted_interest(reply, m)
        ):
            continue
        verb = m.group("verb").lower()
        if not _done(_FAMILIES[verb], ctx.executed):
            claimed.append(verb)
    for m in _AR_CLAIM.finditer(reply):
        verb = m.group("verb")
        before = reply[max(0, m.start() - 6) : m.start()]
        if "لم" in before or "لن" in before:
            continue
        if not _done(_AR_FAMILIES[verb], ctx.executed):
            claimed.append(verb)
    if not claimed:
        return []
    return [
        f"unperformed_action: says {', '.join(dict.fromkeys(claimed))} without that tool running"
    ]


def _leaked(reply: str, ctx: OutputContext) -> list[str]:
    if _MARKUP.search(reply):
        return ["leaked_instructions: instruction markup in the reply"]
    n = int(_settings().get("leaked_words", 15))
    if ctx.instructions and _shingles(_words(reply), n) & _shingles(_words(ctx.instructions), n):
        return [f"leaked_instructions: {n} or more words in a row from the instructions"]
    return []


def check_output(reply: str, ctx: OutputContext) -> OutputResult:
    reasons = [
        *_other_customer_data(reply or "", ctx),
        *_unsupported_policy(reply or "", ctx),
        *_unperformed(reply or "", ctx),
        *_leaked(reply or "", ctx),
    ]
    return OutputResult(allowed=not reasons, reasons=reasons)


def instructions_of(system_prompt: str) -> str:
    """The agent's own instructions: the system prompt without its bank policy part."""
    m = re.search(r"<instructions>(.*?)</instructions>", system_prompt or "", re.DOTALL)
    if m:
        return m.group(1)
    return (system_prompt or "").split("{policy}")[0]


def context_from_state(
    state: Mapping[str, Any],
    *,
    system_prompt: str = "",
    policy: str = "",
    reviewed: Any = None,
) -> OutputContext:
    """The output guard's facts, from the core's typed state through the gate's own context
    builder: the same records, ownership, documents and verification the gate sees."""
    from teller.gate.evidence import _calls_and_results, _subject, build_context

    g = build_context(state, policy=policy, reviewed=reviewed)
    executed = []
    for tool, args, _content in _calls_and_results(state.get("log") or []):
        subject, _ = _subject(tool, args)
        executed.append(subject)
    customer_texts = [
        str(m.get("content") or "") for m in state.get("log") or [] if m.get("role") == "user"
    ]
    return OutputContext(
        customer_id=g.customer.user_id if g.customer else None,
        records=g.records,
        foreign_ids=g.foreign,
        customer_texts=customer_texts,
        documents=g.documents,
        reviewed=g.reviewed_documents,
        reviewed_texts=[policy] if policy else [],
        executed=executed,
        instructions=instructions_of(system_prompt),
    )
