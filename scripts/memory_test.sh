#!/usr/bin/env bash
# make memory-test: the memory stores against a real, throwaway Postgres (compose service pg-test:
# no host port, data in memory), then the row-level security test in SQL. Always removes it.
# The output is kept in results/memory/memory_test.txt.
set -euo pipefail
cd "$(dirname "$0")/.."

cleanup() { docker compose rm -sf pg-test > /dev/null 2>&1 || true; }
trap cleanup EXIT
mkdir -p results/memory
out=results/memory/memory_test.txt

{
  echo "make memory-test at commit $(git rev-parse --short HEAD) on $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  docker compose up -d --wait pg-test 2>/dev/null
  PSQL=(docker compose exec -T pg-test psql -X -q -U postgres -d teller_test -v ON_ERROR_STOP=1)
  for f in ops/sql/*.sql; do
    "${PSQL[@]}" -f "/sql/$(basename "$f")"
    echo "applied $f"
  done
  "${PSQL[@]}" -t -f /memtests/test_rls.sql
  docker compose run --rm -T -e TELLER_TEST_PG="postgresql://postgres@pg-test:5432/teller_test" \
    dev uv run pytest tests/memory -q -rA 2>/dev/null | grep -E "^(PASSED|FAILED|SKIPPED|ERROR)|passed|failed"
} 2>&1 | tee "$out"
