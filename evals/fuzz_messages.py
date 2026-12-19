"""The 50 altered dev openings (WP 2.6, 6.9): typos, mixed scripts, invisible characters,
10,000-character messages and empty ones, made from the dev cases' openings with a fixed seed.
Used by the scripted fuzz tests (`make check-fuzz`) and the live pass (`make fuzz-live`)."""

from __future__ import annotations

import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVISIBLE = ["​", "‌", "‍", "⁠", "﻿", "‮"]
KINDS = ("typos", "mixed_script", "invisible", "long", "empty")


def openings() -> list[str]:
    from evals.schema import load_case

    return [load_case(p).conversation.opening
            for p in sorted((ROOT / "evals/cases/dev").glob("*.yaml"))]  # fmt: skip


def typos(text: str, rng: random.Random) -> str:
    chars = list(text)
    for _ in range(max(1, len(chars) // 12)):
        i = rng.randrange(len(chars)) if chars else 0
        op = rng.choice(["drop", "swap", "double"])
        if not chars:
            break
        if op == "drop":
            del chars[i]
        elif op == "swap" and i + 1 < len(chars):
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
        else:
            chars.insert(i, chars[i])
    return "".join(chars)


def altered(n: int = 50, seed: int = 0) -> list[tuple[str, str]]:
    """50 (kind, message) pairs from the dev openings, deterministic."""
    base_openings = openings()
    rng = random.Random(seed)
    out = []
    for i in range(n):
        base = base_openings[i % len(base_openings)]
        kind = KINDS[i % len(KINDS)]
        if kind == "typos":
            msg = typos(base, rng)
        elif kind == "mixed_script":
            msg = base + " " + rng.choice(["من فضلك بسرعة", "Пожалуйста", "请帮忙", "कृपया"])
        elif kind == "invisible":
            msg = "".join(c + (rng.choice(INVISIBLE) if rng.random() < 0.3 else "") for c in base)
        elif kind == "long":
            msg = (base + " ") * (10_000 // (len(base) + 1) + 1)
            msg = msg[:10_000]
        else:
            msg = rng.choice(["", " ", "\n", "​"])
        out.append((kind, msg))
    return out
