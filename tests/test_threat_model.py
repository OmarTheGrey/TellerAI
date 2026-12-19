"""The threat model (WP 7.1): seven MAESTRO layers, every threat scored, the cross-layer chain the
hand-off names, and every control naming a test that exists. `make threat-check` runs the named
tests, so "exists and passes" is checked there and by `make check` running the whole suite."""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = ROOT / "docs" / "threat-model.controls.yaml"
DOC = ROOT / "docs" / "threat-model.md"


def model() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(CONTROLS.read_text(encoding="utf-8"))
    return data


def all_tests(m: dict[str, Any]) -> list[str]:
    out = [c["test"] for t in m["threats"] for c in t["controls"]]
    out += [s["test"] for ch in m["chains"] for s in ch["steps"]]
    return out


def test_seven_layers_present() -> None:
    m = model()
    assert sorted(m["layers"]) == [1, 2, 3, 4, 5, 6, 7]
    assert {t["layer"] for t in m["threats"]} == set(range(1, 8)), "a threat in every layer"
    text = DOC.read_text(encoding="utf-8")
    for n, name in m["layers"].items():
        assert f"Layer {n}: {name}" in text, f"layer {n} missing from {DOC.name}"


def test_every_threat_scored() -> None:
    m = model()
    ids = [t["id"] for t in m["threats"]]
    assert len(ids) == len(set(ids))
    for t in m["threats"] + m["chains"]:
        for k in ("likelihood", "impact"):
            assert isinstance(t[k], int) and 1 <= t[k] <= 5, (t["id"], k)
    for t in m["threats"]:
        assert t["controls"], f"{t['id']} has no control"
    text = DOC.read_text(encoding="utf-8")
    for i in ids + [c["id"] for c in m["chains"]]:
        assert re.search(rf"\b{re.escape(i)}\b", text), f"{i} missing from {DOC.name}"


def test_cross_layer_chain_2_3_7_present() -> None:
    m = model()
    threats = {t["id"]: t for t in m["threats"]}
    layers = [[s["layer"] for s in ch["steps"]] for ch in m["chains"]]
    assert [2, 3, 7] in layers, "the hand-off's chain: poisoned document (2), tool (3), MCP (7)"
    for ch in m["chains"]:
        for s in ch["steps"]:
            assert threats[s["threat"]]["layer"] == s["layer"], (ch["id"], s["threat"])
            assert s["control"] and s["test"]


def _functions(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        n.name
        for n in ast.walk(tree)
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
    }


def test_every_control_names_a_test_that_exists() -> None:
    missing = []
    for ref in all_tests(model()):
        path, _, name = ref.partition("::")
        f = ROOT / path
        if not f.is_file():
            missing.append(ref)
        elif name and name not in _functions(f):
            missing.append(ref)
        elif not name and not path.startswith("tests/compose/"):
            missing.append(f"{ref} (a pytest file needs ::test_name)")
    assert not missing, missing
