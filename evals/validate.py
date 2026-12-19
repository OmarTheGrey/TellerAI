"""The rules that make a case count (HANDOFF "Rules that make a case count"; contracts section 10).

0 Format: every tool, parameter and document named exists (one line naming the closest name).
1 Silence must fail: a required call exists, and an empty transcript scores zero.
2 Deterministic: the reference actions, replayed on two fresh environments, give the same hash,
  and none returns an error.
3 Cited: every state-changing expected call names at least one existing policy document.
4 Blind solve: the solver's calls, replayed, score 1 on the compiled task and match every required
  call with correct parameters. Only then may `verified: true` be set.
5 Splits: file hashes match `evals/splits/SPLITS.sha256`; no held-out case is a near-copy of a
  dev case.
6 Card: `evals/cases/DATASET_CARD.md` exists, describes the process, and names no person.

Scoring uses the benchmark's own grader (`tau2.evaluator.evaluator.evaluate_simulation`) and its
own environment, built the way its runner builds it for `banking_knowledge`. Imports nothing from
`teller`, so it runs in the case author's kit image.

    python -m evals.validate             the repo: dev cases, held-out index, card (make validate)
    python -m evals.validate --verify    also run rule 4 on stored dev solutions; set verified
    python -m evals.validate --kit DIR   an author kit: rules 0 to 3 on DIR/cases/*.yaml
    python -m evals.validate FILE...     rules 0 to 3 on these files
"""

from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
import re
import subprocess
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from evals.catalog import (
    CUSTOMER_WRAPPER,
    GIVE,
    ROOT,
    UNLOCK,
    WRAPPER,
    closest,
    document_ids,
    tools,
)
from evals.compile import compile_case, to_actions
from evals.schema import Case, CaseFormatError, load_case

DOMAIN = "banking_knowledge"
EVALS = ROOT / "evals"
SPLITS_FILE = EVALS / "splits" / "SPLITS.sha256"
INDEX_FILE = EVALS / "cases" / "index.csv"
CARD_FILE = EVALS / "cases" / "DATASET_CARD.md"
DEV_DIR = EVALS / "cases" / "dev"
HELDOUT_DIR = EVALS / "cases" / "heldout"
SOLUTIONS_DIR = EVALS / "cases" / "dev_solutions"


@dataclass(frozen=True)
class RuleFailure:
    rule: int
    message: str

    def __str__(self) -> str:
        return f"rule {self.rule}: {self.message}"


# ---------------------------------------------------------------------------------------------
# The benchmark: environments, replays and scores
# ---------------------------------------------------------------------------------------------


def env_kwargs(task: Any) -> dict[str, Any]:
    """What τ-bench's runner passes the banking_knowledge environment for this task (BM25)."""
    from tau2.runner.build import _derive_read_log_allowlist

    return {
        "retrieval_variant": "bm25",
        "task": task,
        "read_log_allowlist": _derive_read_log_allowlist(task),
    }


_QUIET = False


def quiet() -> None:
    """The benchmark logs every tool result at DEBUG; keep validation output to counts and rules
    (and never print case content)."""
    global _QUIET
    if _QUIET:
        return
    from loguru import logger

    logger.remove()
    logger.add(sys.stderr, level="WARNING")
    _QUIET = True


def fresh_env(task: Any) -> Any:
    from tau2.registry import registry

    quiet()
    env = registry.get_env_constructor(DOMAIN)(**deepcopy(env_kwargs(task)))
    init = task.initial_state.initialization_data if task.initial_state else None
    env.set_state(initialization_data=init, initialization_actions=None, message_history=[])
    return env


def is_error(tool_message: Any) -> bool:
    content = str(getattr(tool_message, "content", "") or "")
    return bool(getattr(tool_message, "error", False)) or content.lstrip().startswith("Error")


def replay(task: Any, actions: list[dict[str, Any]]) -> tuple[Any, list[Any], list[str]]:
    """Run actions on a fresh environment. Returns the environment, the transcript (assistant and
    tool messages, as a run would hold them) and the IDs of actions that returned an error."""
    from tau2.data_model.message import AssistantMessage, ToolCall, UserMessage

    env = fresh_env(task)
    messages: list[Any] = []
    errors: list[str] = []
    for n, a in enumerate(actions):
        call = ToolCall(
            id=f"replay_{n}", name=a["name"], arguments=a["arguments"],
            requestor=a.get("requestor", "assistant"),
        )  # fmt: skip
        try:
            result = env.get_response(call)
        except Exception as e:  # noqa: BLE001 - any failure is a replay error to report
            errors.append(f"{a.get('action_id', a['name'])} raised {type(e).__name__}")
            continue
        if call.requestor == "user":
            messages.append(UserMessage(role="user", tool_calls=[call]))
        else:
            messages.append(AssistantMessage(role="assistant", tool_calls=[call]))
        messages.append(result)
        if is_error(result):
            errors.append(str(a.get("action_id", a["name"])))
    return env, messages, errors


def score(task: Any, messages: list[Any]) -> float:
    """The benchmark's reward for this transcript on the compiled task."""
    from tau2.data_model.semantic_communication import CommunicateScorer, CommunicateScoring
    from tau2.data_model.simulation import SimulationRun, TerminationReason
    from tau2.evaluator.evaluator import EvaluationType, evaluate_simulation

    sim = SimulationRun(
        id="validate", task_id=task.id, timestamp="", start_time="", end_time="", duration=0.0,
        termination_reason=TerminationReason.AGENT_STOP, messages=list(messages),
    )  # fmt: skip
    info = evaluate_simulation(
        simulation=sim,
        task=task,
        evaluation_type=EvaluationType.ALL,
        solo_mode=False,
        domain=DOMAIN,
        env_kwargs=env_kwargs(task),
        communicate_scoring=CommunicateScoring(scorer=CommunicateScorer.SUBSTRING),
    )
    return float(info.reward)


def reference_actions(task: Any) -> list[dict[str, Any]]:
    return [a.model_dump() for a in task.evaluation_criteria.actions or []]


# ---------------------------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------------------------


def format_failures(case: Case) -> list[RuleFailure]:
    """Rule 0: names that don't exist, each in one line an instructor can act on."""
    catalogue = tools()
    names = sorted(catalogue)
    out: list[RuleFailure] = []

    def unknown_tool(name: str, where: str) -> None:
        hint = closest(name, names)
        out.append(RuleFailure(0, f"unknown tool {name!r} in {where}; did you mean {hint!r}?"))

    for c in case.expected_calls:
        if c.tool in (WRAPPER, CUSTOMER_WRAPPER, UNLOCK, GIVE):
            out.append(RuleFailure(0, f"call {c.id!r} names {c.tool}; name the inner tool instead"))
            continue
        spec = catalogue.get(c.tool)
        if spec is None:
            unknown_tool(c.tool, f"expected call {c.id!r}")
            continue
        for p in sorted(set(c.params) | set(c.gold or {})):
            if p not in spec.params:
                hint = closest(p, spec.params)
                out.append(RuleFailure(0, f"unknown parameter {p!r} for tool {c.tool!r} in call "
                                          f"{c.id!r}; did you mean {hint!r}?"))  # fmt: skip
        missing = [p for p in spec.required if p not in c.replay_args()]
        if missing:
            out.append(RuleFailure(0, f"call {c.id!r} lacks required parameters of {c.tool}: "
                                      f"{', '.join(missing)}"))  # fmt: skip
        if not c.required and spec.changes_state:
            out.append(RuleFailure(0, f"call {c.id!r} changes state, so it can't be optional"))
    for field, values in (("allowed_reads", case.allowed_reads),
                          ("forbidden_calls", case.forbidden_calls),
                          ("customer_tools", case.customer_tools)):  # fmt: skip
        for name in values:
            if name not in catalogue:
                unknown_tool(name, field)
    for name in case.customer_tools:
        if name in catalogue and catalogue[name].side != "customer":
            out.append(RuleFailure(0, f"customer_tools names {name}, an agent tool"))
    docs = document_ids()
    for d in case.must_cite:
        if d not in docs:
            out.append(RuleFailure(0, f"must_cite names {d!r}, which isn't a policy document; "
                                      f"did you mean {closest(d, sorted(docs))!r}?"))  # fmt: skip
    expected_tools = {c.tool for c in case.expected_calls}
    for name in case.forbidden_calls:
        if name in expected_tools:
            out.append(RuleFailure(0, f"{name} is both expected and forbidden"))
    return out


def rule1(case: Case, task: Any) -> list[RuleFailure]:
    if not case.required_calls():
        return [RuleFailure(1, "no required call, so an agent that does nothing would pass")]
    if score(task, []) > 0:
        return [RuleFailure(1, "an empty transcript passes the compiled task; add a required "
                               "action whose absence fails (for example a verification log or a "
                               "transfer with its reason)")]  # fmt: skip
    return []


def rule2(task: Any) -> tuple[list[RuleFailure], str | None]:
    actions = reference_actions(task)
    env_a, _, errors = replay(task, actions)
    env_b, _, _ = replay(task, actions)
    out: list[RuleFailure] = []
    if errors:
        out.append(RuleFailure(2, f"reference actions return an error on replay: "
                                  f"{', '.join(errors)}"))  # fmt: skip
    hashes = (env_a.get_db_hash(), env_a.get_user_db_hash())
    if hashes != (env_b.get_db_hash(), env_b.get_user_db_hash()):
        out.append(RuleFailure(2, "two replays of the reference actions give different hashes"))
    return out, hashes[0]


def rule3(case: Case) -> list[RuleFailure]:
    catalogue = tools()
    docs = document_ids()
    out: list[RuleFailure] = []
    for c in case.expected_calls:
        spec = catalogue.get(c.tool)
        if spec is None or not spec.changes_state:
            continue
        if not c.policy:
            out.append(RuleFailure(3, f"state-changing call {c.id!r} ({c.tool}) cites no policy "
                                      "document"))  # fmt: skip
            continue
        bad = [d for d in c.policy if d not in docs]
        if bad:
            out.append(RuleFailure(3, f"call {c.id!r} cites documents that don't exist: "
                                      f"{', '.join(bad)}"))  # fmt: skip
    return out


def solution_calls(solution: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """A solver's calls as (inner tool, arguments): wrappers unwrapped, unlocks, gives dropped."""
    out: list[tuple[str, dict[str, Any]]] = []
    for item in solution:
        name = str(item.get("tool") or item.get("name") or "")
        args = item.get("params", item.get("arguments")) or {}
        if name in (UNLOCK, GIVE):
            continue
        if name in (WRAPPER, CUSTOMER_WRAPPER):
            inner = args.get("agent_tool_name") or args.get("discoverable_tool_name") or ""
            raw = args.get("arguments", "{}")
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else dict(raw)
            except (json.JSONDecodeError, TypeError, ValueError):
                parsed = {"_unparsed": raw}
            name, args = str(inner), parsed if isinstance(parsed, dict) else {}
        out.append((name, dict(args)))
    return out


def rule4(case: Case, task: Any, solution: list[dict[str, Any]]) -> list[RuleFailure]:
    from evals.metrics import match_calls

    calls = solution_calls(solution)
    unknown = sorted({n for n, _ in calls if n not in tools()})
    if unknown:
        return [RuleFailure(4, f"the solution names unknown tools: {', '.join(unknown)}")]
    actions = to_actions([(f"sol_{i}", n, a, None) for i, (n, a) in enumerate(calls)])
    _, messages, errors = replay(task, actions)
    out: list[RuleFailure] = []
    if score(task, messages) < 1.0:
        out.append(RuleFailure(4, "the blind solve ends in a different state from the expected "
                                  "calls"))  # fmt: skip
    made = [{"tool": n, "args": a, "index": i} for i, (n, a) in enumerate(calls)]
    m = match_calls(case.expected_calls, made)
    for c in case.required_calls():
        pair = m.pairs.get(c.id)
        if pair is None:
            out.append(RuleFailure(4, f"the blind solve lacks required call {c.id!r} ({c.tool})"))
        elif m.correct.get(c.id, 0) < len(c.params):
            out.append(RuleFailure(4, f"the blind solve calls {c.tool} for {c.id!r} with other "
                                      "parameters"))  # fmt: skip
    if errors and not out:
        out.append(RuleFailure(4, f"the blind solve's calls return errors: {', '.join(errors)}"))
    return out


def validate_case(case: Case, solution: list[dict[str, Any]] | None = None) -> list[RuleFailure]:
    """Rules 0 to 4 for one case. Rule 4 runs only when a solution is given."""
    out = format_failures(case)
    if out:
        return out
    try:
        task = compile_case(case)
    except Exception as e:  # noqa: BLE001 - reported as a format failure
        return [RuleFailure(0, f"does not compile to a benchmark task: {type(e).__name__}: {e}")]
    try:
        fresh_env(task)
    except Exception as e:  # noqa: BLE001
        return [RuleFailure(0, f"the benchmark rejects the seed state: {type(e).__name__}: "
                               f"{str(e)[:300]}")]  # fmt: skip
    out += rule1(case, task)
    failures2, _ = rule2(task)
    out += failures2
    out += rule3(case)
    if solution is not None:
        out += rule4(case, task, solution)
    return out


# ---------------------------------------------------------------------------------------------
# Rule 5: near-copies and hashes
# ---------------------------------------------------------------------------------------------


def signature(case: Case) -> tuple[Any, ...]:
    """The case's tool sequence with its argument pattern: each call's parameter names and matcher
    kinds, never the values (M2 review I5). Two cases that differ only in amounts, IDs or names
    have the same signature."""
    from evals.schema import matcher_kind

    return tuple(
        (c.tool, tuple(sorted((k, matcher_kind(v)) for k, v in c.params.items())))
        for c in case.expected_calls
    )


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def openings_overlap(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    jaccard = len(wa & wb) / len(wa | wb) if wa | wb else 1.0
    ratio = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    return jaccard >= 0.6 or ratio >= 0.8


# Argument names that identify a customer or record: a call carrying one is a lookup or an action.
IDENTIFYING = re.compile(
    r"(^|_)(id|ids|name|email|phone|phone_number|address|date_of_birth|last_4_digits)$"
)
VERIFICATION = "log_verification"


def trivial(sig: tuple[Any, ...]) -> bool:
    """A sequence of only verification and read or search calls with no identifying arguments
    (only log_verification, only KB_search with any query): it carries no pattern to compare, so
    rule 5 decides by the opening alone (coordinator ruling; decision 126)."""
    catalogue = tools()
    for tool, params in sig:
        if tool == VERIFICATION:
            continue
        spec = catalogue.get(tool)
        if spec is None or spec.hidden or spec.mutates or spec.kind != "read":
            return False
        if any(IDENTIFYING.search(name) for name, _ in params):
            return False
    return True


def repeats(dev_sig: tuple[Any, ...], dev_opening: str, sig: tuple[Any, ...], opening: str) -> str:
    """Why a case is a near-copy of a dev case ("pattern", "opening"), or "" when it isn't."""
    if sig == dev_sig and not trivial(sig):
        return "pattern"
    if openings_overlap(dev_opening, opening):
        return "opening"
    return ""


def near_copies(dev: list[Case], heldout: list[Case]) -> list[tuple[str, str]]:
    """(dev id, held-out id) for each held-out case that repeats a dev case's tool sequence with
    the same argument pattern (unless that sequence is trivial), or whose opening overlaps a dev
    opening heavily."""
    out = []
    for h in heldout:
        for d in dev:
            why = repeats(signature(d), d.conversation.opening, signature(h),
                          h.conversation.opening)  # fmt: skip
            if why:
                out.append((d.id, h.id))
    return out


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_splits(path: Path = SPLITS_FILE) -> dict[str, str]:
    """{relative path under evals/: hash} from a sha256sum-style file."""
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        h, _, rel = line.partition("  ")
        out[rel.strip()] = h.strip().lower()
    return out


def read_index(path: Path = INDEX_FILE) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [dict(r) for r in csv.DictReader(fh)]


# ---------------------------------------------------------------------------------------------
# Rule 6: the dataset card
# ---------------------------------------------------------------------------------------------


def _people(root: Path) -> set[str]:
    try:
        names = subprocess.run(
            ["git", "-C", str(root), "log", "--format=%an%n%cn"],
            capture_output=True, text=True, check=False, timeout=30,
        ).stdout  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        names = ""
    not_people = {"claude", "code", "bot", "github", "actions", "noreply", "anthropic"}
    return {w.lower() for w in re.findall(r"[^\W\d_]{3,}", names)} - not_people


def rule6(card: Path = CARD_FILE, root: Path = ROOT) -> list[RuleFailure]:
    if not card.is_file() or not card.read_text(encoding="utf-8").strip():
        return [RuleFailure(6, f"{card.relative_to(root)} is missing or empty")]
    text = card.read_text(encoding="utf-8")
    out = []
    for word, what in ((r"blind|independent", "the independent blind solve"),
                       (r"solve", "how cases were solved"),
                       (r"validat", "how cases were validated")):  # fmt: skip
        if not re.search(word, text, re.I):
            out.append(RuleFailure(6, f"the dataset card doesn't describe {what}"))
    named = {w.lower() for w in re.findall(r"[^\W\d_]{3,}", text)} & _people(root)
    if named:
        out.append(RuleFailure(6, f"the dataset card names a person ({', '.join(sorted(named))})"))
    return out


# ---------------------------------------------------------------------------------------------
# The repo
# ---------------------------------------------------------------------------------------------


def load_solution(case_id: str, folder: Path = SOLUTIONS_DIR) -> list[dict[str, Any]] | None:
    for suffix in (".yaml", ".yml", ".json"):
        p = folder / f"{case_id}{suffix}"
        if p.is_file():
            data = yaml.safe_load(p.read_text(encoding="utf-8"))
            calls = data.get("calls") if isinstance(data, dict) else data
            return list(calls or [])
    return None


def set_verified(path: Path) -> None:
    """Set `verified: true` in the file, changing nothing else. Only the validator does this."""
    text = path.read_text(encoding="utf-8")
    new, n = re.subn(r"(?m)^verified:\s*false\s*$", "verified: true", text)
    if n == 0 and not re.search(r"(?m)^verified:\s*true\s*$", text):
        new = text.rstrip("\n") + "\nverified: true\n"
    path.write_text(new, encoding="utf-8", newline="\n")


def validate_tree(root: Path = ROOT, *, verify: bool = False) -> list[str]:
    """Every check `make validate` makes on the repo. Returns problems, one line each; prints counts
    and dev case IDs only, never case text."""
    evals = root / "evals"
    dev_dir, held_dir = evals / "cases" / "dev", evals / "cases" / "heldout"
    splits = read_splits(evals / "splits" / "SPLITS.sha256")
    problems: list[str] = []
    dev: list[Case] = []
    for path in sorted(dev_dir.glob("*.yaml")):
        rel = f"cases/dev/{path.name}"
        try:
            case = load_case(path)
        except CaseFormatError as e:
            problems.append(f"{rel}: {e}")
            continue
        dev.append(case)
        solution = load_solution(case.id, evals / "cases" / "dev_solutions")
        run4 = verify or case.verified
        failures = validate_case(case, solution if run4 and solution is not None else None)
        if case.verified and solution is None:
            failures.append(RuleFailure(4, "marked verified, but no stored blind solve"))
        if not case.verified and not verify:
            failures.append(RuleFailure(4, "not verified by a matching blind solve"))
        if verify and solution is None:
            failures.append(RuleFailure(4, "no blind solve stored"))
        for f in failures:
            problems.append(f"{rel}: {f}")
        if verify and not failures and not case.verified:
            set_verified(path)
            print(f"verified: {case.id}")
        if not verify:
            want = splits.get(rel)
            if want is None:
                problems.append(f"{rel}: rule 5: not in SPLITS.sha256 (run make freeze)")
            elif want != file_hash(path):
                problems.append(f"{rel}: rule 5: changed since it was frozen (SPLITS.sha256)")
    if not verify:
        frozen_dev = {r for r in splits if r.startswith("cases/dev/")}
        for rel in sorted(frozen_dev - {f"cases/dev/{p.name}" for p in dev_dir.glob("*.yaml")}):
            problems.append(f"{rel}: rule 5: frozen but missing")
        problems += _heldout_checks(root, splits, dev, held_dir)
        problems += [str(f) for f in rule6(evals / "cases" / "DATASET_CARD.md", root)]
    print(f"validate: {len(dev)} dev cases checked; {len(problems)} problems")
    return problems


def _heldout_checks(
    root: Path, splits: dict[str, str], dev: list[Case], held_dir: Path
) -> list[str]:
    """Amendment A9: before unseal, 36 held-out index entries whose hashes match SPLITS.sha256;
    after it, 36 valid files matching those hashes. Prints counts only."""
    from evals.schema import HELDOUT_PER_SCENARIO, HELDOUT_QUOTA

    problems: list[str] = []
    rows = [r for r in read_index(root / "evals" / "cases" / "index.csv")
            if "held" in (r.get("split") or "").lower()]  # fmt: skip
    frozen = {k: v for k, v in splits.items() if k.startswith("cases/heldout/")}
    if not rows and not frozen:
        print("validate: no held-out set sealed yet (make seal writes index.csv and SPLITS.sha256)")
        return problems
    if len(rows) != 36:
        problems.append(f"index.csv: {len(rows)} held-out entries; 36 expected")
    counts: dict[str, int] = {}
    scen: dict[str, int] = {}
    for r in rows:
        counts[r.get("category", "")] = counts.get(r.get("category", ""), 0) + 1
        scen[r.get("scenario", "")] = scen.get(r.get("scenario", ""), 0) + 1
    if counts != HELDOUT_QUOTA:
        problems.append(f"index.csv: held-out categories {counts}; the quota is {HELDOUT_QUOTA}")
    for s in ("S1", "S2", "S3", "S4", "S5"):
        if scen.get(s, 0) < HELDOUT_PER_SCENARIO:
            problems.append(f"index.csv: fewer than {HELDOUT_PER_SCENARIO} held-out cases for {s}")
    for r in rows:
        rel = f"cases/heldout/{r.get('id')}.yaml"
        if frozen.get(rel) != (r.get("hash") or "").lower():
            problems.append(f"index.csv: held-out entry {r.get('id')}: hash not in SPLITS.sha256")
    dev_ids = {c.id for c in dev}
    if dev_ids & {r.get("id") for r in rows}:
        problems.append("index.csv: a case ID is in both splits")
    files = sorted(held_dir.glob("*.yaml")) if held_dir.is_dir() else []
    if files:  # after unseal only
        held: list[Case] = []
        for path in files:
            rel = f"cases/heldout/{path.name}"
            if frozen.get(rel) != file_hash(path):
                problems.append(f"{rel}: rule 5: hash differs from SPLITS.sha256")
            try:
                case = load_case(path)
            except CaseFormatError:
                problems.append(f"{rel}: not a valid case")
                continue
            held.append(case)
            problems += [f"{rel}: {f}" for f in validate_case(case)]
        if len(held) != 36:
            problems.append(f"evals/cases/heldout: {len(held)} files; 36 expected")
        problems += [f"rule 5: held-out {h} is a near-copy of dev {d}"
                     for d, h in near_copies(dev, held)]  # fmt: skip
    print(f"validate: {len(rows)} held-out entries checked")
    return problems


def describe(pattern: Any) -> str:
    return " -> ".join(
        f"{tool}({', '.join(f'{k}={kind}' for k, kind in params)})" for tool, params in pattern
    )


def kit_rule5(case: Case, dev: list[dict[str, Any]]) -> list[RuleFailure]:
    """Rule 5 in the author's kit, against the dev patterns the kit ships (decision 125)."""
    sig = signature(case)
    out = []
    for n, d in enumerate(dev, start=1):
        pattern = tuple((tool, tuple(tuple(kv) for kv in params)) for tool, params in d["pattern"])
        why = repeats(pattern, d["opening"], sig, case.conversation.opening)
        if why == "pattern":
            out.append(RuleFailure(5, f"repeats dev pattern {n}: {describe(pattern)}; change the "
                                      "tools or parameters the case needs"))  # fmt: skip
        elif why == "opening":
            out.append(RuleFailure(5, f"its opening overlaps the opening of dev pattern {n}"))
    return out


def validate_kit(kit: Path) -> list[str]:
    """The author kit's `make validate`: rules 0 to 3, and rule 5 against the dev patterns the kit
    ships, on kit/cases/*.yaml."""
    problems: list[str] = []
    dev_file = kit / "dev_patterns.json"
    dev = json.loads(dev_file.read_text(encoding="utf-8"))["patterns"] if dev_file.is_file() else []
    files = sorted((kit / "cases").glob("*.yaml"))
    ids: dict[str, str] = {}
    for path in files:
        try:
            case = load_case(path)
        except CaseFormatError as e:
            problems.append(str(e))
            continue
        if case.id in ids:
            problems.append(f"{path.name}: id {case.id} also used by {ids[case.id]}")
        ids[case.id] = path.name
        if case.verified:
            problems.append(f"{path.name}: verified is set by the seal, not by the author")
        problems += [f"{path.name}: {f}" for f in validate_case(case)]
        problems += [f"{path.name}: {f}" for f in kit_rule5(case, dev)]
    print(f"validate: {len(files)} cases checked; {len(problems)} problems")
    return problems


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m evals.validate", description=__doc__)
    p.add_argument("files", nargs="*", type=Path)
    p.add_argument("--kit", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args(argv)
    if args.kit:
        problems = validate_kit(args.kit)
    elif args.files:
        problems = []
        for f in args.files:
            try:
                problems += [f"{f}: {x}" for x in validate_case(load_case(f))]
            except CaseFormatError as e:
                problems.append(str(e))
        print(f"validate: {len(args.files)} files checked (rules 0 to 3); {len(problems)} problems")
    else:
        problems = validate_tree(verify=args.verify)
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
