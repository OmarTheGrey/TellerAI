"""make licenses (WP 10.7): write THIRD_PARTY.md, every pinned dependency with its license.

Runs in the dev image, offline. Versions come from the lock files (uv.lock, web/pnpm-lock.yaml) and
the image pins (compose files and Dockerfiles). Licenses come from the installed packages' own
metadata: the Python environment's dist-info, and each web package's package.json in pnpm's store.
Container images have no package metadata to read, so their licenses are the upstream projects'
published ones, written here and marked as such.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
from collections.abc import Callable, Iterable
from email.message import Message
from importlib import metadata
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "THIRD_PARTY.md"
NOT_INSTALLED = "not installed in the dev image (another platform); license not read"
NOT_STATED = "not stated in the package metadata"
NOT_FOUND = "not found in web/node_modules (run make web-install)"
NOT_INSTALLED_OPTIONAL = (
    "optional, for another platform; not installed in the dev image, license not read"
)

# Upstream licenses of the pinned images. No metadata inside an image says this, so it is written
# here from each project's published license, and THIRD_PARTY.md says so.
IMAGE_LICENSES = {
    "python": "PSF-2.0 (CPython); Debian packages under their own licenses",
    "node": "MIT (Node.js); Debian packages under their own licenses",
    "postgres": "PostgreSQL License",
    "grafana/otel-lgtm": (
        "Apache-2.0 (the image's build); bundles Grafana, Loki, Tempo and Pyroscope (AGPL-3.0), "
        "Prometheus and the OpenTelemetry Collector (Apache-2.0)"
    ),
    "zricethezav/gitleaks": "MIT",
    "rhysd/actionlint": "MIT",
    "ghcr.io/astral-sh/uv": "MIT OR Apache-2.0",
}

CITATIONS = """\
- Yao, S., Shinn, N., Razavi, P. and Narasimhan, K. (2024). τ-bench: A Benchmark for Tool-Agent-User
  Interaction in Real-World Domains. arXiv:2406.12045.
- Barres, V., Dong, H., Ray, S., Si, X. and Narasimhan, K. (2025). τ²-Bench: Evaluating
  Conversational Agents in a Dual-Control Environment. arXiv:2506.07982. The Rho-Bank
  `banking_knowledge` domain, its 698 policy documents and its tasks come from the tau2-bench
  repository (github.com/sierra-research/tau2-bench) at commit
  d92229001ad574251e4696545abcae1e74c3edaf.
- Agrawal, L. A. et al. (2025). GEPA: Reflective Prompt Evolution Can Outperform Reinforcement
  Learning. arXiv:2507.19457. Used through the `gepa` package for the prompt search.
- Shinn, N. et al. (2023). Reflexion: Language Agents with Verbal Reinforcement Learning.
  arXiv:2303.11366. The pattern behind the lessons store.
- Cloud Security Alliance (2025). Agentic AI Threat Modeling Framework: MAESTRO. The threat model's
  layers.
- Cohen, J. (1960). A Coefficient of Agreement for Nominal Scales. Educational and Psychological
  Measurement 20(1). The judge's agreement measure (kappa).
"""


# --- Python ---------------------------------------------------------------------------------


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def license_from_metadata(m: Message) -> str:
    """The license a distribution's metadata states: License-Expression (PEP 639), then a short
    License field, then the license classifiers, then the first line of a long License text."""
    expr = (m.get("License-Expression") or "").strip()
    if expr:
        return expr
    field = (m.get("License") or "").strip()
    if field and "\n" not in field and len(field) <= 80 and field.upper() != "UNKNOWN":
        return field
    classifiers = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or []
                   if c.startswith("License ::")]  # fmt: skip
    if classifiers:
        return " AND ".join(dict.fromkeys(classifiers))
    if field and field.upper() != "UNKNOWN":
        return f"{field.splitlines()[0].strip()[:60]} (text in metadata)"
    return NOT_STATED


def installed_license(name: str) -> str | None:
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return None
    return license_from_metadata(dist.metadata)  # type: ignore[arg-type]


def python_packages(lock: Path, *, project: str) -> list[tuple[str, str]]:
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    pkgs = {(p["name"], p["version"]) for p in data.get("package", []) if p["name"] != project}
    return sorted(pkgs)


def direct_python(pyproject: Path) -> set[str]:
    deps = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["dependencies"]
    return {norm(re.split(r"[\[=<>!~ ;]", d, maxsplit=1)[0]) for d in deps}


def python_rows(
    lock: Path,
    *,
    direct: set[str],
    lookup: Callable[[str], str | None] = installed_license,
    project: str = "teller",
) -> list[tuple[str, str, str, str]]:
    rows = []
    for name, version in python_packages(lock, project=project):
        lic = lookup(name)
        rows.append((name, version, lic or NOT_INSTALLED, "yes" if norm(name) in direct else ""))
    return rows


# --- web ------------------------------------------------------------------------------------


def split_spec(key: str) -> tuple[str, str]:
    """`@scope/name@1.2.3` or `name@1.2.3(peer@x)` -> (name, version)."""
    key = key.split("(", 1)[0]
    at = key.rindex("@")
    return key[:at], key[at + 1 :]


def pnpm_packages(lock: Path) -> tuple[list[tuple[str, str]], set[str]]:
    data = yaml.safe_load(lock.read_text(encoding="utf-8")) or {}
    pkgs = sorted({split_spec(k) for k in (data.get("packages") or {})})
    direct: set[str] = set()
    for imp in (data.get("importers") or {}).values():
        for group in ("dependencies", "devDependencies", "optionalDependencies"):
            direct |= set((imp.get(group) or {}).keys())
    return pkgs, direct


def node_license_field(pkg: dict[str, Any]) -> str:
    lic = pkg.get("license")
    if isinstance(lic, dict):
        lic = lic.get("type")
    if isinstance(lic, str) and lic.strip():
        return lic.strip()
    many = pkg.get("licenses")
    if isinstance(many, list):
        types = [x.get("type") if isinstance(x, dict) else x for x in many]
        types = [t for t in types if isinstance(t, str) and t]
        if types:
            return " OR ".join(types)
    return NOT_STATED


def node_licenses(node_modules: Path) -> dict[tuple[str, str], str]:
    out: dict[tuple[str, str], str] = {}
    store = node_modules / ".pnpm"
    if not store.is_dir():
        return out
    for pj in list(store.glob("*/node_modules/*/package.json")) + list(
        store.glob("*/node_modules/@*/*/package.json")
    ):
        try:
            pkg = json.loads(pj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name, version = pkg.get("name"), pkg.get("version")
        if isinstance(name, str) and isinstance(version, str):
            out.setdefault((name, version), node_license_field(pkg))
    return out


def pnpm_optional(lock: Path) -> set[tuple[str, str]]:
    """Packages pnpm installs only where they fit: platform builds (`os`, `cpu` or `libc` set) and
    snapshots marked optional. On the dev image's platform most of them are absent."""
    data = yaml.safe_load(lock.read_text(encoding="utf-8")) or {}
    out = {split_spec(k) for k, v in (data.get("packages") or {}).items()
           if isinstance(v, dict) and (v.get("os") or v.get("cpu") or v.get("libc"))}  # fmt: skip
    out |= {split_spec(k) for k, v in (data.get("snapshots") or {}).items()
            if isinstance(v, dict) and v.get("optional")}  # fmt: skip
    return out


def web_rows(lock: Path, node_modules: Path) -> list[tuple[str, str, str, str]]:
    pkgs, direct = pnpm_packages(lock)
    found = node_licenses(node_modules)
    optional = pnpm_optional(lock)
    rows = []
    for n, v in pkgs:
        missing = NOT_INSTALLED_OPTIONAL if (n, v) in optional else NOT_FOUND
        rows.append((n, v, found.get((n, v), missing), "yes" if n in direct else ""))
    return rows


def global_node_rows(lib: Path, names: Iterable[str]) -> list[tuple[str, str, str]]:
    rows = []
    for name in names:
        pj = lib / name / "package.json"
        if pj.is_file():
            pkg = json.loads(pj.read_text(encoding="utf-8"))
            rows.append((name, str(pkg.get("version")), node_license_field(pkg)))
    return rows


# --- images ---------------------------------------------------------------------------------


def image_sources(root: Path) -> list[Path]:
    files = [root / "docker-compose.yml", *sorted((root / "ops").glob("compose*.yml"))]
    files += sorted(root.glob("*/Dockerfile")) + sorted((root / "docker").glob("*.Dockerfile"))
    return [f for f in files if f.is_file()]


def images(paths: Iterable[Path]) -> list[tuple[str, str, str]]:
    refs: set[str] = set()
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*image:\s*(\S+)", line) or re.match(r"^FROM\s+(\S+)", line)
            if m:
                refs.add(m.group(1))
    out = set()
    for ref in refs:
        ref, _, digest = ref.partition("@")
        name, _, tag = ref.rpartition(":") if ":" in ref.split("/")[-1] else (ref, "", "")
        if not digest or name.startswith("teller-"):
            continue  # built from this repo, or not a pinned image
        out.add((name, tag, digest))
    return sorted(out)


# --- the file -------------------------------------------------------------------------------


def table(header: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines += ["| " + " | ".join(c.replace("|", "/") for c in r) + " |" for r in rows]
    return "\n".join(lines)


def render(root: Path = ROOT) -> str:
    py = python_rows(root / "uv.lock", direct=direct_python(root / "pyproject.toml"))
    web = web_rows(root / "web" / "pnpm-lock.yaml", root / "web" / "node_modules")
    imgs = [
        (n, t, d, IMAGE_LICENSES.get(n, "not recorded")) for n, t, d in images(image_sources(root))
    ]
    tools = global_node_rows(Path("/usr/local/lib/node_modules"), ["npm", "corepack", "playwright"])
    for pj in sorted(Path("/opt/corepack").glob("v1/pnpm/*/package.json")):
        tools += global_node_rows(pj.parent.parent, [pj.parent.name])
    tools = [("pnpm" if re.fullmatch(r"[\d.]+", n) else n, v, lic) for n, v, lic in tools]
    parts = [
        "# Third-party software",
        "",
        "Generated by `make licenses` (`scripts/licenses.py`); don't edit it by hand. Versions "
        "come from `uv.lock`, `web/pnpm-lock.yaml` and the image pins in the compose files and "
        "Dockerfiles. Licenses come from each installed package's own metadata in the dev image "
        "(the license expression, license field or license classifiers of a Python package; the "
        "`license` field of a web package's `package.json`). They are what the packages declare, "
        "not a legal review.",
        "",
        f"## Python packages (`uv.lock`, {len(py)})",
        "",
        '"Direct" marks the dependencies `pyproject.toml` names; the rest come with them. tau2 is '
        "installed from the pinned tau2-bench commit.",
        "",
        table(("Package", "Version", "License", "Direct"), py),
        "",
        f"## Web app packages (`web/pnpm-lock.yaml`, {len(web)})",
        "",
        '"Direct" marks the packages `web/package.json` names.',
        "",
        table(("Package", "Version", "License", "Direct"), web),
        "",
        f"## Container images ({len(imgs)})",
        "",
        "Pinned by tag and digest. An image carries no package metadata to read, so these licenses "
        "are the upstream projects' published licenses, not read from the image.",
        "",
        table(("Image", "Tag", "Digest", "License"), imgs),
        "",
        "## Tools installed in the dev image",
        "",
        table(("Package", "Version", "License"), tools)
        if tools
        else "Not read: run in the dev image.",
        "",
        "## Citations",
        "",
        CITATIONS,
    ]
    return "\n".join(parts)


def main(argv: list[str] | None = None) -> int:
    text = render()
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"licenses: wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
