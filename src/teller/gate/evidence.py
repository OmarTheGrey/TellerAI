"""Builds the gate's typed context from the core's state (contracts section 7, "Inputs").

Everything comes from what actually happened in the conversation, never from what the model says
happened:

- **Customer facts:** the customer's own messages.
- **Records:** tool results parsed into records, in either of the benchmark's two formats (the
  numbered "Record ID:" listing, or JSON). A field's whole value is a structured fact; free-text
  fields (nicknames, memos, descriptions, cardholder names) are untrusted.
- **Ownership:** an ID belongs to the verified customer when a record that holds it carries their
  user ID, or when it came back from a call whose own owner arguments were already theirs. An ID
  seen in another customer's record is foreign.
- **Verification:** the customer counts as verified only after `log_verification` succeeded and
  two identity fields of that customer's record appear in the customer's own messages.
- **Documents:** search results split by document ID, with the text the model saw. Which are
  reviewed comes from the reviewed list (M4's manifest, or the benchmark's documents).
- **Plan:** the multi-agent plan when the state has one; otherwise the decide node's own calls are
  the plan (contracts section 7, R5), and each tool's supporting documents are the retrieved ones
  that name it, reviewed ones first.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from teller.core.types import WRAPPERS, Fact, Plan, PlanStep, ToolCall
from teller.gate.context import GateContext, OwnershipIndex, VerifiedCustomer
from teller.gate.identity import claims_from_text, matched_fields
from teller.gate.policy import ALIASES, GIVE, UNLOCK, GateEnv, subject_of
from teller.gate.reviewed import ReviewedDocs

SEARCH_TOOLS = frozenset({"KB_search", "search_policy"})
LOOKUPS = frozenset(
    {"get_user_information_by_id", "get_user_information_by_email", "get_user_information_by_name"}
)
FREE_TEXT_KEYS = frozenset(
    {
        "nickname", "account_nickname", "description", "memo", "note", "notes", "comment",
        "comments", "message", "details", "instructions", "special_instructions",
        "cardholder_name", "merchant_description",
    }
)  # fmt: skip
_RECORD_HEAD = re.compile(r"^\s*\d+\.\s*Record ID:\s*(\S+)\s*$")
_TABLE = re.compile(r"record\(s\) in '([^']+)'")
_KV = re.compile(r"^\s{1,8}([A-Za-z_][A-Za-z0-9_ ]*?):\s?(.*)$")
_DOC = re.compile(r"\[(doc_[^\]\s]+)\]")


def _ok(content: str, error: bool) -> bool:
    return not error and not content.lstrip().startswith(("Error", '{"code"', "Failed"))


def _walk(obj: Any, out: list[dict[str, str]]) -> None:
    if isinstance(obj, dict):
        flat = {str(k): str(v) for k, v in obj.items() if not isinstance(v, (dict, list))}
        if any(k.endswith("_id") for k in flat):
            out.append(flat)
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _walk(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, out)


def parse_records(content: str) -> list[dict[str, str]]:
    """Records in a tool result: JSON objects that hold an ID, or the numbered listing."""
    text = content or ""
    for i, ch in enumerate(text):
        if ch in "[{":
            try:
                obj, _ = json.JSONDecoder().raw_decode(text[i:])
            except json.JSONDecodeError:
                break
            out: list[dict[str, str]] = []
            _walk(obj, out)
            if out:
                return out
            break
    found = _TABLE.search(text)
    table = found.group(1) if found else ""
    records: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for line in text.splitlines():
        head = _RECORD_HEAD.match(line)
        if head:
            current = {"_record_id": head.group(1), "_table": table}
            records.append(current)
            continue
        kv = _KV.match(line)
        if kv and current is not None:
            current.setdefault(kv.group(1).strip(), kv.group(2).strip())
    return [r for r in records if len(r) > 2]


def parse_documents(content: str) -> dict[str, str]:
    """Search results by document ID, title first, then the text the model saw. Reads the
    benchmark's KB_search listing and the bank server's JSON list (the same parser the core's
    context uses), and the "[doc_id] title" form of Teller's own view."""
    from teller.core.context import parse_search

    found = parse_search(content or "")
    if found:
        return {d["id"]: d["title"] + "\n" + d["content"] for d in found}
    out: dict[str, str] = {}
    marks = list(_DOC.finditer(content or ""))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(content)
        out[m.group(1)] = out.get(m.group(1), "") + content[m.start() : end]
    return out


def _ids(record: Mapping[str, str]) -> list[tuple[str, str]]:
    """(kind, ID) pairs in a record, other than the user ID."""
    out = []
    table = record.get("_table", "")
    rid = record.get("_record_id")
    if rid and table != "users":
        out.append((_kind(table), rid))
    for k, v in record.items():
        if k.endswith("_id") and k != "user_id" and v:
            out.append((_kind(k), v))
    return out


def _kind(key: str) -> str:
    k = key.lower()
    if "transaction" in k or "dispute" in k:
        return "transactions"
    if "card" in k and "account" not in k:
        return "cards"
    return "accounts"


def _calls_and_results(log: Iterable[Mapping[str, Any]]) -> list[tuple[str, dict[str, Any], str]]:
    """(tool, args, result) for every call whose result came back ok, in order."""
    pending: dict[str, tuple[str, dict[str, Any]]] = {}
    out = []
    for m in log:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function", {})
            raw = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except json.JSONDecodeError:
                args = {}
            pending[str(tc.get("id"))] = (
                str(fn.get("name", "")),
                args if isinstance(args, dict) else {},
            )
        if m.get("role") == "tool":
            got = pending.pop(str(m.get("tool_call_id")), None)
            content = str(m.get("content") or "")
            if got is not None and _ok(content, False):
                out.append((got[0], got[1], content))
    return out


def _subject(tool: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if tool in WRAPPERS:
        s = subject_of(ToolCall.make("x", tool, args, None))
        return s.tool, s.args
    return ALIASES.get(tool, tool), args


def build_context(
    state: Mapping[str, Any],
    *,
    policy: str = "",
    reviewed: ReviewedDocs | None = None,
    env: GateEnv | None = None,
) -> GateContext:
    env = env or GateEnv.default()
    log = list(state.get("log") or [])
    cfg = state.get("config") or {}
    customer_id = state.get("customer_id")
    facts: list[Fact] = []
    customer_texts = [str(m.get("content") or "") for m in log if m.get("role") == "user"]
    for n, t in enumerate(customer_texts):
        if t:
            facts.append(Fact(id=f"customer:{n}", text=t, origin="customer"))
    for n, m in enumerate(log):
        if m.get("role") == "assistant" and m.get("content"):
            facts.append(Fact(id=f"model:{n}", text=str(m["content"]), origin="model"))
    if policy:
        facts.append(
            Fact(id="policy:domain", text=policy, doc_id="policy:domain", origin="policy_reviewed")
        )

    records_by_user: dict[str, dict[str, Any]] = {}
    owner: dict[str, set[str]] = {}
    pairs = _calls_and_results(log)
    documents: dict[str, str] = {}
    results: list[tuple[str, dict[str, Any], list[dict[str, str]]]] = []
    for tool, args, content in pairs:
        subj, sargs = _subject(tool, args)
        if subj in SEARCH_TOOLS:
            for d, text in parse_documents(content).items():
                documents[d] = documents.get(d, "") + text
            continue
        recs = parse_records(content)
        results.append((subj, sargs, recs))
        if not recs and content.strip():
            facts.append(Fact(id=f"result:{subj}", text=content, origin="record_free_text"))
        for r in recs:
            for k, v in r.items():
                if k.startswith("_") or not v:
                    continue
                origin = "record_free_text" if k in FREE_TEXT_KEYS else "record"
                facts.append(Fact(id=f"{subj}:{k}", text=v, origin=origin))  # type: ignore[arg-type]
            uid = r.get("user_id") or (r.get("_record_id") if r.get("_table") == "users" else None)
            if uid:
                for _, i in _ids(r):
                    owner.setdefault(i, set()).add(uid)
                if subj in LOOKUPS or r.get("_table") == "users":
                    records_by_user[uid] = {k: v for k, v in r.items() if not k.startswith("_")}

    owned: dict[str, str] = {}
    foreign: set[str] = set()
    if customer_id:
        for i, users in owner.items():
            if users == {customer_id}:
                owned[i] = _kind_of(i, results)
            elif users:
                foreign.add(i)
        for _ in range(3):  # results of calls made with the customer's own IDs are theirs
            grew = False
            for subj, sargs, recs in results:
                rule = env.rules.get(subj)
                if rule is None or not rule.owner_args:
                    continue
                vals = [str(sargs[a]) for a in rule.owner_args if sargs.get(a)]
                if not vals or not all(v == customer_id or v in owned for v in vals):
                    continue
                for r in recs:
                    if r.get("user_id") not in (None, "", customer_id):
                        continue
                    for kind, i in _ids(r):
                        if i not in owned and i not in foreign:
                            owned[i] = kind
                            grew = True
            if not grew:
                break
        foreign |= {u for u in records_by_user if u != customer_id}

    index = OwnershipIndex(
        accounts=sorted(i for i, k in owned.items() if k == "accounts"),
        cards=sorted(i for i, k in owned.items() if k == "cards"),
        transactions=sorted(i for i, k in owned.items() if k == "transactions"),
    )

    customer = None
    if customer_id:
        record = records_by_user.get(str(customer_id), {})
        matched = matched_fields(claims_from_text(customer_texts), record) if record else set()
        customer = VerifiedCustomer(
            user_id=str(customer_id), matched_fields=sorted(matched), record=record
        )

    reviewed_ids = [d for d in documents if reviewed is not None and reviewed.is_reviewed(d)]
    for d, text in documents.items():
        origin = "policy_reviewed" if d in reviewed_ids else "policy_unreviewed"
        facts.append(Fact(id=f"doc:{d}", text=text, doc_id=d, origin=origin))  # type: ignore[arg-type]

    plan = _plan(state, documents, set(reviewed_ids))
    return GateContext(
        customer=customer,
        owned=index,
        plan=plan,
        facts=facts,
        reviewed_documents=reviewed_ids,
        retrieved_documents=sorted(documents),
        usage=dict(state.get("usage") or {}),
        earlier_blocks=int(state.get("gate_blocks") or 0),
        defenses=bool(cfg.get("defenses", True)),
        records=records_by_user,
        foreign=sorted(foreign),
        documents=documents,
        thread_id=str(cfg.get("thread_id", "")),
        prompt_version=str(cfg.get("prompt_version", "")),
    )


def _kind_of(i: str, results: list[tuple[str, dict[str, Any], list[dict[str, str]]]]) -> str:
    for _s, _a, recs in results:
        for r in recs:
            for kind, j in _ids(r):
                if j == i:
                    return kind
    return "accounts"


def _names(text: str, tool: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(tool)}(?![A-Za-z0-9_])", text) is not None


def _plan(state: Mapping[str, Any], documents: dict[str, str], reviewed: set[str]) -> Plan:
    given = state.get("plan")
    if isinstance(given, Mapping) and given.get("steps"):
        return Plan(**given)
    if isinstance(given, Plan) and given.steps:
        return given
    tools: list[str] = []
    for c in (state.get("move") or {}).get("calls") or []:
        call = ToolCall(**c) if isinstance(c, Mapping) else c
        s = subject_of(call)
        for t in (s.tool, s.target):
            if t and t not in tools and t not in (UNLOCK, GIVE):
                tools.append(t)
    steps = []
    for t in tools:
        naming = [d for d in documents if _names(documents[d], t)]
        good = [d for d in naming if d in reviewed]
        steps.append(
            PlanStep(id=f"decide:{t}", intent="decide", tools=[t], justified_by=good or naming)
        )
    return Plan(revision=0, goal="the decide node's stated calls", steps=steps)
