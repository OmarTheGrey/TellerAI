"""The context budget (HANDOFF "Context budget"; decision 114).

Each model call gets at most `total_input` tokens: 150,000 (decision 215), or the 16,000 the older
recordings were made with. `build_messages` turns the conversation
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
- **Kept evidence** (`Budget.evidence == "kept"`, decision 212; the single agent's live setting).
  Earlier turns' search results keep each document's first `trimmed_doc_chars` instead of only its
  ID and title. Over budget: earlier turns' results go to IDs and titles, then this turn's results
  to the shortened form, then earlier turns are left out, and only then are this turn's results cut
  to IDs and titles. The default, "titles", is decision 114's view, which the recordings replay.
- **Full evidence** ("full", decision 215; the single agent's setting with the 150,000-token
  window). Earlier turns stay exactly as they were first shown, so the prompt only grows at its end
  for the whole conversation, and the conversation may use everything the instructions and tools
  leave of `total_input`. Over budget: earlier search results to the shortened form, then the
  "kept" order.

Tokens are estimated at one per three characters of JSON, deliberately high for English text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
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
    # "titles": decision 114's view (earlier search results as IDs and titles). "kept" (decision
    # 212): earlier search results keep each document's first `trimmed_doc_chars`, and over budget
    # earlier turns go before this turn's policy text is cut to titles. "full" (decision 215):
    # earlier turns stay whole, and the conversation may fill what is left of `total_input`.
    evidence: str = "titles"
    trimmed_doc_chars: int = 1200
    # Decision 218: the host has already chosen what a search brings (the best matches and the named
    # product's pages), so the view shows at least this many of its documents.
    min_docs: int = 0

    @classmethod
    def from_config(
        cls,
        path: Path = LIMITS_FILE,
        *,
        changes: dict[str, int] | None = None,
        evidence: str = "titles",
    ) -> Budget:
        """`changes`: what the model mode changes in `context_budget` (Settings.context_window)."""
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        cb = {**data["context_budget"], **(changes or {})}
        return cls(
            evidence=evidence,
            trimmed_doc_chars=int(cb.get("trimmed_doc_chars", 1200)),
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
        if self.evidence == "full":
            return self.total_input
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

    def trimmed_search(self, docs: list[dict[str, str]], k: int) -> str:
        """Each of the top k documents with its first `trimmed_doc_chars` (decision 212)."""
        n = self.b.trimmed_doc_chars
        text = "\n\n".join(
            self.t["search_full_entry"].format(**{**d, "content": self.cut(d["content"], n)})
            for d in docs[:k]
        )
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

    full = budget.evidence == "full"
    kept = full or budget.evidence == "kept"
    view: list[dict[str, Any]] = []
    briefs: dict[int, str] = {}  # this turn's results, in their short form, for the budget step
    trims: dict[int, str] = {}  # kept: this turn's search results with each document shortened
    old_briefs: dict[int, str] = {}  # kept: earlier turns' search results as IDs and titles
    old_trims: dict[int, str] = {}  # full: earlier turns' search results with documents shortened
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
            k = max(1, budget.min_docs, raw_k if isinstance(raw_k, int) else budget.default_k)
            brief = v.brief_search(docs[:k])
            if old and full:
                shown = v.full_search(docs, k)
                old_trims[i], old_briefs[i] = v.trimmed_search(docs, k), brief
            elif old and kept:
                shown = v.trimmed_search(docs, k)
                old_briefs[i] = brief
            elif old:
                shown = v.brief_search(docs)
            else:
                shown = v.full_search(docs, k)
                if kept:
                    trims[i] = v.trimmed_search(docs, k)
        else:
            short = old and not full
            shown = v.cut(content, budget.old_result_chars if short else budget.tool_result_chars)
            brief = v.cut(content, budget.old_result_chars)
        view.append({**m, "content": shown})
        if not old:
            briefs[i] = brief

    fixed = estimate_tokens([{"role": "system", "content": system}]) + estimate_tokens(tools)
    allowed = min(budget.conversation, budget.total_input - fixed)
    if allowed <= 0:
        raise ContextOverflow(f"instructions and tools alone take about {fixed} tokens")
    omitted = False

    def shrink(steps: dict[int, str], offset: int = 0) -> None:
        """Replace results with a shorter form, oldest first, until the view fits. The titles
        view replaces unconditionally, as decision 114's code did, so recordings replay."""
        for i in sorted(steps):
            if estimate_tokens(view) <= allowed:
                return
            longer = len(steps[i]) >= len(str(view[i - offset].get("content") or ""))
            if not (kept and longer):
                view[i - offset] = {**view[i - offset], "content": steps[i]}

    if kept:
        shrink(old_trims)  # full only: earlier turns' policy text to each document's first part
        shrink(old_briefs)  # 1. earlier turns' policy text to IDs and titles
        shrink(trims)  # 2. this turn's policy text, oldest first, to each document's first part
    else:
        shrink(briefs)  # 1. shrink this turn's results, oldest first
    start = 0
    for _a, b in _groups(view, 0, turn_start):  # leave out earlier turns, oldest first
        if estimate_tokens(view[start:]) <= allowed:
            break
        start, omitted = b, True
    view = view[start:]
    turn_start -= start
    if kept:
        shrink(briefs, offset=start)  # 3. only then this turn's results to their short form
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


# ---------------------------------------------------------------------------------------------
# The multi-agent pattern's prompts (plan 06 task 4; decision 152)
# ---------------------------------------------------------------------------------------------
#
# Every multi-agent model call is laid out by `build_prompt` in the hand-off's six sections, each
# held to its share of `total_input` (the table shows the 16,000-token shares; limits.yaml
# `context_budget_by_mode` has the 150,000-token ones):
#
# | Section                   | Share | When too long                                          |
# | instructions_and_policy   | 3,000 | Fixed: `BudgetExceeded`; never truncated                |
# | plan_and_state            | 2,000 | Finished steps collapse to one line; then BudgetExceeded |
# | facts                     | 4,000 | The best-ranked are kept (the caller orders them)       |
# | recent_turns              | 4,000 | Older turns are shortened, then left out (with a count) |
# | lessons_and_exemplars     | 1,500 | The top matches are kept                                |
# | tool_schemas              | 1,500 | Only the step's tools are shown (`select_tools`); the   |
# |                           |       | most relevant kept; BudgetExceeded if even one won't fit |
#
# Verification status, approvals and the plan come from typed state (`PromptInput.state`), so
# shortening turns can't lose them. The shortening is done in code, without a model call.

SECTIONS = (
    "instructions_and_policy",
    "plan_and_state",
    "facts",
    "recent_turns",
    "lessons_and_exemplars",
    "tool_schemas",
)


class BudgetExceeded(ContextOverflow):
    """A section that can't be shortened by its rule is over its share."""

    def __init__(self, section: str, tokens: int, share: int) -> None:
        super().__init__(f"{section}: about {tokens} tokens, over its share of {share}")
        self.section = section
        self.tokens = tokens
        self.share = share


@dataclass(frozen=True)
class ContextBudget:
    total_input: int
    instructions_and_policy: int
    plan_and_state: int
    facts: int
    recent_turns: int
    lessons_and_exemplars: int
    tool_schemas: int

    @classmethod
    def from_config(
        cls, path: Path = LIMITS_FILE, *, changes: dict[str, int] | None = None
    ) -> ContextBudget:
        cb = yaml.safe_load(path.read_text(encoding="utf-8"))["context_budget"]
        cb = {**cb, **(changes or {})}
        return cls(**{k: int(cb[k]) for k in cls.__dataclass_fields__})

    def share(self, section: str) -> int:
        return int(getattr(self, section))


@dataclass
class PromptInput:
    """What one agent's call is built from. `templates` is the prompt version's `multi` notices
    block; `state` is typed state (plan, verification, approvals) and is never shortened past
    collapsing finished steps; `facts`, `lessons` and `tools` come best first."""

    instructions: str
    templates: dict[str, Any]
    task: str = ""
    state: dict[str, Any] = field(default_factory=dict)
    facts: list[dict[str, Any]] = field(default_factory=list)
    turns: list[dict[str, Any]] = field(default_factory=list)
    lessons: list[str] = field(default_factory=list)
    tools: list[dict[str, Any]] = field(default_factory=list)  # schemas passed as `tools=`
    tool_list: list[str] = field(default_factory=list)  # tools described in text (the planner)
    summary_chars: int = 120
    # The all-tools arm only (decision 152): a call without turns may give the unused recent-turns
    # share to tool schemas, so every visible tool fits; the total stays within total_input.
    tools_use_turns_share: bool = False


class Prompt(list):  # type: ignore[type-arg]
    """The messages, plus the tool schemas kept and each section's estimated tokens."""

    tools: list[dict[str, Any]]
    sections: dict[str, int]


def _fit_prefix(items: list[str], share: int, wrap: Any) -> tuple[list[str], int]:
    """The longest prefix of items whose wrapped text fits the share; and how many were left out."""
    kept: list[str] = []
    for item in items:
        if estimate_tokens(wrap(kept + [item], len(items) - len(kept) - 1)) > share:
            break
        kept.append(item)
    return kept, len(items) - len(kept)


def _fact_line(f: dict[str, Any], t: dict[str, Any]) -> str:
    doc = t["fact_doc"].format(doc_id=f["doc_id"]) if f.get("doc_id") else ""
    return str(t["fact"]).format(id=f["id"], origin=f["origin"], doc=doc, text=f["text"])


def _plan_body(state: dict[str, Any], t: dict[str, Any], collapse: bool) -> str:
    s = json.loads(json.dumps(state, sort_keys=True, default=str))
    plan = s.get("plan")
    if collapse and isinstance(plan, dict) and plan.get("steps"):
        done = [st for st in plan["steps"] if st.get("status") == "done"]
        if done:
            ids = ", ".join(str(st.get("id")) for st in done)
            plan["steps"] = [st for st in plan["steps"] if st.get("status") != "done"]
            plan["finished"] = str(t["collapsed_steps"]).format(n=len(done), ids=ids)
    return json.dumps(s, sort_keys=True, ensure_ascii=False, indent=1)


def build_prompt(role: str, state: PromptInput, budget: ContextBudget) -> Prompt:
    """The messages for one agent's call (`role` is planner, reader, executor or verifier), every
    section within its share and the whole within `total_input`."""
    t = state.templates
    sec = t["sections"]
    sizes: dict[str, int] = {}

    instructions = state.instructions
    sizes["instructions_and_policy"] = estimate_tokens(instructions)
    if sizes["instructions_and_policy"] > budget.instructions_and_policy:
        raise BudgetExceeded(
            "instructions_and_policy",
            sizes["instructions_and_policy"],
            budget.instructions_and_policy,
        )

    def plan_text(collapse: bool) -> str:
        body = _plan_body(state.state, t, collapse)
        if state.task:
            body += "\n" + str(t["task"]).format(task=state.task)
        return str(sec["plan_and_state"]).format(body=body)

    plan = plan_text(False)
    if estimate_tokens(plan) > budget.plan_and_state:
        plan = plan_text(True)
    sizes["plan_and_state"] = estimate_tokens(plan)
    if sizes["plan_and_state"] > budget.plan_and_state:
        raise BudgetExceeded("plan_and_state", sizes["plan_and_state"], budget.plan_and_state)

    def facts_wrap(lines: list[str], left: int) -> str:
        body = "\n".join(lines) if lines else str(t["no_facts"])
        if left > 0:
            body += "\n" + str(t["facts_omitted"]).format(n=left)
        return str(sec["facts"]).format(body=body)

    fact_lines = [_fact_line(f, t) for f in state.facts]

    def facts_block(share: int) -> str:
        kept, left = _fit_prefix(fact_lines, share, facts_wrap)
        return facts_wrap(kept, left)

    facts = facts_block(budget.facts)

    turns = _turns_block(state, budget.recent_turns) if state.turns else ""

    lessons = ""
    if state.lessons:

        def lessons_wrap(items: list[str], left: int) -> str:
            body = "\n".join(items)
            if left > 0:
                body += "\n" + str(t["lessons_omitted"]).format(n=left)
            return str(sec["lessons_and_exemplars"]).format(body=body)

        kept, left = _fit_prefix(state.lessons, budget.lessons_and_exemplars, lessons_wrap)
        lessons = lessons_wrap(kept, left) if kept else ""

    tool_share = budget.tool_schemas
    if state.tools_use_turns_share and not state.turns:
        tool_share += budget.recent_turns
    tools: list[dict[str, Any]] = []
    for schema in state.tools:
        if estimate_tokens(tools + [schema]) > tool_share:
            break
        tools.append(schema)
    if state.tools and not tools:
        raise BudgetExceeded("tool_schemas", estimate_tokens(state.tools[:1]), tool_share)
    tool_text = ""
    if state.tool_list:

        def list_wrap(items: list[str], left: int) -> str:
            return str(sec["tool_list"]).format(body="\n".join(items))

        kept_lines, _ = _fit_prefix(state.tool_list, budget.tool_schemas, list_wrap)
        if not kept_lines:
            raise BudgetExceeded(
                "tool_schemas", estimate_tokens(state.tool_list[:1]), budget.tool_schemas
            )
        tool_text = list_wrap(kept_lines, 0)
    sizes["tool_schemas"] = estimate_tokens(tools) if tools else estimate_tokens(tool_text)

    def assemble(facts_text: str, turns_text: str) -> list[dict[str, Any]]:
        parts = [p for p in (plan, facts_text, turns_text, lessons, tool_text) if p]
        return [
            {"role": "system", "content": instructions},
            {"role": "user", "content": "\n\n".join(parts)},
        ]

    messages = assemble(facts, turns)
    over = estimate_tokens(messages) + (estimate_tokens(tools) if tools else 0) - budget.total_input
    if over > 0:  # the sections' wrapping pushed the whole a little over: shorten facts further
        facts = facts_block(max(budget.facts - over - 8, 0))
        messages = assemble(facts, turns)
        total = estimate_tokens(messages) + (estimate_tokens(tools) if tools else 0)
        if total > budget.total_input:
            raise BudgetExceeded("total_input", total, budget.total_input)
    sizes["facts"] = estimate_tokens(facts)
    sizes["recent_turns"] = estimate_tokens(turns) if turns else 0
    sizes["lessons_and_exemplars"] = estimate_tokens(lessons) if lessons else 0
    out = Prompt(messages)
    out.tools = tools
    out.sections = sizes
    return out


def _turns_block(state: PromptInput, share: int) -> str:
    """The newest turns as they are; older ones shortened to `summary_chars`; the oldest left out
    with a count when even the shortened lines don't fit."""
    t = state.templates
    sec = t["sections"]
    who = t["who"]

    def line(m: dict[str, Any], short: bool) -> str:
        text = str(m.get("content") or "")
        if short and len(text) > state.summary_chars:
            text = text[: state.summary_chars] + str(t["summary_cut"])
        if short:
            text = " ".join(text.split())
        return str(t["turn"]).format(who=who.get(m.get("role"), m.get("role")), text=text)

    def wrap(full: list[str], short: list[str], left: int) -> str:
        parts: list[str] = []
        if left > 0:
            parts.append(str(t["turns_omitted"]).format(n=left))
        if short:
            parts.append(str(t["turns_summary"]))
            parts += short
        parts += full
        return str(sec["recent_turns"]).format(body="\n".join(parts))

    turns = state.turns
    n = len(turns)
    full: list[str] = []
    split = n  # turns[split:] are shown in full
    for i in range(n - 1, -1, -1):
        candidate = [line(turns[i], False)] + full
        if estimate_tokens(wrap(candidate, [], i)) > share:
            break
        full, split = candidate, i
    short: list[str] = []
    start = split  # turns[start:split] are shown shortened
    for i in range(split - 1, -1, -1):
        candidate = [line(turns[i], True)] + short
        if estimate_tokens(wrap(full, candidate, i)) > share:
            break
        short, start = candidate, i
    if not full and not short:
        raise BudgetExceeded("recent_turns", estimate_tokens(line(turns[-1], True)), share)
    return wrap(full, short, start)


def select_tools(step: Any, catalogue: dict[str, Any]) -> list[Any]:
    """The catalogue entries a plan step may use: the agent-side tools it names, in its order.
    `search_policy` is Teller's name for the benchmark's `KB_search`. Hidden tools are included
    (the executor shows them directly and its calls are wrapped in code)."""
    out: list[Any] = []
    for name in getattr(step, "tools", None) or []:
        key = "KB_search" if name == "search_policy" else str(name)
        spec = catalogue.get(key)
        if spec is not None and spec.side == "agent" and spec not in out:
            out.append(spec)
    return out
