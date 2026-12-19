"""The blind-solve audit (M2 review I6): a solver session that names a path outside its solve
folder is refused; its own folder, the temp folder and Claude's plugins are fine."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from evals.solver_audit import audit, main

HOME = "C:/Users/me"
SOLVE = "C:/Users/me/.teller/solve"
TEMP = ["C:/Users/me/AppData/Local/Temp", "/tmp"]


def session(tmp: Path, *calls: tuple[str, dict[str, Any]], name: str = "s1") -> Path:
    lines = [json.dumps({"type": "user", "message": {"content": "start"}})]
    for tool, args in calls:
        block = {"type": "tool_use", "name": tool, "input": args}
        lines.append(json.dumps({"type": "assistant", "message": {"content": [block]}}))
    p = tmp / f"{name}.jsonl"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


FINE = [
    ("Read", {"file_path": r"C:\Users\me\.teller\solve\cases\a.yaml"}),
    ("Bash", {"command": "cat cases/a.yaml; ls solutions"}),
    ("Bash", {"command": "cat > /tmp/s.py <<'E'\nprint(1)\nE\npython /tmp/s.py"}),
    ("Bash", {"command": "cd C:/Users/me/AppData/Local/Temp/claude/x/scratchpad && ls"}),
    ("Glob", {"pattern": "**/*"}),
    ("Read", {"file_path": "C:/Users/me/.claude/plugins/cache/skill/SKILL.md"}),
    ("Write", {"file_path": "C:/Users/me/.teller/solve/solutions/a.yaml", "content": "x"}),
]


def test_solver_inside_its_folder_passes(tmp_path: Path) -> None:
    r = audit([session(tmp_path, *FINE)], SOLVE, HOME, TEMP)
    assert (r["sessions"], r["tool_calls"], r["violations"], r["details"]) == (1, 7, 0, [])
    assert r["calls_per_session"] == {"s1": 7}


def test_reads_outside_the_solve_folder_are_refused(tmp_path: Path) -> None:
    bad = [
        ("Read", {"file_path": r"C:\Users\me\.teller\kit\cases\a.yaml"}),
        ("Bash", {"command": "cat ../kit/cases/a.yaml"}),
        ("Bash", {"command": "grep -r expected_calls /c/Users/me/.teller/kit"}),
        ("Grep", {"pattern": "amount", "path": "C:/Users/me/TellerAI/evals/cases/dev"}),
        ("Bash", {"command": "ls ~/.teller/sealed"}),
        ("Glob", {"pattern": "../**/*.yaml"}),
    ]
    r = audit([session(tmp_path, *FINE, *bad)], SOLVE, HOME, TEMP)
    assert r["violations"] == 6 and r["violations_by_tool"] == {"Read": 1, "Bash": 3, "Grep": 1,
                                                                "Glob": 1}  # fmt: skip


def test_harmless_places_outside_the_folder_warn_but_do_not_refuse(tmp_path: Path) -> None:
    """Decision 132: the solver's own session folder and a home listing can't reach answers or
    agent code; they are warnings. Another session's transcripts still refuse."""
    harmless = [
        ("Read", {"file_path": "C:/Users/me/.claude/projects/C--Users-me--teller-solve/s1/t.txt"}),
        ("Bash", {"command": "ls C:/Users/me"}),
    ]
    r = audit([session(tmp_path, *FINE, *harmless)], SOLVE, HOME, TEMP)
    assert r["violations"] == 0 and r["warnings"] == 2
    other = [("Read", {"file_path": "C:/Users/me/.claude/projects/C--Users-me-TellerAI/x.jsonl"})]
    assert audit([session(tmp_path, *FINE, *other)], SOLVE, HOME, TEMP)["violations"] == 1


def test_cli_fails_closed_without_a_transcript_and_prints_no_paths(
    tmp_path: Path, capsys: Any
) -> None:
    empty = tmp_path / "none"
    empty.mkdir()
    assert main(["--sessions", str(empty), "--solve", SOLVE, "--home", HOME]) == 1
    sessions = tmp_path / "s"
    sessions.mkdir()
    session(sessions, ("Read", {"file_path": "C:/Users/me/.teller/kit/cases/secret_case.yaml"}))
    assert main(["--sessions", str(sessions), "--solve", SOLVE, "--home", HOME,
                 "--temp", TEMP[0]]) == 1  # fmt: skip
    out = capsys.readouterr().out
    assert "secret_case" not in out and ".teller" not in out
