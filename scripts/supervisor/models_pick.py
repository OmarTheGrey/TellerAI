"""make models-pick: check the fixed model assignment against OpenRouter, probe each model once,
then write the variables to .env and docs/decisions/101-model-ids.md. Writes nothing on failure.

The probe calls OpenRouter's chat completions directly (stdlib urllib, max_tokens 1) under the
protected budget row `models_probe` (controller ruling for M0 Task 8).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from teller.envfile import read as read_env

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE_URL = "https://openrouter.ai/api/v1/models"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
LIST_VARS = ("TELLER_MODELS_COMPARE", "TELLER_MODEL_LABELERS")


class MissingModel(Exception):
    """A wanted model isn't usable as configured. Never answered with a substitute."""

    def __init__(self, model_id: str, reason: str) -> None:
        self.model_id = model_id
        self.reason = reason
        super().__init__(f"{model_id}: {reason}")


def _ids(value: str | list[str]) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value]
    return [v.strip() for v in str(value).split(",") if v.strip()]


def assign(catalogue: list[dict[str, Any]], wanted: dict[str, str]) -> dict[str, str]:
    """Check every wanted ID and return the variables with LiteLLM IDs."""
    by_id = {str(m.get("id")): m for m in catalogue}
    out: dict[str, str] = {}
    for var, value in wanted.items():
        litellm_ids = []
        for model_id in _ids(value):
            if model_id.endswith(":free"):
                raise MissingModel(model_id, "free variants are refused")
            entry = by_id.get(model_id)
            if entry is None:
                raise MissingModel(model_id, "not in OpenRouter's catalogue")
            if "tools" not in (entry.get("supported_parameters") or []):
                raise MissingModel(model_id, "does not list tools in supported_parameters")
            litellm_ids.append(f"openrouter/{model_id}")
        if not litellm_ids:
            raise MissingModel(var, "no model configured")
        out[var] = ",".join(litellm_ids)
    return out


def http_json(url: str, body: dict[str, Any] | None = None, key: str = "") -> Any:
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def probe(model_id: str, key: str) -> float | None:
    """One tiny request. Returns its cost in dollars, or None when OpenRouter reports none."""
    try:
        reply = http_json(
            CHAT_URL,
            {
                "model": model_id,
                "messages": [{"role": "user", "content": "ok"}],
                "max_tokens": 1,
                "usage": {"include": True},  # ask OpenRouter to report the cost
            },
            key,
        )
    except urllib.error.HTTPError as e:
        raise MissingModel(model_id, f"probe failed with HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise MissingModel(model_id, f"OpenRouter unreachable ({e})") from None
    if not reply.get("choices"):
        raise MissingModel(model_id, "probe returned no choices")
    usage = reply.get("usage") or {}
    return float(usage["cost"]) if usage.get("cost") is not None else None


def budget(*args: str) -> int:
    cmd = [sys.executable, str(ROOT / "scripts" / "budget.py"), *args]
    return subprocess.run(cmd, check=False).returncode


_NAME = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def with_values(text: str, values: dict[str, str]) -> str:
    """The .env text with each name in `values` set on one plain line, in place of every line that
    set it (any form); other lines kept as they are, minus CR. Same rule as env_set.sh."""
    out, done = [], set()
    lines = text.replace("\r", "").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    for line in lines:
        m = _NAME.match(line)
        if m and m.group(1) in values:
            if m.group(1) not in done:
                out.append(f"{m.group(1)}={values[m.group(1)]}")
                done.add(m.group(1))
            continue
        out.append(line)
    out += [f"{k}={v}" for k, v in values.items() if k not in done]
    return "\n".join(out) + "\n"


def decision_text(picked: dict[str, str], distinct: list[str], catalogue: list[Any]) -> str:
    by_id = {m["id"]: m for m in catalogue}
    today = datetime.now(UTC).date().isoformat()
    lines = [
        "# 101: Model IDs",
        "",
        f"Written by `make models-pick` on {today}. Each ID was found in OpenRouter's catalogue "
        "with `tools` among its supported parameters, and answered one probe request.",
        "",
        "| Variable | LiteLLM ID |",
        "| --- | --- |",
        *[f"| `{var}` | `{value}` |" for var, value in picked.items()],
        "",
        "| OpenRouter ID | canonical_slug | Prompt $/token | Completion $/token |",
        "| --- | --- | --- | --- |",
    ]
    for model_id in distinct:
        m = by_id[model_id]
        price = m.get("pricing") or {}
        lines.append(
            f"| `{model_id}` | `{m.get('canonical_slug', '')}` | {price.get('prompt', '')} "
            f"| {price.get('completion', '')} |"
        )
    return "\n".join(lines) + "\n"


def write_both(env_path: Path, env_text: str, decision_path: Path, decision: str) -> None:
    """Write both files through temp files beside them, then move them into place."""
    decision_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_env = env_path.with_name(env_path.name + ".models-pick.tmp")
    tmp_dec = decision_path.with_name(decision_path.name + ".tmp")
    try:
        tmp_env.write_text(env_text, encoding="utf-8", newline="\n")
        tmp_dec.write_text(decision, encoding="utf-8", newline="\n")
        os.replace(tmp_env, env_path)
        os.replace(tmp_dec, decision_path)
    finally:
        tmp_env.unlink(missing_ok=True)
        tmp_dec.unlink(missing_ok=True)


def main(env_path: Path | None = None, decision_path: Path | None = None) -> int:
    env_path = env_path or ROOT / ".env"
    decision_path = decision_path or ROOT / "docs" / "decisions" / "101-model-ids.md"
    key = read_env(env_path).get("OPENROUTER_API_KEY", "")
    if not key:
        print("models-pick: OPENROUTER_API_KEY is not set; nothing written", file=sys.stderr)
        return 1
    wanted = yaml.safe_load((ROOT / "scripts" / "supervisor" / "models.yaml").read_text())
    try:
        catalogue = http_json(CATALOGUE_URL)["data"]
        picked = assign(catalogue, wanted)
    except MissingModel as e:
        print(f"models-pick: {e}; nothing written", file=sys.stderr)
        return 1
    except (urllib.error.URLError, TimeoutError, KeyError) as e:
        print(f"models-pick: could not read OpenRouter's catalogue ({e}); nothing written")
        return 1
    distinct = sorted({i for v in wanted.values() for i in _ids(v)})
    n = str(len(distinct))
    if budget("reserve", "--row", "models_probe", "--conversations", n) != 0:
        print("models-pick: the budget refused the probe; nothing written", file=sys.stderr)
        return 1
    spent, unknown_cost, failure = 0.0, False, ""
    try:
        for model_id in distinct:
            cost = probe(model_id, key)
            if cost is None:
                unknown_cost = True
            else:
                spent += cost
    except MissingModel as e:
        failure = str(e)
    finally:
        if unknown_cost:
            usd, note = "reserved", "OpenRouter reported no usage.cost for at least one probe"
        else:
            usd, note = f"{spent:.6f}", ""
        recorded = budget(
            "record", "--row", "models_probe", "--usd", usd, "--conversations", n, "--note", note
        )
        released = budget("release", "--row", "models_probe")
    if failure:
        print(f"models-pick: {failure}; nothing written", file=sys.stderr)
        return 1
    if recorded != 0 or released != 0:
        print("models-pick: the budget ledger refused the record or release; nothing written")
        return 1
    env_text = env_path.read_text(encoding="utf-8", errors="replace")
    write_both(
        env_path,
        with_values(env_text, picked),
        decision_path,
        decision_text(picked, distinct, catalogue),
    )
    print("models-pick: wrote " + ", ".join(picked) + " and " + decision_path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
