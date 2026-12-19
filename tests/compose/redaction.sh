#!/usr/bin/env bash
# The planted-data stack test (WP 3.2): a made-up name, phone, e-mail and account number go through a
# scripted conversation and every telemetry exit (tests/compose/plant.py); Tempo, Loki and
# Prometheus are then searched through Grafana's data-source proxy. Expected count: zero. The run
# also checks that the conversation's trace reached Tempo, so a silent exporter can't pass.
set -uo pipefail
cd "$(dirname "$0")/../.."
G="http://localhost:${GRAFANA_PORT:-3001}"
tag="$(LC_ALL=C tr -dc 'a-z' < /dev/urandom | head -c 6)"
export P_NAME="Zorblat Quintavius${tag}" P_PHONE="+1 415 555 0$((100 + RANDOM % 899))"
export P_EMAIL="qz7.${tag}@example.org" P_ACCOUNT="ACC-$((10000 + RANDOM % 89999))-${tag^^}"
out="$(docker compose run --rm -T -e P_NAME -e P_PHONE -e P_EMAIL -e P_ACCOUNT -e PYTHONPATH=/work dev \
  uv run python tests/compose/plant.py 2>&1)" || { echo "$out" | tail -20; echo "FAIL: the planted conversation did not run"; exit 1; }
trace="$(grep -oE 'plant: trace [0-9a-f]{32}' <<< "$out" | awk '{print $3}')"
[ -n "$trace" ] || { echo "$out" | tail -20; echo "FAIL: no trace ID printed"; exit 1; }
echo "planted values: name, phone, e-mail, account (suffix $tag); trace $trace"
uri() { jq -rn --arg q "$1" '$q | @uri'; }
found=0
for i in $(seq 1 24); do curl -fsS "$G/api/datasources/proxy/uid/tempo/api/traces/$trace" > /dev/null 2>&1 && found=1 && break; sleep 5; done
[ "$found" = 1 ] || { echo "FAIL: the planted trace never reached Tempo"; exit 1; }
sleep 10
now="$(date +%s)"; start=$((now - 3600)); hits=0
values=("Zorblat" "$tag" "$P_PHONE" "555 0${P_PHONE: -3}" "$P_EMAIL" "$P_ACCOUNT")
tempo="$(curl -fsS "$G/api/datasources/proxy/uid/tempo/api/traces/$trace")"
ids="$(curl -fsS "$G/api/datasources/proxy/uid/tempo/api/search?limit=50&start=$start&end=$now" | jq -r '.traces[]?.traceID')"
for t in $ids; do tempo+="$(curl -fsS "$G/api/datasources/proxy/uid/tempo/api/traces/$t" 2> /dev/null)"; done
loki="$(curl -fsS "$G/api/datasources/proxy/uid/loki/loki/api/v1/query_range?query=$(uri '{service_name="teller"}')&start=${start}000000000&end=${now}000000000&limit=5000")"
prom="$(curl -fsS "$G/api/datasources/proxy/uid/prometheus/api/v1/series?match%5B%5D=$(uri '{__name__=~"teller_.+"}')&start=$start&end=$now")"
grep -q 'plant' <<< "$loki" || grep -q 'REDACTED' <<< "$loki" || { echo "FAIL: the planted log line never reached Loki"; exit 1; }
for v in "${values[@]}"; do
  for store in tempo loki prom; do
    n="$(grep -oF -- "$v" <<< "${!store}" | wc -l)"
    [ "$n" -eq 0 ] || { echo "FAIL: '$v' found $n times in $store"; hits=$((hits + n)); }
  done
done
echo "planted values found: $hits (Tempo, Loki, Prometheus)"
[ "$hits" -eq 0 ]
