#!/usr/bin/env bash
# A clean copy (no .env, no key) starts with docker compose up and every service turns healthy.
set -euo pipefail
export MSYS_NO_PATHCONV=1                                            # Git Bash: keep container paths
d=$(mktemp -d); chmod 755 "$d"  # mktemp makes it 0700; the worker (uid 10002) mounts it whole
bash scripts/clean_copy.sh "$d"; cd "$d"
if [ -f .env ]; then echo "FAIL: a clean copy has .env"; exit 1; fi    # a clean copy has no key
export COMPOSE_PROJECT_NAME=teller-uptest WEB_PORT=13000 API_PORT=18000 GRAFANA_PORT=13001
trap 'docker compose down -v > /dev/null 2>&1; cd /; rm -rf "$d"' EXIT
if ! docker compose up -d --wait --wait-timeout 900; then
  docker compose ps -a
  for s in $(docker compose ps -a --format '{{.Service}} {{.Health}}' | awk '$2 != "healthy" {print $1}'); do
    echo "== logs: $s"; docker compose logs --tail 60 "$s"
  done
  exit 1
fi
for s in web api worker mcp-bank postgres lgtm simulator; do
  [ "$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q $s)")" = healthy ]
done
curl -fsS "http://localhost:13001/api/health" > /dev/null             # Grafana on the overridden port
for s in "web 3000" "api 8000" "lgtm 3000"; do                        # host ports bind to loopback only
  set -- $s
  case "$(docker compose port "$1" "$2" | tr -d '\r')" in 127.0.0.1:*) ;; *) echo "FAIL: $1 is published beyond 127.0.0.1"; exit 1 ;; esac
done
names="postgres_password gate_hmac_key operator_password hook_secret"
read_all() { for n in $names; do docker compose exec -T api cat "/run/teller-secrets/$n"; echo; done; }
first="$(read_all)"
for v in $first; do [[ "$v" =~ ^[0-9a-f]{64}$ ]] || { echo "FAIL: a generated secret is not 64 hex characters"; exit 1; }; done
[ "$(wc -w <<< "$first")" = 4 ]
docker compose run --rm init-secrets > /dev/null 2>&1                  # running the generator again...
docker compose restart api > /dev/null
[ "$first" = "$(read_all)" ]                                          # ...changes nothing: generated once
[ -z "$(docker compose port mcp-bank 8080 2> /dev/null)" ]            # the bank server has no host port
echo "ok: stack starts healthy with no key"
