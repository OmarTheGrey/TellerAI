"""The bank container's sandbox as written in the compose file and its Dockerfile (WP 7.3; contracts
section 17). `tests/compose/sandbox.sh` checks the same from inside the running container."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]


def bank() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    svc: dict[str, Any] = data["services"]["mcp-bank"]
    svc["_networks"] = data["networks"]
    return svc


def test_bank_runs_as_a_non_root_user() -> None:
    svc = bank()
    assert str(svc.get("user", "")).split(":")[0] not in ("", "0", "root")
    docker = (ROOT / "mcp_server" / "Dockerfile").read_text(encoding="utf-8")
    users = [ln.split()[1] for ln in docker.splitlines() if ln.startswith("USER ")]
    assert users and users[-1] not in ("0", "root"), "the image's last USER is not root"


def test_bank_disk_is_read_only_with_no_added_privileges() -> None:
    svc = bank()
    assert svc["read_only"] is True
    assert "no-new-privileges:true" in svc["security_opt"]
    assert svc["cap_drop"] == ["ALL"] and not svc.get("cap_add")
    assert not svc.get("privileged")


def test_bank_has_memory_cpu_and_process_limits() -> None:
    svc = bank()
    assert svc["mem_limit"] and float(svc["cpus"]) > 0 and int(svc["pids_limit"]) > 0


def test_bank_is_only_on_the_internal_network() -> None:
    svc = bank()
    assert svc["networks"] == ["back"]
    assert svc["_networks"]["back"].get("internal") is True
    assert not svc.get("ports"), "no host port"
