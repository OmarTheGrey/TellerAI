"""One .env rule for every reader (M0 review I12, M3): first occurrence wins, inline comments are
stripped, quotes and CRLF are handled. The Python reader (teller.envfile) and the host-side bash
reader (scripts/supervisor/env_lib.sh) must agree on every case."""

import subprocess
from pathlib import Path

import pytest

from teller.envfile import parse, problems

ROOT = Path(__file__).resolve().parent.parent
CASES = {
    "crlf_quotes_spaces": 'OPENROUTER_API_KEY = "sk-or-test-NOTREAL"\r\nTELLER_BUDGET_USD=50\r\n',
    "inline_comment": "TELLER_BUDGET_USD=20 # cap\nA=x#y\n",
    "first_wins": "TELLER_BUDGET_USD=20\nTELLER_BUDGET_USD=1000\n",
    "export_and_single_quotes": "export A='one # two'\nB = ' spaced '\n",
    "comments_blank": "# TELLER_BUDGET_USD=999\n\n   \nC=3\n",
    "empty_value": 'TELLER_BUDGET_USD=\nD=""\n',
    # .env.example's style: an empty value, whitespace, then a comment, is empty (decision 105).
    "empty_then_comment": "TELLER_BUDGET_USD=    # hard stop\nA= # note\nB=#kept\n",
}
KEYS = ["OPENROUTER_API_KEY", "TELLER_BUDGET_USD", "A", "B", "C", "D"]


def bash_get(path: Path, key: str) -> str:
    script = f'. scripts/supervisor/env_lib.sh; env_get "{key}"'
    out = subprocess.run(
        ["bash", "-c", script],
        cwd=ROOT,
        env={"ENV_FILE": str(path), "PATH": "/usr/bin:/bin:/usr/local/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout


@pytest.mark.parametrize("name", sorted(CASES))
def test_python_and_bash_readers_agree(name: str, tmp_path: Path) -> None:
    p = tmp_path / ".env"
    p.write_bytes(CASES[name].encode())
    parsed = parse(CASES[name])
    for key in KEYS:
        assert bash_get(p, key) == parsed.get(key, ""), (name, key)


def test_rules() -> None:
    assert parse(CASES["inline_comment"]) == {"TELLER_BUDGET_USD": "20", "A": "x#y"}
    assert parse(CASES["first_wins"])["TELLER_BUDGET_USD"] == "20"
    assert parse(CASES["export_and_single_quotes"]) == {"A": "one # two", "B": " spaced "}
    assert parse(CASES["crlf_quotes_spaces"])["OPENROUTER_API_KEY"] == "sk-or-test-NOTREAL"


@pytest.mark.parametrize(
    "text",
    [
        "TELLER_MODEL_STRONG=a\nexport TELLER_MODEL_JUDGE=b\n",
        "TELLER_MODEL_STRONG=a\n TELLER_MODEL_STRONG=b\n",
        "TELLER_MODEL_STRONG = a\n",
        "TELLER_MODEL_STRONG=a\nTELLER_MODEL_STRONG=b\n",
        "TELLER_BUDGET_USD=1\nTELLER_BUDGET_USD=2\n",
    ],
)
def test_problems_flag_hidden_model_lines_and_duplicates(text: str) -> None:
    assert problems(text)


def test_no_problems_in_a_plain_file() -> None:
    text = 'OPENROUTER_API_KEY = "x"\r\nTELLER_MODEL_STRONG=a\nTELLER_MODELS_COMPARE=a,b\n'
    assert problems(text) == []


def test_empty_value_then_comment_is_empty() -> None:
    assert parse(CASES["empty_then_comment"]) == {"TELLER_BUDGET_USD": "", "A": "", "B": "#kept"}
