"""make licenses (WP 10.7): THIRD_PARTY.md lists every pinned dependency with its license, read
offline from installed package metadata (spec/03-traceability.md section 7)."""

from __future__ import annotations

import json
import re
import tomllib
from email.message import Message
from pathlib import Path

import yaml

from scripts import licenses

ROOT = Path(__file__).resolve().parents[1]


def meta(**fields: str | list[str]) -> Message:
    m = Message()
    for k, v in fields.items():
        for one in v if isinstance(v, list) else [v]:
            m[k.replace("_", "-")] = one
    return m


def test_license_expression_wins() -> None:
    m = meta(License_Expression="Apache-2.0", License="MIT",
             Classifier="License :: OSI Approved :: BSD License")  # fmt: skip
    assert licenses.license_from_metadata(m) == "Apache-2.0"


def test_short_license_field_used() -> None:
    assert licenses.license_from_metadata(meta(License="BSD-3-Clause")) == "BSD-3-Clause"


def test_long_license_text_falls_back_to_classifiers() -> None:
    text = (
        "MIT License\n\nCopyright (c) 2020 Someone\n\nPermission is hereby granted, free of charge"
    )
    m = meta(License=text, Classifier=["Programming Language :: Python",
                                       "License :: OSI Approved :: MIT License"])  # fmt: skip
    assert licenses.license_from_metadata(m) == "MIT License"


def test_long_license_text_without_classifier_names_its_first_line() -> None:
    text = "Apache License\nVersion 2.0, January 2004\n" + "x" * 300
    assert licenses.license_from_metadata(meta(License=text)) == "Apache License (text in metadata)"


def test_no_license_is_said_plainly() -> None:
    assert licenses.license_from_metadata(meta(Name="x")).startswith("not stated")


def test_python_packages_skip_the_project_itself(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(
        'version = 1\n\n[[package]]\nname = "teller"\nversion = "0.1.0"\n'
        'source = { editable = "." }\n\n[[package]]\nname = "scipy"\nversion = "1.18.1"\n'
        'source = { registry = "https://pypi.org/simple" }\n',
        encoding="utf-8",
    )
    assert licenses.python_packages(lock, project="teller") == [("scipy", "1.18.1")]


def test_python_rows_mark_missing_and_direct(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(
        '[[package]]\nname = "scipy"\nversion = "1.18.1"\n\n'
        '[[package]]\nname = "pywin32"\nversion = "311"\n',
        encoding="utf-8",
    )
    found = {"scipy": "BSD-3-Clause"}
    rows = licenses.python_rows(lock, direct={"scipy"}, lookup=found.get, project="teller")
    assert rows[0] == ("pywin32", "311", licenses.NOT_INSTALLED, "")
    assert rows[1] == ("scipy", "1.18.1", "BSD-3-Clause", "yes")


def test_pnpm_packages_and_direct_names(tmp_path: Path) -> None:
    lock = tmp_path / "pnpm-lock.yaml"
    lock.write_text(yaml.safe_dump({
        "lockfileVersion": "9.0",
        "importers": {".": {
            "dependencies": {"next": {"specifier": "15.5.29", "version": "15.5.29(x)"}},
            "devDependencies": {"@types/node": {"specifier": "22", "version": "22"}}}},
        "packages": {"next@15.5.29": {}, "@types/node@22.20.7": {}},
    }), encoding="utf-8")  # fmt: skip
    pkgs, direct = licenses.pnpm_packages(lock)
    assert pkgs == [("@types/node", "22.20.7"), ("next", "15.5.29")]
    assert direct == {"next", "@types/node"}


def test_node_licenses_read_from_pnpm_store(tmp_path: Path) -> None:
    nm = tmp_path / "node_modules"
    cases: list[tuple[str, str, str, object]] = [
        ("next@15.5.29_react@19", "next", "15.5.29", "MIT"),
        ("@types+node@22.20.7", "@types/node", "22.20.7", {"type": "MIT"}),
        ("old@1.0.0", "old", "1.0.0", None),
    ]
    for folder, name, ver, lic in cases:
        d = nm / ".pnpm" / folder / "node_modules" / name
        d.mkdir(parents=True)
        body: dict[str, object] = {"name": name, "version": ver}
        if lic is not None:
            body["license"] = lic
        else:
            body["licenses"] = [{"type": "BSD-2-Clause"}, {"type": "MIT"}]
        (d / "package.json").write_text(json.dumps(body), encoding="utf-8")
    got = licenses.node_licenses(nm)
    assert got[("next", "15.5.29")] == "MIT"
    assert got[("@types/node", "22.20.7")] == "MIT"
    assert got[("old", "1.0.0")] == "BSD-2-Clause OR MIT"


def test_platform_packages_not_installed_are_said_so(tmp_path: Path) -> None:
    lock = tmp_path / "pnpm-lock.yaml"
    lock.write_text(yaml.safe_dump({
        "importers": {".": {}},
        "packages": {"fsevents@2.3.3": {"os": ["darwin"]}, "@emnapi/runtime@1.11.3": {},
                     "lost@1.0.0": {}},
        "snapshots": {"@emnapi/runtime@1.11.3": {"optional": True}, "lost@1.0.0": {}},
    }), encoding="utf-8")  # fmt: skip
    rows = {r[0]: r[2] for r in licenses.web_rows(lock, tmp_path / "node_modules")}
    assert rows["fsevents"] == licenses.NOT_INSTALLED_OPTIONAL
    assert rows["@emnapi/runtime"] == licenses.NOT_INSTALLED_OPTIONAL
    assert rows["lost"] == licenses.NOT_FOUND


def test_images_from_compose_and_dockerfiles(tmp_path: Path) -> None:
    (tmp_path / "docker-compose.yml").write_text(
        "services:\n  a:\n    image: postgres:17.12-alpine3.25@sha256:abc\n"
        "  b:\n    build: .\n    image: teller-web\n",
        encoding="utf-8",
    )
    (tmp_path / "Dockerfile").write_text("FROM node:22@sha256:def AS build\nFROM teller-dev\n")
    got = licenses.images([tmp_path / "docker-compose.yml", tmp_path / "Dockerfile"])
    assert got == [("node", "22", "sha256:def"), ("postgres", "17.12-alpine3.25", "sha256:abc")]


# --- the committed file -----------------------------------------------------------------------


def committed() -> str:
    return (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")


def test_third_party_lists_every_python_package_in_the_lock() -> None:
    text = committed()
    missing = [n for n, v in licenses.python_packages(ROOT / "uv.lock", project="teller")
               if f"| {n} | {v} |" not in text]  # fmt: skip
    assert not missing, f"run make licenses: {missing[:10]}"


def test_third_party_lists_every_web_package_in_the_lock() -> None:
    text = committed()
    pkgs, _ = licenses.pnpm_packages(ROOT / "web" / "pnpm-lock.yaml")
    missing = [f"{n}@{v}" for n, v in pkgs if f"| {n} | {v} |" not in text]
    assert not missing, f"run make licenses: {missing[:10]}"


def test_third_party_lists_every_image() -> None:
    text = committed()
    for name, tag, _ in licenses.images(licenses.image_sources(ROOT)):
        assert f"| {name} | {tag} |" in text, name


def test_third_party_names_the_core_dependencies_and_licenses() -> None:
    text = committed()
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    for spec in deps["dependencies"]:
        name = re.split(r"[\[=<>!~ ]", spec, maxsplit=1)[0].lower()
        assert re.search(rf"^\| {re.escape(name)} \| [^|]+ \| [^|]+ \| yes \|$", text, re.M), name
    for word in ("tau2", "otel-lgtm", "MIT", "Apache", "## Citations"):
        assert word in text
