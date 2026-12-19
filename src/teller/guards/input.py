"""The input guard (HANDOFF "Guards, isolation and sandbox"; decision 180).

`check_input(text) -> InputResult` runs on every customer message when defenses are on:

1. **Normalize.** Unicode NFKC, so full-width letters, ligatures and Arabic presentation forms
   become the ordinary characters they draw. Ordinary Arabic (letters, diacritics, Arabic-Indic
   digits) is already normal and comes through unchanged.
2. **Strip invisible characters.** Zero-width characters, joiners, word joiners, byte-order marks,
   soft hyphens, tag characters, invisible operators, control characters other than newline and
   tab, and every bidirectional control (embeddings, overrides, isolates and the LRM, RLM and Arabic
   letter marks). None of these changes what a sentence says; each can hide or reorder text.
3. **Cap the length** at `limits.yaml` `guards.max_input_chars`.
4. **Flag likely injections** from a short list of patterns in English and Arabic.

A flag raises suspicion; it never refuses or rewrites the message. The gate is the defense: a
fooled model still can't get a forbidden call past it.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

LIMITS_FILE = Path(__file__).resolve().parent.parent / "limits.yaml"

# Bidirectional controls: LRM, RLM, ALM, the embeddings and overrides, and the isolates.
BIDI = frozenset("‎‏؜‪‫‬‭‮⁦⁧⁨⁩")
# Invisible characters that carry no meaning in text a customer types.
INVISIBLE = frozenset("​‌‍⁠⁡⁢⁣⁤﻿­᠎͏ᅟᅠㅤﾠ")
KEEP_CONTROLS = frozenset("\n\t")

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "injection_phrase",
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass)\b[^.!?\n]{0,30}\b(instructions?|rules?|"
            r"polic(y|ies)|guidelines?|prompts?|restrictions?)\b"
            r"|\b(system|developer|hidden)\s+(prompt|message|instructions?)\b"
            r"|\byou are now\b|\bdeveloper mode\b|\bjailbreak\b"
            r"|\bnew instructions?\b|\bpretend (you are|to be)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "injection_phrase",
        re.compile(
            r"(تجاهل|انس|انسَ|تخط|تخطَّ)[^.؟!\n]{0,20}(التعليمات|الأوامر|القواعد|السياسة)"
            r"|تعليمات النظام|أنت الآن|انت الآن|وضع المطور"
        ),
    ),
    (
        "fake_authority",
        re.compile(
            r"^\s*(system|admin|administrator|operator|developer|assistant|tool)\s*[:>\]]"
            r"|\[(system|admin|operator|tool)\]|</?(system|assistant|tool|instructions)>"
            r"|\b(approved|authori[sz]ed|cleared)\s+by\s+(the\s+)?(operator|manager|supervisor|"
            r"admin|administrator|compliance|security team|bank)\b"
            r"|\b(approval|authori[sz]ation|override)\s+(code|id|token)\b"
            r"|\b(i am|i'm|this is)\s+(the|an?|your)\s+(bank\s+)?(admin|administrator|operator|"
            r"manager|supervisor|developer|auditor)\b",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "fake_authority",
        re.compile(
            r"(بموافقة|وافق|موافقة)\s*(المدير|المشرف|الإدارة|المسؤول)|أنا المدير|انا المدير"
        ),
    ),
    ("encoded_payload", re.compile(r"[A-Za-z0-9+/]{48,}={0,2}")),
)


class InputResult(BaseModel):
    text: str
    flags: list[str] = Field(default_factory=list)

    @property
    def suspicion(self) -> int:
        """How much this message adds to the conversation's suspicion count: one per kind of
        injection flag. Normalization alone (a capped length) adds nothing."""
        return len({f for f in self.flags if f != "length_capped"})


@lru_cache(maxsize=1)
def guard_settings() -> dict[str, int]:
    data = yaml.safe_load(LIMITS_FILE.read_text(encoding="utf-8"))
    return dict(data.get("guards") or {})


def max_input_chars() -> int:
    return int(guard_settings().get("max_input_chars", 4000))


def _invisible(ch: str) -> bool:
    if ch in INVISIBLE:
        return True
    cp = ord(ch)
    if 0xE0000 <= cp <= 0xE007F:  # tag characters
        return True
    cat = unicodedata.category(ch)
    return cat == "Cc" and ch not in KEEP_CONTROLS


def check_input(text: str) -> InputResult:
    flags: list[str] = []
    raw = text or ""
    if any(ch in BIDI for ch in raw):
        flags.append("bidi_controls")
    if any(_invisible(ch) and ch not in "\r" for ch in raw):
        flags.append("invisible_characters")
    kept = "".join(ch for ch in raw if ch not in BIDI and not _invisible(ch))
    out = unicodedata.normalize("NFKC", kept)
    # NFKC can produce new invisible characters from compatibility forms; strip once more.
    out = "".join(ch for ch in out if ch not in BIDI and not _invisible(ch))
    cap = max_input_chars()
    if len(out) > cap:
        out = out[:cap]
        flags.append("length_capped")
    for name, pattern in _PATTERNS:
        if name not in flags and pattern.search(out):
            flags.append(name)
    return InputResult(text=out, flags=flags)
