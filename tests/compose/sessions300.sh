#!/usr/bin/env bash
# The traffic must-have on a clean copy (no .env, no key): one `docker compose up`, then wait until
# Prometheus (through Grafana) counts the simulator's sessions. The simulator service replays the
# recorded traffic set (320 sessions, 80 with an injected fault) into the monitoring stack by itself.
# Prints "RESULT ok: N sessions visible in Prometheus" when N >= 300 (decision 214).
set -uo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/../.."
d=$(mktemp -d); chmod 755 "$d"
bash scripts/clean_copy.sh "$d"; cd "$d"
[ -f .env ] && { echo "FAIL: clean copy has .env"; exit 1; }
export COMPOSE_PROJECT_NAME=teller-must300 WEB_PORT=14000 API_PORT=19000 GRAFANA_PORT=14001
trap 'docker compose down -v > /dev/null 2>&1; cd /; rm -rf "$d"' EXIT
t0=$SECONDS
docker compose up -d --wait --wait-timeout 1200 || { docker compose ps -a; exit 1; }
echo "stack healthy after $((SECONDS - t0))s"
docker compose ps --format '{{.Service}} {{.State}} {{.Health}}'
G=http://localhost:14001
auth=()
curl -fsS "$G/api/search?limit=1" > /dev/null 2>&1 || auth=(-u admin:admin)
uid=$(curl -fsS "${auth[@]}" "$G/api/datasources" | jq -r '[.[] | select(.type=="prometheus")][0].uid')
q() { curl -fsS "${auth[@]}" "$G/api/datasources/proxy/uid/$uid/api/v1/query" --data-urlencode "query=$1" -G; }
n=0
while [ $((SECONDS - t0)) -lt 2400 ]; do
  n=$(q 'sum(teller_conversations_total)' | jq -r '[.data.result[]?.value[1]|tonumber]|add // 0|floor')
  echo "t=$((SECONDS - t0))s conversations=$n"
  [ "$n" -ge 320 ] && break
  sleep 30
done
echo "== simulator /healthz"
docker compose exec -T simulator /opt/venv/bin/python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8080/healthz').read().decode())"
echo "== conversations by outcome"
q 'sum by (outcome) (teller_conversations_total)' | jq -c '[.data.result[] | {(.metric.outcome // "none"): .value[1]}]'
echo "== tool calls by status"
q 'sum by (status) (teller_tool_calls_total)' | jq -c '[.data.result[] | {(.metric.status // "none"): .value[1]}]'
echo "== gate decisions by decision"
q 'sum by (decision) (teller_gate_decisions_total)' | jq -c '[.data.result[] | {(.metric.decision // "none"): .value[1]}]'
echo "== metric names starting teller_"
curl -fsS "${auth[@]}" "$G/api/datasources/proxy/uid/$uid/api/v1/label/__name__/values" | jq -r '.data[] | select(startswith("teller_"))' | sed 's/_bucket$\|_count$\|_sum$//' | sort -u | tr '\n' ' '; echo
echo "== alert rules state"
curl -fsS "${auth[@]}" "$G/api/prometheus/grafana/api/v1/rules" | jq -c '[.data.groups[].rules[] | {name, state}]'
[ "$n" -ge 300 ] && echo "RESULT ok: $n sessions visible in Prometheus" || { echo "RESULT FAIL: only $n"; exit 1; }
