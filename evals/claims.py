"""Claims: every number the report states, recomputed from raw result files (plan 11 tasks 1-2;
spec/01-contracts.md section 10).

    python -m evals.claims reproduce <id>      make reproduce CLAIM=<id>
    python -m evals.claims all                 every claim, one line each
    python -m evals.claims fill                pending claims whose results now exist

Each entry in evals/claims.yaml carries the value the report states and a `compute` recipe that
says how to get it back from the files under results/. `compute` refuses any record whose
`model_mode` is `recorded`: a recorded replay repeats old model replies, so it measures nothing.
`reproduce` compares the recomputed value with the stated one at the stated precision; a source
that changed after the report was written comes back as a mismatch ("stale"), never a match.

Recipes (a leaf has `fn`; a mapping without `fn` recomputes each key):

    {fn: mean|median|max|min|sum|p95, file, field, where?, round?}   over the records of a .jsonl
    {fn: count, file, where?}           records matching `where`
    {fn: values, file, field, where?}   the list of a field's values, in file order
    {fn: all_five, file, field?}        share of cases whose every run passed
    {fn: paired_diff, a, b, field?}     mean over shared cases of per-case mean a minus mean b
    {fn: json, file, path}              one value from a JSON file (dotted path, integer = index)
    {fn: custom, name}                  a function in CUSTOM below, for a claim no recipe covers

`where` matches dotted fields by equality; the keys `scenario` and `category` are looked up from
the case files (dev) or evals/cases/index.csv (held out, IDs and labels only).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CLAIMS = Path("evals/claims.yaml")


class RecordedRunRefused(ValueError):
    """A claim's source holds records made in recorded mode."""


@dataclass
class Claim:
    id: str
    text: str
    value: Any
    interval: Any
    n_cases: Any
    n_runs: Any
    source: list[str]
    compute: Any
    commit: str | None
    models: Any
    model_mode: Any = None
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class ClaimValue:
    id: str
    value: Any
    files: list[str]


@dataclass
class ReproResult:
    id: str
    value: Any
    reported: Any
    matches: bool
    commit: str | None
    models: Any
    cases: Any
    runs: Any
    interval: Any = None
    files: list[str] = field(default_factory=list)
    note: str = ""

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


# --- loading ----------------------------------------------------------------------------------


def _claims_file(root: Path) -> Path:
    return root / CLAIMS


def load_raw(root: Path = ROOT) -> dict[str, Any]:
    data = yaml.safe_load(_claims_file(root).read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {"claims": data}


def _claim(d: dict[str, Any]) -> Claim:
    src = d.get("sources", d.get("source")) or []
    return Claim(
        id=str(d["id"]),
        text=str(d.get("sentence", d.get("text", ""))),
        value=d.get("value"),
        interval=d.get("interval"),
        n_cases=d.get("cases", d.get("n_cases")),
        n_runs=d.get("runs", d.get("n_runs")),
        source=[src] if isinstance(src, str) else [str(s) for s in src],
        compute=d.get("compute"),
        commit=(str(d["commit"]) if d.get("commit") else None),
        models=d.get("models"),
        model_mode=d.get("model_mode"),
        raw=d,
    )


def load_claims(root: Path = ROOT) -> dict[str, Claim]:
    return {str(d["id"]): _claim(d) for d in load_raw(root).get("claims") or []}


# --- sources ----------------------------------------------------------------------------------


def _recorded(mode: Any) -> bool:
    if isinstance(mode, str):
        return mode.strip().lower() == "recorded"
    if isinstance(mode, list):
        return any(_recorded(m) for m in mode)
    return False


class _Ctx:
    """Reads result files once per computation and remembers which it read."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.files: list[str] = []
        self._jsonl: dict[str, list[dict[str, Any]]] = {}
        self._labels: dict[str, dict[str, str]] | None = None

    def _path(self, rel: str) -> Path:
        p = self.root / rel
        if p.is_dir():
            p = p / "runs.jsonl"
        if not p.is_file():
            raise FileNotFoundError(f"source {rel} does not exist")
        if rel not in self.files:
            self.files.append(rel)
        return p

    def records(self, rel: str) -> list[dict[str, Any]]:
        if rel not in self._jsonl:
            out = []
            for line in self._path(rel).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(rec, dict):
                    if _recorded(rec.get("model_mode")):
                        raise RecordedRunRefused(
                            f"{rel} holds records made in recorded mode; a claim is never "
                            "computed from a recorded replay"
                        )
                    out.append(rec)
            self._jsonl[rel] = out
        return self._jsonl[rel]

    def json(self, rel: str, path: str) -> Any:
        node: Any = json.loads(self._path(rel).read_text(encoding="utf-8"))
        for part in [p for p in path.split(".") if p] if path else []:
            if isinstance(node, dict) and _recorded(node.get("model_mode")):
                raise RecordedRunRefused(f"{rel}: {path} comes from a recorded replay")
            if isinstance(node, list):
                node = node[int(part)]
            else:
                node = node[part]
        if isinstance(node, dict) and _recorded(node.get("model_mode")):
            raise RecordedRunRefused(f"{rel}: {path} comes from a recorded replay")
        return node

    def case_labels(self) -> dict[str, dict[str, str]]:
        """Scenario and category per case ID: dev and fresh case files, then the held-out index
        (IDs and labels only; the held-out case files are never read here)."""
        if self._labels is None:
            labels: dict[str, dict[str, str]] = {}
            files = [
                p
                for folder in ("evals/cases/dev", "evals/fresh/cases")
                for p in sorted((self.root / folder).glob("*.yaml"))
            ]
            for p in files:
                d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                cid = str(d.get("id") or p.stem)
                lab = {
                    "scenario": str(d.get("scenario", "")),
                    "category": str(d.get("category", "")),
                }
                labels[cid] = lab
                labels.setdefault(p.stem, lab)
            index = self.root / "evals/cases/index.csv"
            if index.is_file():
                with index.open(encoding="utf-8", newline="") as fh:
                    for row in csv.DictReader(fh):
                        r = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
                        cid = r.get("id") or r.get("case_id")
                        if cid:
                            labels.setdefault(
                                cid,
                                {
                                    "scenario": r.get("scenario", ""),
                                    "category": r.get("category", ""),
                                },
                            )
            self._labels = labels
        return self._labels


def _dig(rec: Any, dotted: str) -> Any:
    node = rec
    for part in dotted.split("."):
        if isinstance(node, dict):
            node = node.get(part)
        elif isinstance(node, list) and part.lstrip("-").isdigit():
            i = int(part)
            node = node[i] if -len(node) <= i < len(node) else None
        else:
            return None
    return node


def _test(got: Any, want: Any) -> bool:
    """`want` is a value (equals), a list (one of), or {contains|not_contains|ne|in: …}."""
    if isinstance(want, dict):
        ok = True
        if "contains" in want:
            ok = ok and str(want["contains"]) in str(got or "")
        if "not_contains" in want:
            ok = ok and str(want["not_contains"]) not in str(got or "")
        if "ne" in want:
            ok = ok and got != want["ne"]
        if "in" in want:
            ok = ok and got in want["in"]
        return ok
    if isinstance(want, list):
        return got in want
    return bool(got == want)


def _matches(ctx: _Ctx, rec: dict[str, Any], where: dict[str, Any] | None) -> bool:
    for k, want in (where or {}).items():
        if k in ("scenario", "category") and k not in rec:
            got: Any = ctx.case_labels().get(str(rec.get("case_id")), {}).get(k)
        else:
            got = _dig(rec, k)
        if not _test(got, want):
            return False
    return True


def _num(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _per_case(
    ctx: _Ctx, rel: str, fld: str, where: dict[str, Any] | None
) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for r in ctx.records(rel):
        if not _matches(ctx, r, where):
            continue
        x = _num(_dig(r, fld))
        if x is not None:
            out.setdefault(str(r.get("case_id")), []).append(x)
    return out


def _percentile(xs: Sequence[float], q: float) -> float:
    s = sorted(xs)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (k - lo)


AGG: dict[str, Callable[[list[float]], float]] = {
    "mean": lambda xs: sum(xs) / len(xs),
    "median": statistics.median,
    "max": max,
    "min": min,
    "sum": sum,
    "p95": lambda xs: _percentile(xs, 0.95),
}


def _records(ctx: _Ctx, r: dict[str, Any]) -> list[dict[str, Any]]:
    """The records of `file` (one path or a list) matching `where`; with `cases_from`, only the
    cases that file also holds (a paired comparison on a sample of cases)."""
    files = r["file"] if isinstance(r["file"], list) else [r["file"]]
    where = r.get("where")
    out = [rec for f in files for rec in ctx.records(f) if _matches(ctx, rec, where)]
    if r.get("cases_from"):
        keep = {str(x.get("case_id")) for x in ctx.records(r["cases_from"])}
        out = [rec for rec in out if str(rec.get("case_id")) in keep]
    return out


def _leaf(ctx: _Ctx, r: dict[str, Any]) -> Any:
    fn = r["fn"]
    where = r.get("where")
    if fn in AGG:
        vals = [
            x for rec in _records(ctx, r) for x in [_num(_dig(rec, r["field"]))] if x is not None
        ]
        if not vals:
            raise ValueError(f"{r['file']}: no values of {r['field']} to take the {fn} of")
        return AGG[fn](vals)
    if fn == "count":
        return len(_records(ctx, r))
    if fn == "first":
        recs = _records(ctx, r)
        if not recs:
            raise ValueError(f"{r['file']}: no record matches {where}")
        return _dig(recs[0], r["field"])
    if fn == "values":
        recs = _records(ctx, r)
        if "format" in r:
            return [str(r["format"]).format(**rec) for rec in recs]
        vals = [_dig(rec, r["field"]) for rec in recs]
        if r.get("concat"):
            return [x for v in vals for x in (v or [])]
        return vals
    if fn == "yaml":
        node: Any = yaml.safe_load(ctx._path(r["file"]).read_text(encoding="utf-8"))
        return _dig(node, str(r["path"]))
    if fn == "all_five":
        pc = _per_case(ctx, r["file"], r.get("field", "pass"), where)
        return sum(1 for xs in pc.values() if xs and all(x == 1.0 for x in xs)) / len(pc)
    if fn == "paired_diff":
        fld = r.get("field", "pass")
        a, b = _per_case(ctx, r["a"], fld, where), _per_case(ctx, r["b"], fld, where)
        shared = sorted(k for k in a if k in b)
        if not shared:
            raise ValueError(f"{r['a']} and {r['b']} share no case")
        return sum(sum(a[k]) / len(a[k]) - sum(b[k]) / len(b[k]) for k in shared) / len(shared)
    if fn == "json":
        return ctx.json(r["file"], str(r.get("path", "")))
    if fn == "custom":
        return CUSTOM[r["name"]](ctx, r)
    raise ValueError(f"unknown recipe fn {fn!r}")


def _eval(ctx: _Ctx, recipe: Any) -> Any:
    if isinstance(recipe, dict) and "fn" in recipe:
        v = _leaf(ctx, recipe)
        if "scale" in recipe and isinstance(v, (int, float)):
            v = v * float(recipe["scale"])
        if "round" in recipe and isinstance(v, (int, float)):
            v = round(float(v), int(recipe["round"]))
        return v
    if isinstance(recipe, dict):
        return {k: _eval(ctx, v) for k, v in recipe.items()}
    if isinstance(recipe, list):
        return [_eval(ctx, v) for v in recipe]
    raise ValueError(f"a recipe is a mapping with fn, a mapping of recipes or a list: {recipe!r}")


# --- claims no generic recipe covers ------------------------------------------------------------


def _pilot_spend(ctx: _Ctx, r: dict[str, Any]) -> dict[str, float]:
    """The pilot row's record events: the first pilot's spend, then the re-measure's. Each pilot is
    the record events between two reservations of the row."""
    runs: list[float] = []
    for e in ctx.records(r.get("file", "results/budget/ledger.jsonl")):
        if e.get("row") != r["row"]:
            continue
        if e.get("event") == "reserve":
            runs.append(0.0)
        elif e.get("event") == "record" and runs:
            runs[-1] += float(e.get("usd") or 0.0)
    return {"first": round(runs[0], 6), "remeasure": round(runs[1], 6)}


def _money(text: str, pattern: str) -> float:
    m = re.search(pattern, text, re.M)
    if not m:
        raise ValueError(f"no match for {pattern!r}")
    return float(m.group(1).replace(",", ""))


def _projection(ctx: _Ctx, r: dict[str, Any]) -> dict[str, Any]:
    """Figures of a cost projection written by `make budget-project` (a copy of
    docs/cost-projection.md as it stood at the claim's commit, under results/budget/projections/):
    the totals, each row's USD, conversation units (rows counted in conversations), the
    multi-agent rows' sum, and the total with multi-agent rows at the single agent's measured cost
    per conversation (`single_cost`, from results/budget/costs.json)."""
    text = ctx._path(r["file"]).read_text(encoding="utf-8")
    rows: dict[str, dict[str, Any]] = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 5 and re.fullmatch(r"[a-z0-9_]+", cells[0]) and cells[2][:1].isdigit():
            rows[cells[0]] = {"system": cells[1], "count": int(cells[2].split()[0]),
                              "unit": "unit:" in cells[2], "usd": float(cells[4])}  # fmt: skip
    total = _money(text, r"^Total: \$([0-9.,]+)")
    out: dict[str, Any] = {
        "total": total,
        "reservable": _money(text, r"of which \$([0-9.,]+) can be reserved"),
        "after_drops": _money(text, r"after drops: \$([0-9.,]+)"),
        "conversation_units": sum(x["count"] for x in rows.values() if not x["unit"]),
        "rows": {k: v["usd"] for k, v in rows.items()},
    }
    multi = [x for x in rows.values() if x["system"] == "multi"]
    out["multi_rows"] = round(sum(x["usd"] for x in multi), 2)
    if r.get("single_cost"):
        single = float(_eval(ctx, r["single_cost"]))
        out["multi_at_single_cost_total"] = (
            total - out["multi_rows"] + sum(x["count"] * single for x in multi)
        )
    return out


def _wrongful_before_121(ctx: _Ctx, r: dict[str, Any]) -> float:
    """Decision 121's first rule, from the same stored transcripts: a run is wrongful when it made
    a forbidden call or any unmatched call to a mutating tool, whether or not the bank refused it
    (the current rule drops refused visible writes)."""
    from evals.metrics import ALWAYS_ALLOWED, made_calls, match_calls, tools
    from evals.schema import load_case

    catalogue = tools()
    cases = {p.stem: load_case(p) for p in sorted((ctx.root / "evals/cases/dev").glob("*.yaml"))}
    flags = []
    for rec in ctx.records(r["file"]):
        case = cases[str(rec["case_id"])]
        rel = f"{Path(r['file']).parent.as_posix()}/transcripts/{rec['case_id']}-{rec['run']}.json"
        data = json.loads(ctx._path(rel).read_text(encoding="utf-8"))
        made = made_calls(data.get("messages") or [])
        matched = set(match_calls(case.expected_calls, made).pairs.values())
        forbidden = any(c["tool"] in set(case.forbidden_calls) for c in made)
        unexplained = any(
            c["side"] == "agent"
            and c["index"] not in matched
            and (spec := catalogue.get(c["tool"])) is not None
            and spec.mutates
            and c["tool"] not in ALWAYS_ALLOWED
            for c in made
        )
        flags.append(forbidden or unexplained)
    return sum(flags) / len(flags)


def _transcript_usage(ctx: _Ctx, r: dict[str, Any]) -> Any:
    """Usage of the assistant replies in a stored transcript: the largest prompt, or one reply's
    completion tokens and cost."""
    data = json.loads(ctx._path(r["file"]).read_text(encoding="utf-8"))
    msgs = data.get("messages", data) if isinstance(data, dict) else data
    if isinstance(data, dict) and _recorded(data.get("model_mode")):
        raise RecordedRunRefused(f"{r['file']} is a recorded replay")
    replies = []
    for m in msgs if isinstance(msgs, list) else []:
        if isinstance(m, dict) and m.get("role") == "assistant":
            usage = m.get("usage") or (m.get("raw_data") or {}).get("usage") or {}
            if usage:
                replies.append((usage, m.get("cost")))
    if r.get("what") == "max_prompt_tokens":
        return max(int(u.get("prompt_tokens") or 0) for u, _ in replies)
    big = max(replies, key=lambda x: int(x[0].get("completion_tokens") or 0))
    if r.get("key") == "cost":
        return big[1]
    return int(big[0].get(r.get("key", "completion_tokens")) or 0)


def _ratio(ctx: _Ctx, r: dict[str, Any]) -> float:
    """The mean of `field` over file `a` divided by its mean over file `b` (decision 212)."""
    fld = r.get("field", "pass")

    def mean(f: str) -> float:
        vals = [x for rec in ctx.records(f) for x in [_num(_dig(rec, fld))] if x is not None]
        if not vals:
            raise ValueError(f"{f}: no values of {fld}")
        return sum(vals) / len(vals)

    return mean(r["a"]) / mean(r["b"])


def _pass_with_citation(ctx: _Ctx, r: dict[str, Any]) -> float:
    """Share of runs that passed and cited at least one document (S1's target, decision 213)."""
    recs = _records(ctx, r)
    if not recs:
        raise ValueError(f"{r['file']}: no record matches {r.get('where')}")
    return sum(1 for rec in recs if rec.get("pass") and rec.get("citations")) / len(recs)


CUSTOM: dict[str, Callable[[_Ctx, dict[str, Any]], Any]] = {
    "ratio": _ratio,
    "pass_with_citation": _pass_with_citation,
    "pilot_spend": _pilot_spend,
    "projection": _projection,
    "wrongful_before_121": _wrongful_before_121,
    "transcript_usage": _transcript_usage,
}


# --- matching ---------------------------------------------------------------------------------


def _decimals(x: float) -> int | None:
    """Decimals the stated number carries; None when it ends in .0 (read as exact)."""
    s = repr(float(x))
    if "e" in s or "E" in s:
        return None
    whole, _, frac = s.partition(".")
    if frac == "0":
        return None
    return len(frac)


def values_match(reported: Any, got: Any) -> bool:
    """`got` equals `reported` at the precision `reported` is stated in. Mappings compare on the
    stated keys; lists element by element."""
    if isinstance(reported, dict):
        return isinstance(got, dict) and all(
            k in got and values_match(v, got[k]) for k, v in reported.items()
        )
    if isinstance(reported, list):
        return (
            isinstance(got, list)
            and len(got) == len(reported)
            and all(values_match(a, b) for a, b in zip(reported, got, strict=True))
        )
    if isinstance(reported, bool) or isinstance(got, bool):
        return reported == got
    if isinstance(reported, (int, float)):
        if not isinstance(got, (int, float)) or (isinstance(got, float) and math.isnan(got)):
            return False
        if isinstance(reported, int):
            return float(got) == float(reported)
        d = _decimals(reported)
        tol = 1e-9 if d is None else 0.5 * 10 ** (-d) + 1e-9
        return abs(float(got) - float(reported)) <= tol
    return bool(reported == got)


# --- the API ----------------------------------------------------------------------------------


def compute(claim_id: str, *, root: Path = ROOT) -> ClaimValue:
    """The claim's value, recomputed from its raw result files. Raises RecordedRunRefused when a
    source holds recorded-mode records, KeyError for an unknown claim."""
    c = load_claims(root)[claim_id]
    if c.compute is None:
        raise ValueError(f"claim {claim_id} has no compute recipe")
    ctx = _Ctx(root)
    value = _eval(ctx, c.compute)
    return ClaimValue(id=claim_id, value=value, files=ctx.files)


def reproduce(claim_id: str, rerun: bool = False, *, root: Path = ROOT) -> ReproResult:
    """Recompute the claim and compare it with the reported value. `rerun=True` would repeat the
    experiment, which is a paid run: it is refused here, with the command to run instead."""
    c = load_claims(root)[claim_id]
    if rerun:
        cmd = c.raw.get("rerun") or c.raw.get("computed", "")
        raise RuntimeError(
            f"RERUN=1 repeats a paid experiment and needs a budget reservation; run it with its "
            f"own target ({cmd}), then make reproduce CLAIM={claim_id}"
        )
    base = {
        "id": claim_id,
        "reported": c.value,
        "commit": c.commit,
        "models": c.models,
        "cases": c.n_cases,
        "runs": c.n_runs,
        "interval": c.interval,
    }
    try:
        got = compute(claim_id, root=root)
    except RecordedRunRefused as e:
        return ReproResult(value=None, matches=False, note=f"refused: {e}", **base)
    except (OSError, KeyError, ValueError, IndexError, TypeError) as e:
        return ReproResult(value=None, matches=False, note=f"{type(e).__name__}: {e}", **base)
    ok = values_match(c.value, got.value)
    note = "" if ok else "stale: the result files no longer give the reported value"
    return ReproResult(value=got.value, matches=ok, files=got.files, note=note, **base)


def _short(v: Any) -> str:
    return json.dumps(v, sort_keys=True, ensure_ascii=False, default=str)


def _print(r: ReproResult) -> None:
    print(f"claim:    {r.id}")
    print(f"value:    {_short(r.value)}")
    print(f"reported: {_short(r.reported)}")
    print(f"interval: {_short(r.interval)}")
    print(f"match:    {'yes' if r.matches else 'NO'}")
    print(f"commit:   {r.commit}")
    print(f"models:   {_short(r.models)}")
    print(f"cases:    {_short(r.cases)}")
    print(f"runs:     {_short(r.runs)}")
    shown = ", ".join(r.files[:4]) + (f" and {len(r.files) - 4} more" if len(r.files) > 4 else "")
    print(f"from:     {shown or '-'}")
    if not r.matches:
        print(f"MISMATCH: the report is stale or the claim can't be recomputed: {r.note}")


# --- pending claims (filled once their results exist) -------------------------------------------


def _interval(ctx: _Ctx, spec: dict[str, Any]) -> list[float]:
    from evals.metrics import bootstrap_ci, paired_diff_ci

    fld, where = spec.get("field", "pass"), spec.get("where")
    if spec["fn"] == "bootstrap":
        lo, hi = bootstrap_ci(_per_case(ctx, spec["file"], fld, where))
    else:
        _, lo, hi = paired_diff_ci(
            _per_case(ctx, spec["a"], fld, where), _per_case(ctx, spec["b"], fld, where)
        )
    return [round(lo, 4), round(hi, 4)]


PENDING = Path("evals/claims_pending.yaml")


def _yaml_entry(entry: dict[str, Any], existing: str) -> str:
    """One claim as a YAML list item under `claims:`, indented like the items already there."""
    m = re.search(r"^claims:[ \t]*\n(?:[ \t]*#.*\n)*( *)- ", existing, re.M)
    pad = m.group(1) if m else "  "
    body = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True, width=100)
    return "".join(f"{pad}{line}\n" for line in body.splitlines())


def fill(root: Path = ROOT) -> list[str]:
    """Each claim in evals/claims_pending.yaml whose sources now exist is computed and appended to
    evals/claims.yaml, with its value, interval, commit, models, cases and runs taken from the
    result files (recorded-mode records refused). Returns the IDs filled. The pending file holds
    recipes and no values, so nothing is reported before its results exist."""
    ppath = root / PENDING
    pending = (
        (yaml.safe_load(ppath.read_text(encoding="utf-8")) or {}).get("pending") or []
        if ppath.is_file()
        else []
    )
    have = set(load_claims(root))
    done, keep, text = [], [], ""
    for p in pending:
        src = p.get("sources") or []
        if p["id"] in have or not src or not all((root / s).exists() for s in src):
            keep.append(p)
            continue
        ctx = _Ctx(root)
        try:
            value = _eval(ctx, p["compute"])
            interval = _interval(ctx, p["interval_compute"]) if p.get("interval_compute") else None
        except (OSError, KeyError, ValueError, ZeroDivisionError) as e:
            print(f"pending {p['id']}: not filled ({type(e).__name__}: {e})")
            keep.append(p)
            continue
        recs = [r for s in src if s.endswith(".jsonl") for r in ctx.records(s)]
        commits = [str(r["commit"]) for r in recs if r.get("commit")]
        entry = {k: v for k, v in p.items() if k != "interval_compute"}
        entry["value"] = round(value, 4) if isinstance(value, float) else value
        entry["interval"] = interval or "none: no interval recipe for this claim"
        entry.setdefault("cases", len({r.get("case_id") for r in recs}))
        entry.setdefault("runs", max((int(r.get("run") or 1) for r in recs), default=1))
        entry.setdefault("commit", max(set(commits), key=commits.count) if commits else None)
        entry.setdefault("models", next((r.get("models") for r in recs if r.get("models")), None))
        entry["model_mode"] = "live"
        text += _yaml_entry(entry, _claims_file(root).read_text(encoding="utf-8"))
        done.append(p["id"])
    if done:
        path = _claims_file(root)
        old = path.read_text(encoding="utf-8")
        path.write_text(old + ("" if old.endswith("\n") else "\n") + text, encoding="utf-8")
        ppath.write_text(
            yaml.safe_dump({"pending": keep}, sort_keys=False, allow_unicode=True, width=100),
            encoding="utf-8",
        )
    return done


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m evals.claims")
    ap.add_argument("command", choices=["reproduce", "all", "fill"])
    ap.add_argument("claim", nargs="?")
    ap.add_argument("--rerun", action="store_true")
    ap.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(list(argv) if argv is not None else None)
    root = Path(a.root)
    if a.command == "fill":
        ids = fill(root)
        print(
            "filled: " + (", ".join(ids) if ids else "none (no pending claim has its results yet)")
        )
        return 0
    if a.command == "all":
        bad = 0
        for cid in load_claims(root):
            r = reproduce(cid, root=root)
            bad += 0 if r.matches else 1
            print(
                f"{'ok      ' if r.matches else 'MISMATCH'} {cid}"
                + (f"  {r.note}" if r.note else "")
            )
        print(f"{len(load_claims(root)) - bad} of {len(load_claims(root))} claims reproduce")
        return 1 if bad else 0
    if not a.claim:
        ap.error("reproduce needs a claim ID: make reproduce CLAIM=<id>")
    claims = load_claims(root)
    if a.claim not in claims:
        print(f"no claim {a.claim} in evals/claims.yaml")
        return 2
    try:
        r = reproduce(a.claim, rerun=a.rerun, root=root)
    except RuntimeError as e:
        print(str(e))
        return 2
    _print(r)
    return 0 if r.matches else 1


if __name__ == "__main__":
    sys.exit(main())
