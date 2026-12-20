#!/usr/bin/env bash
# make capture: screenshots of every screen and the demo video, written to docs/media/
# (web/capture/capture.spec.ts). Same setup as make check-e2e: the stack must be up in replay mode,
#   MODEL_MODE=recorded docker compose up -d --wait
# Replies come from the `e2e` recording set, so no key is used and nothing is spent.
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

for s in web api mcp-bank lgtm; do
  id="$(docker compose ps -q "$s" 2> /dev/null || true)"
  if [ -z "$id" ] || [ "$(docker inspect -f '{{.State.Health.Status}}' "$id")" != healthy ]; then
    echo "capture: service $s is not up and healthy. Start the stack in replay mode first:" >&2
    echo "  MODEL_MODE=recorded docker compose up -d --wait" >&2
    exit 2
  fi
done
mode="$(docker compose exec -T api sh -c 'echo "$MODEL_MODE"' | tr -d '\r')"
# LIVE=1: the api runs live (ops/compose.live-api.yml), paid on row media_capture, reserved first.
if [ "${LIVE:-}" = 1 ]; then
  [ "$mode" = live ] || { echo "capture: LIVE=1 but the api runs in mode '$mode'" >&2; exit 2; }
else
  [ "$mode" = recorded ] || { echo "capture: the api runs in mode '$mode', not recorded; refusing (it would spend money; pass LIVE=1 after make budget-reserve ROW=media_capture)" >&2; exit 2; }
fi
export CAPTURE_MODE="$mode"
# The agent's model as the api resolves it, so the opening caption names the model really used.
CAPTURE_AGENT_MODEL="$(docker compose exec -T api /opt/venv/bin/python -c \
  'from teller.config import Settings; print(Settings().model_for("single"))' | tr -d '\r')"
export CAPTURE_AGENT_MODEL

key="$(docker compose exec -T api cat /run/teller-secrets/operator_password 2> /dev/null || true)"
mkdir -p docs/media build/capture-tmp
docker compose run --rm -T -e E2E_BASE_URL=http://web:3000 -e E2E_OPERATOR_KEY="$key" -e CAPTURE_MODE -e CAPTURE_AGENT_MODEL dev \
  sh -c "cd web && pnpm install --frozen-lockfile --prefer-offline > /dev/null && pnpm exec playwright test --config playwright.capture.config.ts ${GREP:+--grep \"$GREP\"}"
ls -la docs/media
