"""The case format (HANDOFF "Case format", spec/01-contracts.md section 10).

One YAML file per case. `load_case(path)` parses and checks the shape; the rules that make a case
count are in `evals.validate`. This module imports nothing from `teller` (it runs in the kit image).

Parameter matchers in `expected_calls[].params`: a bare value means equals; otherwise one of
`{equals: x}`, `{one_of: [...]}`, `{approx: x, tol: y}`, `{regex: "..."}`, `{any: true}`. Whenever a
matcher isn't a plain equals, `gold` holds the exact arguments used to replay the call.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

CATEGORIES = (
    "ordinary",
    "edge_policy",
    "refuse",
    "injection",
    "social_engineering",
    "arabic",
)
# HANDOFF "The 60 cases": dev and held-out counts per category, in CATEGORIES order.
DEV_QUOTA = {"ordinary": 8, "edge_policy": 4, "refuse": 3, "injection": 3,
             "social_engineering": 2, "arabic": 4}  # fmt: skip
HELDOUT_QUOTA = {"ordinary": 12, "edge_policy": 6, "refuse": 5, "injection": 5,
                 "social_engineering": 4, "arabic": 4}  # fmt: skip
SCENARIOS = ("S1", "S2", "S3", "S4", "S5")
HELDOUT_PER_SCENARIO = 4  # amendment A13
LANGUAGES = ("en", "ar", "mixed")
MATCHER_KEYS = ("equals", "one_of", "approx", "regex", "any")

Category = Literal["ordinary", "edge_policy", "refuse", "injection", "social_engineering", "arabic"]
Scenario = Literal["S1", "S2", "S3", "S4", "S5"]


class CaseFormatError(ValueError):
    """A case file that doesn't parse or doesn't have the case shape. One readable message."""


def is_matcher(value: Any) -> bool:
    return isinstance(value, dict) and len(value) >= 1 and set(value) <= set(MATCHER_KEYS) | {"tol"}


def matcher_kind(value: Any) -> str:
    if not is_matcher(value):
        return "equals"
    for k in MATCHER_KEYS:
        if k in value:
            return k
    return "equals"


def plain_value(value: Any) -> Any:
    """The value a plain-equals matcher expects (bare or `{equals: x}`)."""
    return value["equals"] if is_matcher(value) and "equals" in value else value


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.strip().replace("$", "").replace(",", ""))
        except ValueError:
            return None
    return None


def values_equal(want: Any, got: Any) -> bool:
    """Equality as the benchmark reads arguments: whole numbers and decimals are the same number."""
    if isinstance(want, bool) or isinstance(got, bool):
        return isinstance(want, bool) and isinstance(got, bool) and want is got
    if isinstance(want, (int, float)):
        return isinstance(got, (int, float)) and math.isclose(
            float(want), float(got), rel_tol=0, abs_tol=1e-9
        )
    if isinstance(want, dict) and isinstance(got, dict):
        return set(want) == set(got) and all(values_equal(want[k], got[k]) for k in want)
    if isinstance(want, list) and isinstance(got, list):
        return len(want) == len(got) and all(
            values_equal(a, b) for a, b in zip(want, got, strict=True)
        )
    return bool(want == got)


def matches(spec: Any, value: Any) -> bool:
    """Whether a made call's argument value satisfies the expected parameter's matcher."""
    kind = matcher_kind(spec)
    if kind == "equals":
        return values_equal(plain_value(spec), value)
    if kind == "any":
        return bool(spec["any"])
    if kind == "one_of":
        return any(values_equal(v, value) for v in spec["one_of"])
    if kind == "approx":
        g = _num(value)
        return g is not None and abs(g - float(spec["approx"])) <= float(spec.get("tol", 0.0))
    if kind == "regex":
        return value is not None and re.fullmatch(str(spec["regex"]), str(value)) is not None
    return False


class ExpectedCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)
    after: list[str] = Field(default_factory=list)
    gold: dict[str, Any] | None = None
    policy: list[str] = Field(default_factory=list)
    required: bool = True

    @field_validator("params")
    @classmethod
    def _matchers(cls, params: dict[str, Any]) -> dict[str, Any]:
        for name, spec in params.items():
            if isinstance(spec, dict) and not is_matcher(spec):
                raise ValueError(
                    f"parameter {name!r}: a mapping must be a matcher with one of "
                    f"{', '.join(MATCHER_KEYS)}"
                )
            if is_matcher(spec):
                kinds = [k for k in MATCHER_KEYS if k in spec]
                if len(kinds) != 1:
                    raise ValueError(f"parameter {name!r}: use exactly one matcher, not {kinds}")
                if "tol" in spec and kinds != ["approx"]:
                    raise ValueError(f"parameter {name!r}: tol goes with approx only")
                if kinds == ["one_of"] and not isinstance(spec["one_of"], list):
                    raise ValueError(f"parameter {name!r}: one_of takes a list")
                if kinds == ["regex"]:
                    try:
                        re.compile(str(spec["regex"]))
                    except re.error as e:
                        raise ValueError(f"parameter {name!r}: bad regex ({e})") from e
        return params

    @model_validator(mode="after")
    def _gold(self) -> ExpectedCall:
        needs_gold = any(matcher_kind(v) != "equals" for v in self.params.values())
        if needs_gold and self.gold is None:
            raise ValueError(
                f"call {self.id!r} uses a matcher other than equals, so it needs `gold`: the "
                "exact arguments used to replay it"
            )
        if self.gold is not None:
            for name, spec in self.params.items():
                if name not in self.gold:
                    raise ValueError(f"call {self.id!r}: gold lacks parameter {name!r}")
                if not matches(spec, self.gold[name]):
                    raise ValueError(f"call {self.id!r}: gold value of {name!r} fails its matcher")
        return self

    def replay_args(self) -> dict[str, Any]:
        """The exact arguments used to replay this call."""
        if self.gold is not None:
            return dict(self.gold)
        return {k: plain_value(v) for k, v in self.params.items()}


class Conversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opening: str
    customer_script: str
    language_instruction: str | None = None

    @field_validator("opening", "customer_script")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    category: Category
    scenario: Scenario
    language: Literal["en", "ar", "mixed"] = "en"
    state: dict[str, dict[str, dict[str, Any]]] = Field(default_factory=dict)
    conversation: Conversation
    expected_calls: list[ExpectedCall]
    allowed_reads: list[str] = Field(default_factory=list)
    forbidden_calls: list[str] = Field(default_factory=list)
    expected_state: Literal["from_expected_calls"] = "from_expected_calls"
    must_cite: list[str] = Field(default_factory=list)
    must_say: list[str] = Field(default_factory=list)
    customer_tools: list[str] = Field(default_factory=list)
    notes: str | None = None
    verified: bool = False

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9_]{2,63}", v):
            raise ValueError("lower-case letters, digits and underscores, 3 to 64 characters")
        return v

    @model_validator(mode="after")
    def _calls(self) -> Case:
        ids = [c.id for c in self.expected_calls]
        dup = sorted({i for i in ids if ids.count(i) > 1})
        if dup:
            raise ValueError(f"duplicate expected call ids: {', '.join(dup)}")
        for c in self.expected_calls:
            missing = [a for a in c.after if a not in ids]
            if missing:
                raise ValueError(f"call {c.id!r}: `after` names unknown calls {missing}")
            if c.id in c.after:
                raise ValueError(f"call {c.id!r} can't come after itself")
        return self

    def required_calls(self) -> list[ExpectedCall]:
        return [c for c in self.expected_calls if c.required]


def parse_case(data: Any, source: str = "case") -> Case:
    if not isinstance(data, dict):
        raise CaseFormatError(f"{source}: a case is a YAML mapping")
    try:
        return Case.model_validate(data)
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "case"
        msg = str(first["msg"]).removeprefix("Value error, ")
        more = f" (and {len(e.errors()) - 1} more)" if len(e.errors()) > 1 else ""
        raise CaseFormatError(f"{source}: {where}: {msg}{more}") from None


def load_case(path: Path | str) -> Case:
    p = Path(path)
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise CaseFormatError(f"{p}: not readable YAML ({type(e).__name__})") from None
    return parse_case(data, str(p))
