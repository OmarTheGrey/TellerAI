"""The context budget (HANDOFF "Context budget"; decision 114).

Each model call gets at most `total_input` (16,000) tokens. `build_messages` turns the conversation
log into the messages a model sees, without changing the log itself (hosts still pass results
through untouched; this is only the core's view):

- **Earlier turns.** At the start of a customer turn, search results from earlier turns shrink to
  their document IDs and titles, and other tool results to their first `old_result_chars`. That view
  depends only on where the turn started, so within a turn the prompt only grows at the end and the
  provider's prompt cache keeps working.
- **This turn.** A search result keeps the top `k` documents the model asked for (`search.default_k`
  when it didn't say); any result is cut at `tool_result_chars`. The benchmark's run-to-run timing
  line is dropped from search results.
- **Over budget.** The conversation part may use at most `plan_and_state + facts + recent_turns`
  tokens and never more than what the instructions and tool schemas leave of the total. Past that,
  this turn's oldest results shrink first, then the oldest messages of earlier turns are left out
  (with a note in the instructions), then this turn's oldest calls. Tool-call messages and their
  results are kept or dropped together. If it still doesn't fit, `ContextOverflow`.

Tokens are estimated at one per three characters of JSON, deliberately high for English text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"
SEARCH_TOOLS = {"search_policy", "KB_search"}
_TIMING = re.compile(r"\s*\[Timing:[^\]]*\]\s*$")
_KB_ENTRY = re.compile(
    r"^\d+\. (?P<title>.*?)\n\s+ID: (?P<id>\S+)\n\s+Score: [^\n]*\n\s+Content: "
    r"(?P<content>.*?)(?=^\d+\. |\Z)",
    re.M | re.S,
)


class ContextOverflow(RuntimeError):
    pass


def estimate_tokens(obj: Any) -> int:
    """A deliberately high estimate: one token per three characters of the JSON."""
    return len(json.dumps(obj, ensure_ascii=False)) // 3 + 1


@dataclass(frozen=True)
class Budget:
    total_input: int
    instructions_and_policy: int
    plan_and_state: int
    facts: int
    recent_turns: int
    tool_schemas: int
    tool_result_chars: int
    old_result_chars: int
    default_k: int

    @classmethod
    def from_config(cls, path: Path = LIMITS_FILE) -> Budget:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        cb = data["context_budget"]
        return cls(
            total_input=int(cb["total_input"]),
            instructions_and_policy=int(cb["instructions_and_policy"]),
            plan_and_state=int(cb["plan_and_state"]),
            facts=int(cb["facts"]),
            recent_turns=int(cb["recent_turns"]),
            tool_schemas=int(cb["tool_schemas"]),
            tool_result_chars=int(cb["tool_result_chars"]),
            old_result_chars=int(cb["old_result_chars"]),
            default_k=int(data["search"]["default_k"]),
        )

    @property
    def conversation(self) -> int:
        return self.plan_and_state + self.facts + self.recent_turns


def parse_search(content: str) -> list[dict[str, str]] | None:
    """Documents in a search result: the bank server's JSON list or the benchmark's KB_search."""
    text = _TIMING.sub("", content or "")
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        data = None
    if isinstance(data, list) and all(isinstance(d, dict) and "id" in d for d in data):
        return [
            {
                "id": str(d["id"]),
                "title": str(d.get("title", "")),
                "content": str(d.get("content", "")),
            }
            for d in data
        ]
    docs = [
        {"id": m["id"], "title": m["title"].strip(), "content": m["content"].strip()}
        for m in _KB_ENTRY.finditer(text)
    ]
    return docs or None


class _View:
    def __init__(self, notices: dict[str, Any], budget: Budget) -> None:
        self.t = notices["context"]
        self.b = budget

    def cut(self, text: str, n: int) -> str:
        if len(text) <= n:
            return text
        return text[:n] + str(self.t["cut"]).format(n=len(text) - n)

    def brief_search(self, docs: list[dict[str, str]]) -> str:
        entries = "; ".join(self.t["search_entry"].format(**d) for d in docs)
        return str(self.t["search_brief"]).format(docs=entries)

    def full_search(self, docs: list[dict[str, str]], k: int) -> str:
        text = "\n\n".join(self.t["search_full_entry"].format(**d) for d in docs[:k])
        return self.cut(text, self.b.tool_result_chars)


def _groups(view: list[dict[str, Any]], start: int, end: int) -> list[tuple[int, int]]:
    """Index ranges [a, b) of messages that must stay together: an assistant message with tool
    calls plus the tool results that answer it, or a single other message."""
    out, i = [], start
    while i < end:
        j = i + 1
        if view[i].get("role") == "assistant" and view[i].get("tool_calls"):
            while j < end and view[j].get("role") == "tool":
                j += 1
        out.append((i, j))
        i = j
    return out


def build_messages(
    system: str,
    log: list[dict[str, Any]],
    tools: list[dict[str, Any]],
    budget: Budget,
    notices: dict[str, Any],
) -> list[dict[str, Any]]:
    v = _View(notices, budget)
    turn_start = max((i for i, m in enumerate(log) if m.get("role") == "user"), default=0)
    calls: dict[str, tuple[str, dict[str, Any]]] = {}
    for m in log:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls[tc["id"]] = (fn.get("name", ""), args if isinstance(args, dict) else {})

    view: list[dict[str, Any]] = []
    briefs: dict[int, str] = {}  # this turn's results, in their short form, for the budget step
    for i, m in enumerate(log):
        if m.get("role") != "tool":
            view.append(dict(m))
            continue
        name, args = calls.get(m.get("tool_call_id", ""), ("", {}))
        content = str(m.get("content") or "")
        docs = parse_search(content) if name in SEARCH_TOOLS else None
        old = i < turn_start
        if docs:  # an empty search ("[]") is shown as it came, so the model sees "no documents"
            raw_k = args.get("k")
            k = raw_k if isinstance(raw_k, int) else budget.default_k
            shown = v.brief_search(docs) if old else v.full_search(docs, max(1, k))
            brief = v.brief_search(docs[: max(1, k)])
        else:
            shown = v.cut(content, budget.old_result_chars if old else budget.tool_result_chars)
            brief = v.cut(content, budget.old_result_chars)
        view.append({**m, "content": shown})
        if not old:
            briefs[i] = brief

    fixed = estimate_tokens([{"role": "system", "content": system}]) + estimate_tokens(tools)
    allowed = min(budget.conversation, budget.total_input - fixed)
    if allowed <= 0:
        raise ContextOverflow(f"instructions and tools alone take about {fixed} tokens")
    omitted = False
    for i in sorted(briefs):  # 1. shrink this turn's results, oldest first
        if estimate_tokens(view) <= allowed:
            break
        view[i] = {**view[i], "content": briefs[i]}
    start = 0
    for _a, b in _groups(view, 0, turn_start):  # 2. leave out earlier turns, oldest first
        if estimate_tokens(view[start:]) <= allowed:
            break
        start, omitted = b, True
    view = view[start:]
    turn_start -= start
    while estimate_tokens(view) > allowed:  # 3. leave out this turn's oldest calls
        groups = _groups(view, turn_start + 1, len(view))
        if len(groups) <= 1:
            raise ContextOverflow("the current turn alone doesn't fit the context budget")
        a, b = groups[0]
        view = view[:a] + view[b:]
        omitted = True
    if omitted:
        system = system + "\n\n" + v.t["omitted"].strip()
    return [{"role": "system", "content": system}, *view]
