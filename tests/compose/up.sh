#!/usr/bin/env bash
# A clean copy (no .env, no key) starts with docker compose up and every service turns healthy.
set -euo pipefail
export MSYS_NO_PATHCONV=1                                            # Git Bash: keep container paths
d=$(mktemp -d); bash scripts/clean_copy.sh "$d"; cd "$d"
if [ -f .env ]; then echo "FAIL: a clean copy has .env"; exit 1; fi    # a clean copy has no key
export COMPOSE_PROJECT_NAME=teller-uptest WEB_PORT=13000 API_PORT=18000 GRAFANA_PORT=13001
trap 'docker compose down -v > /dev/null 2>&1; cd /; rm -rf "$d"' EXIT
docker compose up -d --wait --wait-timeout 900
for s in web api worker mcp-bank postgres lgtm simulator; do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q $s)")" = healthy ]
done
curl -fsS "http://localhost:13001/api/health" > /dev/null             # Grafana on the overridden port
a=$(docker compose exec -T api cat /run/teller-secrets/gate_hmac_key)
[ -n "$a" ]
docker compose restart api > /dev/null
[ "$a" = "$(docker compose exec -T api cat /run/teller-secrets/gate_hmac_key)" ]   # generated once
[ -z "$(docker compose port mcp-bank 8080 2> /dev/null)" ]            # the bank server has no host port
echo "ok: stack starts healthy with no key"
