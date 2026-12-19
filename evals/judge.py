"""The LLM judge and its reliability check (WP 2.9; HANDOFF "LLM judge and its reliability check").

Code grades actions and state. The judge answers only what code can't, one yes/no question per call:
`supported` (claims backed by what was retrieved), `clear`, `refusal` (handled well). It runs on
`TELLER_MODEL_JUDGE`, a family that neither plays nor labels.

- The wording of each question is chosen on the 20 tuning transcripts (`full`, or `simple` when the
  full wording doesn't reach 0.6 there); Cohen's kappa against the draft labels is measured on the
  40 test transcripts. Under 0.6, a question still on its full wording is simplified once and
  measured again; still under 0.6, it is dropped.
- `in_use()` reads `results/judge/kappa.json`; `judge()` refuses a question that isn't in use.
- Kappa is `None` (undefined) when the agreement expected by chance is 1, for example when both
  sides give one class only. An undefined kappa never counts as reaching 0.6.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS = ("supported", "clear", "refusal")
KAPPA_FILE = ROOT / "results" / "judge" / "kappa.json"
PROMPT_VERSION = "v002"
MIN_KAPPA = 0.6


def kappa(a: Sequence[bool], b: Sequence[bool]) -> float | None:
    """Cohen's kappa for two yes/no raters; None when undefined."""
    if len(a) != len(b):
        raise ValueError("raters labelled different numbers of items")
    n = len(a)
    if n == 0:
        return None
    po = sum(1 for x, y in zip(a, b, strict=True) if x == y) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    if abs(1 - pe) < 1e-12:
        return None
    return (po - pe) / (1 - pe)


def reaches(k: float | None, minimum: float = MIN_KAPPA) -> bool:
    return k is not None and k >= minimum - 1e-12


def in_use(path: Path = KAPPA_FILE) -> set[str]:
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {q for q in QUESTIONS if (data.get("questions", {}).get(q) or {}).get("in_use") is True}


def rubrics(version: str = PROMPT_VERSION) -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = yaml.safe_load(
        (ROOT / "prompts" / version / "judge_rubrics.yaml").read_text(encoding="utf-8")
    )
    return data


def render(transcript: dict[str, Any], limit: int = 24_000, per_result: int = 1_500) -> str:
    """The transcript as text for a grader: every message, tool calls with their arguments, tool
    results cut to `per_result` characters, the whole cut to `limit` (keeping the end)."""
    lines: list[str] = []
    for m in transcript.get("messages") or []:
        role = m.get("role", "")
        for tc in m.get("tool_calls") or []:
            args = json.dumps(tc.get("arguments"), ensure_ascii=False)
            lines.append(f"[{role} calls {tc.get('name')}] {args[:600]}")
        content = m.get("content")
        if content:
            text = str(content)
            if role == "tool":
                text = text[:per_result] + (" ..." if len(text) > per_result else "")
                lines.append(f"[tool result] {text}")
            else:
                lines.append(f"[{role}] {text}")
    out = "\n".join(lines)
    return out if len(out) <= limit else "...\n" + out[-limit:]


def _yes(text: str | None) -> bool | None:
    if not text:
        return None
    try:
        data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    except (json.JSONDecodeError, ValueError):
        return None
    answer = str(data.get("answer", "")).strip().lower() if isinstance(data, dict) else ""
    return True if answer == "yes" else False if answer == "no" else None


def ask(
    llm: Any, transcript: dict[str, Any], question: str, wording: str = "full"
) -> tuple[bool | None, float]:
    """One judge call: (answer, cost). The answer is None when the reply can't be read."""
    from teller.prompts import load_prompts

    template = load_prompts(PROMPT_VERSION)["judge"]
    system = template.replace("{question}", question).replace(
        "{rubric}", rubrics()[question][wording]
    )
    try:
        reply = llm.complete("judge", [
            {"role": "system", "content": system},
            {"role": "user", "content": render(transcript)},
        ])  # fmt: skip
    except Exception as e:  # noqa: BLE001 - a failed call is an unreadable answer; its cost counts
        return None, float(getattr(e, "cost_usd", 0.0) or 0.0)
    return _yes(reply.text), float(reply.cost_usd)


def judge(transcript: dict[str, Any], question: str, *, llm: Any = None,
          kappa_file: Path = KAPPA_FILE) -> bool:  # fmt: skip
    """The judge's yes/no for one question. Refuses a question not in use (kappa under 0.6)."""
    if question not in QUESTIONS:
        raise ValueError(f"unknown judge question {question!r}")
    if question not in in_use(kappa_file):
        raise PermissionError(f"judge question {question!r} is not in use (kappa under 0.6)")
    data = json.loads(kappa_file.read_text(encoding="utf-8"))
    wording = data["questions"][question].get("wording", "full")
    if llm is None:
        from teller.config import Settings
        from teller.llm import LiteLLMClient

        llm = LiteLLMClient(Settings(model_mode="live").model_copy(update={"fallback_model": ""}))
    answer, _ = ask(llm, transcript, question, wording)
    if answer is None:
        raise ValueError("the judge's reply could not be read")
    return answer


def decide(test_kappa: dict[str, float | None], simple_kappa: dict[str, float | None]
           ) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Per question: the tuned wording if it reaches 0.6, else the simplified one if that does,
    else dropped (not in use)."""
    out: dict[str, dict[str, Any]] = {}
    for q in QUESTIONS:
        k_full, k_simple = test_kappa.get(q), simple_kappa.get(q)
        if reaches(k_full):
            out[q] = {"kappa": k_full, "wording": "full", "in_use": True}
        elif reaches(k_simple):
            out[q] = {"kappa": k_simple, "wording": "simple", "in_use": True,
                      "kappa_before_simplifying": k_full}  # fmt: skip
        else:
            out[q] = {"kappa": k_simple if q in simple_kappa else k_full,
                      "wording": "simple" if q in simple_kappa else "full", "in_use": False,
                      "kappa_before_simplifying": k_full}  # fmt: skip
    return out
