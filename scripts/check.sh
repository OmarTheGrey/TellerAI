#!/usr/bin/env bash
# What `make check` runs inside the dev image. A suite whose folder doesn't exist yet is skipped.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run ruff check
uv run ruff format --check
if [ -d src ]; then uv run mypy src $( [ -d mcp_server ] && echo mcp_server ); else echo "skip: mypy (no src/ yet)"; fi
if [ -d tests ]; then uv run pytest -q -m "not slow and not paid" -n 3 --dist loadfile; else echo "skip: pytest (no tests/ yet)"; fi
