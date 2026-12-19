"""The improver's worker behind `POST /hooks/improve` (HANDOFF "Automatic loop"; contracts sections
8, 15 and 17; plan 09 task 5; decision 193).

An alert or a nightly regression calls the hook. The worker:

1. **Checks the shared secret** (`x-teller-hook-secret`, or `Authorization: Bearer ...`) against
   the one generated into the secrets volume (`hook_secret`), in constant time. Without a
   configured secret it refuses everything (503). A refusal is logged with its reason, never with
   the value sent.
2. **Runs one improvement at a time.** A request while a run is in progress is refused (409).
3. **Keeps a cooldown** of `improver.cooldown_s` after a run ends (429 with Retry-After).
4. **Caps spending** at `improver.spend_cap_usd` a run: the run gets a `CappedBudget`, which stops
   it (`SpendCapReached`) once the cap is passed, and in a paid run also draws on the ledger row.

A run (`improve_once`) is: the prompt search (`gepa_adapter.run_search`), the promotion gate on its
draft, a release through the registry if the gate passes, and the canary's start. Its writes go
through `teller.improve.guard`, and its container can write only `prompts/` and its own records
(`docker-compose.yml` service `worker`; `tests/compose/improver_writes.sh`). In the database it is
`teller_improver`, which can write lessons, exemplars and releases and nothing else
(`ops/sql/191_improver_role.sql`).

The hook lives on the worker service (back network, no host port), not on the public api: only
the worker holds write access to prompts. Grafana and the nightly job reach it there.

    python -m teller.improve.worker serve      (the compose service; PORT, default 8080)
"""

from __future__ import annotations

import argparse
import hmac
import importlib
import logging
import math
import os
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml
from fastapi import APIRouter, FastAPI, Header, Request
from fastapi.responses import JSONResponse

from teller.prompts import PROMPTS_DIR

log = logging.getLogger("teller.improve.worker")
LIMITS = PROMPTS_DIR.parent / "src" / "teller" / "limits.yaml"
Run = Callable[[dict[str, Any], "CappedBudget"], dict[str, Any]]


class SpendCapReached(RuntimeError):
    """The run passed its spending cap and was stopped."""


class CappedBudget:
    """A run's budget: at most `cap_usd`, and never more than the inner budget (the ledger row)
    allows. `record` records what was spent, then stops the run if the cap is passed."""

    def __init__(self, cap_usd: float, inner: Any = None) -> None:
        self.cap = float(cap_usd)
        self.inner = inner
        self.spent = 0.0

    def available(self) -> float:
        left = self.cap - self.spent
        if self.inner is not None:
            left = min(left, float(self.inner.available()))
        return max(left, 0.0)

    def record(self, usd: float, conversations: int, note: str = "") -> None:
        self.spent += float(usd)
        if self.inner is not None:
            self.inner.record(usd, conversations, note)
        if self.spent > self.cap + 1e-9:
            raise SpendCapReached(f"spent ${self.spent:.4f} of a ${self.cap:.2f} cap")


def worker_settings(path: Path = LIMITS) -> dict[str, Any]:
    return dict(yaml.safe_load(path.read_text(encoding="utf-8"))["improver"])


class ImproveWorker:
    def __init__(
        self,
        *,
        secret: str | None,
        run: Run,
        clock: Callable[[], float] = time.time,
        cooldown_s: float | None = None,
        spend_cap_usd: float | None = None,
        background: bool = True,
        ledger: Callable[[], Any] | None = None,
    ) -> None:
        cfg = worker_settings() if cooldown_s is None or spend_cap_usd is None else {}
        self.secret = secret or None
        self.run_fn = run
        self.clock = clock
        self.cooldown_s = float(cooldown_s if cooldown_s is not None else cfg["cooldown_s"])
        self.cap = float(spend_cap_usd if spend_cap_usd is not None else cfg["spend_cap_usd"])
        self.background = background
        self.ledger = ledger
        self.lock = threading.Lock()
        self.last_finished: float | None = None
        self.history: list[dict[str, Any]] = []
        self.thread: threading.Thread | None = None

    def _refuse(
        self, status: int, reason: str, headers: dict[str, str] | None = None
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        log.warning("improve hook refused (%s): %s", status, reason)
        return status, {"detail": reason}, headers or {}

    def handle(
        self, provided: str | None, payload: dict[str, Any]
    ) -> tuple[int, dict[str, Any], dict[str, str]]:
        if self.secret is None:
            return self._refuse(503, "no hook secret is configured")
        if not provided or not hmac.compare_digest(provided.encode(), self.secret.encode()):
            return self._refuse(401, "missing or wrong shared secret")
        if not self.lock.acquire(blocking=False):
            return self._refuse(409, "an improvement run is in progress")
        now = self.clock()
        if self.last_finished is not None and now - self.last_finished < self.cooldown_s:
            self.lock.release()
            wait = math.ceil(self.cooldown_s - (now - self.last_finished))
            return self._refuse(
                429, f"cooling down for {wait} more seconds", {"retry-after": str(wait)}
            )
        source = str(payload.get("source") or payload.get("title") or "hook")[:80]
        log.info("improve run started (source: %s)", source)
        if self.background:
            self.thread = threading.Thread(target=self._run, args=(payload,), daemon=True)
            self.thread.start()
            return 202, {"status": "started"}, {}
        self._run(payload)
        return 202, {"status": self.history[-1]["status"]}, {}

    def _run(self, payload: dict[str, Any]) -> None:
        started = self.clock()
        budget = CappedBudget(self.cap, self.ledger() if self.ledger else None)
        entry: dict[str, Any] = {"started": started, "source": str(payload.get("source") or "")}
        try:
            entry["result"] = self.run_fn(payload, budget)
            entry["status"] = "finished"
        except SpendCapReached as e:
            entry["status"] = "stopped: spending cap"
            entry["detail"] = str(e)
        except Exception as e:  # noqa: BLE001 - a failed run is logged; the hook stays usable
            entry["status"] = f"failed: {type(e).__name__}"
            log.exception("improve run failed")
        finally:
            entry["spent_usd"] = round(budget.spent, 6)
            self.last_finished = self.clock()
            self.history.append(entry)
            log.info("improve run %s, $%.4f", entry["status"], budget.spent)
            self.lock.release()

    def wait(self, timeout: float | None = None) -> None:
        if self.thread is not None:
            self.thread.join(timeout)


def _secret_from(x_teller_hook_secret: str | None, authorization: str | None) -> str | None:
    if x_teller_hook_secret:
        return x_teller_hook_secret
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def router(worker: ImproveWorker) -> APIRouter:
    r = APIRouter()

    @r.post("/hooks/improve")
    async def improve(
        request: Request,
        x_teller_hook_secret: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
    ) -> JSONResponse:
        try:
            payload = await request.json()
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        status, body, headers = worker.handle(
            _secret_from(x_teller_hook_secret, authorization), payload
        )
        return JSONResponse(body, status_code=status, headers=headers)

    return r


# ---------------------------------------------------------------------------------------------
# One improvement run, and the service
# ---------------------------------------------------------------------------------------------


def improve_once(
    payload: dict[str, Any],
    budget: CappedBudget,
    *,
    search: Callable[[CappedBudget], dict[str, Any]] | None = None,
    gate: Callable[[str], Any] | None = None,
    release: Callable[..., Any] | None = None,
    canary: Any = None,
) -> dict[str, Any]:
    """Search, gate, release, canary. Each step is replaceable for tests."""
    from teller.improve.gepa_adapter import SearchConfig

    cfg = SearchConfig.from_config()
    if search is None:
        search = _live_search
    summary = search(budget)
    version = summary.get("draft_version")
    out: dict[str, Any] = {"search": summary, "version": version, "released": False}
    if not version:
        out["outcome"] = "no candidate beat the current prompts"
        return out
    if gate is None:
        from teller.improve.promote import promotion_gate

        gate = promotion_gate
    verdict = gate(version)
    out["gate"] = verdict.to_dict() if hasattr(verdict, "to_dict") else verdict
    if not getattr(verdict, "passed", False):
        out["outcome"] = "blocked by the promotion gate"
        return out
    if release is None:
        from teller.improve.registry import release as release_fn

        release = release_fn
    reason = (
        f"prompt search from {payload.get('source') or 'the improve hook'}; promotion gate passed"
    )
    release(version, cfg.prompt_version, reason, None)
    out["released"] = True
    if canary is not None:
        canary.start(version, reason=reason)
        out["canary"] = "started"
    out["outcome"] = "released to the canary" if canary is not None else "released"
    return out


def _live_search(budget: CappedBudget) -> dict[str, Any]:
    """The paid search (`evals.m8.live_search`): imported by name, so the product code never
    depends on the evaluation code at import time."""
    out: dict[str, Any] = importlib.import_module("evals.m8").live_search(budget)
    return out


def read_secret(path: str | None = None) -> str | None:
    p = Path(
        path or os.environ.get("TELLER_HOOK_SECRET_FILE") or worker_settings()["hook_secret_file"]
    )
    try:
        value = p.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def create_app(worker: ImproveWorker | None = None) -> FastAPI:
    def ledger() -> Any:
        return importlib.import_module("evals.spend").budget_for("gepa")

    worker = worker or ImproveWorker(secret=read_secret(), run=improve_once, ledger=ledger)
    app = FastAPI(title="Teller improver")
    app.state.worker = worker

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "hook": worker.secret is not None, "running": worker.lock.locked()}

    app.include_router(router(worker))
    return app


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m teller.improve.worker")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve")
    p.parse_args(argv)
    import uvicorn

    logging.basicConfig(level=logging.INFO)
    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))  # noqa: S104
    return 0


if __name__ == "__main__":
    sys.exit(main())
