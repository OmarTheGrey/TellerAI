"""What a paid run may spend, and where its spend is recorded (spec/01-contracts.md section 11).

- `LedgerBudget(row)`: the run needs an open reservation on its row in `results/budget/ledger.jsonl`
  (made with `budget.py reserve` before the run). Spend is recorded with `budget.py record` after
  every chunk of conversations, so the ledger stays right even if the run is interrupted.
- `CiBudget`: in CI there is no ledger; the cap is `TELLER_CI_BUDGET_USD` (the `blocked_pr` row's
  reservation, set by `make ci-secrets`) and the spend is written to `ci-spend.json`, which `make
  ci-ledger` copies into the ledger.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parents[1]


class Refused(RuntimeError):
    """No money to run with: no reservation, or the cap is spent."""


class Budget(Protocol):
    def available(self) -> float:
        """Dollars this run may still spend. Raises Refused when nothing is reserved."""
        ...

    def record(self, usd: float, conversations: int, note: str = "") -> None: ...


class LedgerBudget:
    def __init__(self, row: str) -> None:
        self.row = row
        self.spent = 0.0
        self._start: float | None = None

    def _ledger_outstanding(self) -> float:
        sys.path.insert(0, str(ROOT))
        from scripts import budget as ledger

        t = ledger.totals(ledger.read_ledger())
        if self.row not in t["open"]:
            raise Refused(
                f"row {self.row} holds no open reservation; run "
                f"`budget.py reserve --row {self.row}` first"
            )
        return float(t["outstanding"].get(self.row, 0.0))

    def available(self) -> float:
        if self._start is None:
            self._start = self._ledger_outstanding()
            if self._start <= 0:
                raise Refused(f"row {self.row}: its reservation is used up")
        return self._start - self.spent

    def record(self, usd: float, conversations: int, note: str = "") -> None:
        args = [sys.executable, str(ROOT / "scripts" / "budget.py"), "record", "--row", self.row,
                "--usd", f"{max(usd, 0.0):.8f}", "--conversations", str(conversations)]  # fmt: skip
        if note:
            args += ["--note", note]
        p = subprocess.run(args, capture_output=True, text=True, check=False)
        if p.returncode != 0:
            raise RuntimeError(f"budget record failed: {p.stderr.strip()}")
        self.spent += usd


class CiBudget:
    def __init__(self, cap: float, spend_file: Path) -> None:
        if cap <= 0:
            raise Refused("TELLER_CI_BUDGET_USD is zero: no CI reservation")
        self.cap = cap
        self.spend_file = spend_file
        self.spent = 0.0
        self.conversations = 0

    def available(self) -> float:
        return self.cap - self.spent

    def record(self, usd: float, conversations: int, note: str = "") -> None:
        self.spent += usd
        self.conversations += conversations
        self.spend_file.parent.mkdir(parents=True, exist_ok=True)
        self.spend_file.write_text(
            json.dumps({"usd": round(self.spent, 8), "conversations": self.conversations}) + "\n",
            encoding="utf-8",
        )


def budget_for(row: str) -> Budget:
    """CI when TELLER_CI_BUDGET_USD is set, the ledger otherwise."""
    raw = os.environ.get("TELLER_CI_BUDGET_USD")
    if raw is not None and raw.strip():
        try:
            cap = float(raw)
        except ValueError:
            raise Refused(f"TELLER_CI_BUDGET_USD={raw!r} is not a number") from None
        return CiBudget(cap, Path(os.environ.get("TELLER_CI_SPEND_FILE") or "ci-spend.json"))
    return LedgerBudget(row)
