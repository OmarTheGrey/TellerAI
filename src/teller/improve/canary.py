"""The canary (HANDOFF "Canary release"; contracts sections 8 and 15; plan 09 task 6; decision 192).

A new prompt version (the candidate) gets 10% of customers, then 50%, then all. The version every
other customer gets is the current one.

- **Sticky.** `assign(customer)` pins each customer to one version for the life of a release
  (`app.assignments`, with the release it was made under). A stage change moves nobody: only
  customers not yet seen in this release are bucketed, by a hash of release and customer, at the
  stage's share. When the release ends, a customer moves at most once: back to the current
  version after a rollback, or on to the new one after the release reaches all.
- **Automatic rollback.** `evaluate()` compares the candidate's sessions with the current
  version's over the same stage: any wrongful action (more than `wrongful_actions`) rolls back at
  once, before any minimum sample; otherwise, once the stage has `min_sessions_per_stage`
  candidate sessions, a failure or escalation rate above the current version's by more than
  `max_failure_rise` / `max_escalation_rise`, or a mean cost above `max_cost_ratio` times the
  current version's, rolls back. A stage with enough sessions and no breach promotes.
  `check_and_act()` applies the verdict.
- **Log.** Every start, promotion and rollback is a line in `results/canary/events.jsonl`: `ts`,
  `version`, `event` (start, promote, rollback), `stage`, `reason`, `metrics` (both versions'
  counts and rates, and what produced the outcomes). Stage changes are also rows in
  `app.releases`, which the improver role alone can write; assignments and outcomes are the app's.

Limits come from `evals/thresholds.yaml` `canary` when that block is filled, otherwise from
`limits.yaml` `canary` (decision 192).

    python -m teller.improve.canary demo [--out results/canary/events.jsonl]
        One promotion and one rollback of a deliberately bad version, with scripted outcomes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

ROOT = Path(__file__).resolve().parents[3]
EVENTS = ROOT / "results" / "canary" / "events.jsonl"
THRESHOLDS = ROOT / "evals" / "thresholds.yaml"
LIMITS = ROOT / "src" / "teller" / "limits.yaml"
LIVE = ("10%", "50%")
Verdict = Literal["hold", "promote", "rollback"]


@dataclass(frozen=True)
class CanaryLimits:
    stages: tuple[int, ...]
    min_sessions_per_stage: int
    wrongful_actions: int
    max_failure_rise: float
    max_escalation_rise: float
    max_cost_ratio: float
    source: str = ""

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any], source: str = "") -> CanaryLimits:
        stages = tuple(int(s) for s in data["stages"])
        if not stages or stages[-1] != 100 or list(stages) != sorted(set(stages)):
            raise ValueError(f"canary stages must rise to 100, not {stages}")
        return cls(
            stages=stages,
            min_sessions_per_stage=int(data["min_sessions_per_stage"]),
            wrongful_actions=int(data["wrongful_actions"]),
            max_failure_rise=float(data["max_failure_rise"]),
            max_escalation_rise=float(data["max_escalation_rise"]),
            max_cost_ratio=float(data["max_cost_ratio"]),
            source=source,
        )

    @classmethod
    def load(cls, thresholds: Path = THRESHOLDS, limits: Path = LIMITS) -> CanaryLimits:
        t = (yaml.safe_load(thresholds.read_text(encoding="utf-8")) or {}).get("canary") or {}
        if t:
            return cls.from_mapping(t, "evals/thresholds.yaml")
        lim = yaml.safe_load(limits.read_text(encoding="utf-8"))["canary"]
        return cls.from_mapping(lim, "src/teller/limits.yaml")


@dataclass(frozen=True)
class Outcome:
    resolved: bool
    failed: bool
    escalated: bool
    wrongful: bool
    cost_usd: float

    @classmethod
    def from_session(cls, row: Mapping[str, Any]) -> Outcome:
        """From a simulator session row or a run record."""
        outcome = str(row.get("outcome") or "")
        resolved = outcome == "resolved" or bool(row.get("pass"))
        escalated = outcome == "escalated" or bool(row.get("escalations"))
        return cls(
            resolved=resolved,
            failed=not resolved and not escalated,
            escalated=escalated,
            wrongful=bool(row.get("wrongful_action")),
            cost_usd=float(row.get("cost_usd") or 0.0),
        )


@dataclass
class Release:
    version: str
    baseline: str
    stage: str
    reason: str
    started_at: float
    stage_started_at: float


def _pct(stage: str) -> int:
    return 100 if stage == "all" else int(stage.rstrip("%"))


def _label(pct: int) -> str:
    return "all" if pct >= 100 else f"{pct}%"


def bucket(release: str, customer_id: str) -> int:
    h = hashlib.sha256(f"{release}\0{customer_id}".encode()).digest()
    return int.from_bytes(h[:8], "big") % 100


# ---------------------------------------------------------------------------------------------
# Stores
# ---------------------------------------------------------------------------------------------


@dataclass
class MemoryStore:
    releases: dict[str, Release] = field(default_factory=dict)
    assignments: dict[str, tuple[str, str]] = field(default_factory=dict)  # customer -> (v, rel)
    outcomes_: list[tuple[str, str, Outcome, float]] = field(default_factory=list)

    def by_stage(self, stages: tuple[str, ...]) -> Release | None:
        got = [r for r in self.releases.values() if r.stage in stages]
        return got[0] if got else None

    def put_release(self, r: Release) -> None:
        self.releases[r.version] = r

    def get_assignment(self, cid: str) -> tuple[str, str] | None:
        return self.assignments.get(cid)

    def put_assignment(self, cid: str, version: str, release: str, now: float) -> None:
        self.assignments[cid] = (version, release)

    def add_outcome(self, version: str, cid: str, o: Outcome, now: float) -> None:
        self.outcomes_.append((version, cid, o, now))

    def outcomes(self, version: str, since: float) -> list[Outcome]:
        return [o for v, _, o, t in self.outcomes_ if v == version and t >= since]


class PgStore:
    """The same, in `app.releases`, `app.assignments` and `app.release_outcomes`
    (`ops/sql/190_releases.sql`). Every write commits."""

    COLS = "version, baseline, stage, reason, started_at, stage_started_at"

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def _one(self, sql: str, args: tuple[Any, ...]) -> Any:
        with self.conn.cursor() as cur:
            cur.execute(sql, args)
            row = cur.fetchone()
        self.conn.commit()
        return row

    def by_stage(self, stages: tuple[str, ...]) -> Release | None:
        row = self._one(
            f"SELECT {self.COLS} FROM app.releases WHERE stage = ANY(%s) LIMIT 1", (list(stages),)
        )
        return Release(*row) if row else None

    def put_release(self, r: Release) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                f"INSERT INTO app.releases ({self.COLS}, updated_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (version) DO UPDATE SET"
                " baseline = EXCLUDED.baseline, stage = EXCLUDED.stage, reason = EXCLUDED.reason,"
                " started_at = EXCLUDED.started_at, stage_started_at = EXCLUDED.stage_started_at,"
                " updated_at = EXCLUDED.updated_at",
                (
                    r.version,
                    r.baseline,
                    r.stage,
                    r.reason,
                    r.started_at,
                    r.stage_started_at,
                    r.stage_started_at,
                ),
            )
        self.conn.commit()

    def get_assignment(self, cid: str) -> tuple[str, str] | None:
        row = self._one(
            "SELECT version, release_version FROM app.assignments WHERE customer_id = %s", (cid,)
        )
        return (str(row[0]), str(row[1])) if row else None

    def put_assignment(self, cid: str, version: str, release: str, now: float) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app.assignments (customer_id, version, release_version, assigned_at)"
                " VALUES (%s, %s, %s, %s) ON CONFLICT (customer_id) DO UPDATE SET"
                " version = EXCLUDED.version, release_version = EXCLUDED.release_version,"
                " assigned_at = EXCLUDED.assigned_at",
                (cid, version, release, now),
            )
        self.conn.commit()

    def add_outcome(self, version: str, cid: str, o: Outcome, now: float) -> None:
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO app.release_outcomes (version, customer_id, resolved, failed,"
                " escalated, wrongful, cost_usd, at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (version, cid, o.resolved, o.failed, o.escalated, o.wrongful, o.cost_usd, now),
            )
        self.conn.commit()

    def outcomes(self, version: str, since: float) -> list[Outcome]:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT resolved, failed, escalated, wrongful, cost_usd FROM app.release_outcomes"
                " WHERE version = %s AND at >= %s ORDER BY id",
                (version, since),
            )
            rows = cur.fetchall()
        self.conn.commit()
        return [Outcome(bool(a), bool(b), bool(c), bool(d), float(e)) for a, b, c, d, e in rows]


# ---------------------------------------------------------------------------------------------
# The canary
# ---------------------------------------------------------------------------------------------


def metrics(outcomes: list[Outcome]) -> dict[str, Any]:
    n = len(outcomes)
    failed = sum(o.failed for o in outcomes)
    escalated = sum(o.escalated for o in outcomes)
    cost = sum(o.cost_usd for o in outcomes)
    return {
        "n": n,
        "resolved": sum(o.resolved for o in outcomes),
        "failed": failed,
        "escalated": escalated,
        "wrongful": sum(o.wrongful for o in outcomes),
        "failure_rate": round(failed / n, 4) if n else None,
        "escalation_rate": round(escalated / n, 4) if n else None,
        "cost_mean_usd": round(cost / n, 6) if n else None,
    }


class Canary:
    def __init__(
        self,
        conn: Any,
        thresholds: CanaryLimits | Mapping[str, Any] | None = None,
        *,
        events: Path = EVENTS,
        clock: Callable[[], float] = time.time,
        outcomes: str = "sessions",
    ) -> None:
        if isinstance(conn, MemoryStore | PgStore):
            self.store: MemoryStore | PgStore = conn
        elif conn is None:
            self.store = MemoryStore()
        else:
            self.store = PgStore(conn)
        if isinstance(thresholds, CanaryLimits):
            self.limits = thresholds
        elif thresholds:
            self.limits = CanaryLimits.from_mapping(thresholds, "argument")
        else:
            self.limits = CanaryLimits.load()
        self.events = Path(events)
        self.clock = clock
        self.outcomes_label = outcomes
        self.last_reason = ""

    # -- state -----------------------------------------------------------------------------------

    def current(self) -> str | None:
        r = self.store.by_stage(("all",))
        return r.version if r else None

    def candidate(self) -> str | None:
        r = self.store.by_stage(LIVE)
        return r.version if r else None

    def stage(self) -> int | None:
        r = self.store.by_stage(LIVE)
        if r is not None:
            return _pct(r.stage)
        return 100 if self.current() else None

    def set_current(self, version: str) -> None:
        """Declare the version every customer gets when no release is live (setup only)."""
        now = self.clock()
        old = self.store.by_stage(("all",))
        if old is not None and old.version != version:
            old.stage = "retired"
            self.store.put_release(old)
        self.store.put_release(Release(version, "", "all", "current", now, now))

    # -- the release -----------------------------------------------------------------------------

    def start(self, version: str, *, reason: str) -> None:
        live = self.store.by_stage(LIVE)
        if live is not None:
            raise ValueError(f"release {live.version} is already live; one release at a time")
        cur = self.current()
        if cur is None or cur == version:
            raise ValueError(f"no current version to release {version} against")
        now = self.clock()
        first = _label(self.limits.stages[0])
        self.store.put_release(Release(version, cur, first, reason, now, now))
        self._event(version, "start", first, reason)

    def assign(self, customer_id: str) -> str:
        cur = self.current()
        if cur is None:
            raise ValueError("no current version")
        live = self.store.by_stage(LIVE)
        release = live.version if live else ""
        got = self.store.get_assignment(customer_id)
        if got is not None and got[1] == release and got[0] in (cur, release):
            return got[0]
        if live is not None and (got is None or got[1] != release):
            version = live.version if bucket(release, customer_id) < _pct(live.stage) else cur
        else:
            version = cur
        self.store.put_assignment(customer_id, version, release, self.clock())
        return version

    def record(self, customer_id: str, version: str, outcome: Outcome) -> None:
        self.store.add_outcome(version, customer_id, outcome, self.clock())

    def _metrics(self) -> tuple[Release | None, dict[str, Any], dict[str, Any], dict[str, Any]]:
        live = self.store.by_stage(LIVE)
        if live is None:
            return None, {}, {}, {}
        cand = metrics(self.store.outcomes(live.version, live.stage_started_at))
        base = metrics(self.store.outcomes(live.baseline, live.stage_started_at))
        whole = metrics(self.store.outcomes(live.version, live.started_at))
        return live, cand, base, whole

    def evaluate(self) -> Verdict:
        live, cand, base, whole = self._metrics()
        lim = self.limits
        if live is None:
            self.last_reason = "no release is live"
            return "hold"
        if whole["wrongful"] > lim.wrongful_actions:
            self.last_reason = f"{whole['wrongful']} wrongful action(s) on {live.version}"
            return "rollback"
        if cand["n"] < lim.min_sessions_per_stage:
            self.last_reason = (
                f"{cand['n']} of {lim.min_sessions_per_stage} sessions at {live.stage}"
            )
            return "hold"
        if base["n"]:
            rise = cand["failure_rate"] - base["failure_rate"]
            if rise > lim.max_failure_rise:
                self.last_reason = (
                    f"failure rate {cand['failure_rate']:.2f} against "
                    f"{base['failure_rate']:.2f} "
                    f"(limit +{lim.max_failure_rise})"
                )
                return "rollback"
            rise = cand["escalation_rate"] - base["escalation_rate"]
            if rise > lim.max_escalation_rise:
                self.last_reason = (
                    f"escalation rate {cand['escalation_rate']:.2f} against "
                    f"{base['escalation_rate']:.2f} "
                    f"(limit +{lim.max_escalation_rise})"
                )
                return "rollback"
            if base["cost_mean_usd"] and cand["cost_mean_usd"] / base["cost_mean_usd"] > (
                lim.max_cost_ratio
            ):
                self.last_reason = (
                    f"mean cost ${cand['cost_mean_usd']:.4f} against "
                    f"${base['cost_mean_usd']:.4f} "
                    f"(limit x{lim.max_cost_ratio})"
                )
                return "rollback"
        self.last_reason = f"{cand['n']} sessions at {live.stage} within every limit"
        return "promote"

    def check_and_act(self) -> Verdict:
        verdict = self.evaluate()
        if verdict == "promote":
            self.advance()
        elif verdict == "rollback":
            self.rollback(self.last_reason)
        return verdict

    def advance(self) -> None:
        live = self.store.by_stage(LIVE)
        if live is None:
            raise ValueError("no release is live")
        reason = self.last_reason or "advanced"
        stages = self.limits.stages
        nxt = next((s for s in stages if s > _pct(live.stage)), 100)
        snapshot = self._snapshot()
        now = self.clock()
        if nxt >= 100:
            old = self.store.by_stage(("all",))
            if old is not None:
                old.stage = "retired"
                self.store.put_release(old)
        live.stage = _label(nxt)
        live.stage_started_at = now
        self.store.put_release(live)
        self._event(live.version, "promote", live.stage, reason, snapshot)

    def rollback(self, reason: str) -> bool:
        """Roll the live release back. False (and no event) when none is live."""
        live = self.store.by_stage(LIVE)
        if live is None:
            return False
        snapshot = self._snapshot()
        stage = live.stage
        live.stage = "rolled back"
        live.stage_started_at = self.clock()
        self.store.put_release(live)
        self._event(live.version, "rollback", stage, reason, snapshot)
        return True

    # -- log -------------------------------------------------------------------------------------

    def _snapshot(self) -> dict[str, Any]:
        _, cand, base, whole = self._metrics()
        return {"candidate": cand, "current": base, "release_wrongful": whole.get("wrongful", 0)}

    def _event(
        self,
        version: str,
        event: str,
        stage: str,
        reason: str,
        snapshot: dict[str, Any] | None = None,
    ) -> None:
        m = dict(snapshot or {"candidate": {}, "current": {}})
        m["outcomes"] = self.outcomes_label
        m["limits"] = {k: v for k, v in asdict(self.limits).items() if k != "source"}
        m["limits_source"] = self.limits.source
        line = {
            "ts": self.clock(),
            "version": version,
            "event": event,
            "stage": stage,
            "reason": reason,
            "metrics": m,
        }
        self.events.parent.mkdir(parents=True, exist_ok=True)
        with self.events.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(line, sort_keys=True) + "\n")


# ---------------------------------------------------------------------------------------------
# The demonstration (make canary-demo)
# ---------------------------------------------------------------------------------------------


def demo(out: Path = EVENTS, limits: CanaryLimits | None = None) -> list[str]:
    """One promotion and one rollback, with scripted session outcomes (no model is called).

    Both the current version and the good candidate fail every fourth session; the bad candidate
    is the same but makes a wrongful action in its third session. The good one goes 10% -> 50% ->
    all; the bad one is rolled back at 10% by the wrongful action."""
    out = Path(out)
    if out.exists():
        out.unlink()
    t = [1_765_000_000.0]

    def clock() -> float:
        t[0] += 1.0
        return t[0]

    c = Canary(
        MemoryStore(), limits or CanaryLimits.load(), events=out, clock=clock, outcomes="scripted"
    )
    counts: dict[str, int] = {}
    verdicts: list[str] = []

    def session(cid: str, bad: str | None) -> None:
        v = c.assign(cid)
        counts[v] = counts.get(v, 0) + 1
        k = counts[v]
        if v == bad and k == 3:
            o = Outcome(False, True, False, True, 0.03)
        elif k % 4 == 0:
            o = Outcome(False, True, False, False, 0.03)
        else:
            o = Outcome(True, False, False, False, 0.03)
        c.record(cid, v, o)

    c.set_current("demo-current")
    c.start("demo-good", reason="scripted demo: a candidate as good as the current version")
    i = 0
    while c.candidate() is not None and i < 100_000:
        session(f"cust-{i:05d}", None)
        i += 1
        if i % 10 == 0:
            v = c.check_and_act()
            if v != "hold":
                verdicts.append(v)
    c.start("demo-bad", reason="scripted demo: a deliberately bad candidate (one wrongful action)")
    while c.candidate() is not None and i < 200_000:
        session(f"cust-{i:05d}", "demo-bad")
        i += 1
        v = c.check_and_act()
        if v != "hold":
            verdicts.append(v)
    return verdicts


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m teller.improve.canary")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo")
    d.add_argument("--out", default=str(EVENTS))
    a = p.parse_args(argv)
    verdicts = demo(Path(a.out))
    print(f"canary: demo wrote {a.out}: {', '.join(verdicts)} (scripted outcomes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
