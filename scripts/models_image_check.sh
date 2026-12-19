#!/usr/bin/env bash
# make models-image-check (decision 144): build the dev and bank-server images under throwaway
# tags, so the shared teller-dev and teller-mcp-bank images other worktrees use are not replaced,
# then show the baked models and run searches in the bank server's image with the network off,
# a read-only disk and its memory limit. Unpaid. Output kept in results/retrieval/image_check.txt.
set -euo pipefail
cd "$(dirname "$0")/.."
retriever="${TELLER_RETRIEVER:-dense}"
out=results/retrieval/image_check.txt
mkdir -p results/retrieval

{
  echo "make models-image-check at commit $(git rev-parse --short HEAD), retriever $retriever"
  docker build -q -t teller-dev-models-check -f docker/dev.Dockerfile docker
  docker run --rm --network none teller-dev-models-check sh -c 'du -sh /opt/models; ls /opt/models'

  docker build -q -t teller-mcp-bank-models-check -f mcp_server/Dockerfile .
  docker run --rm --network none --memory 3g --read-only --tmpfs /tmp \
    -e TELLER_RETRIEVER="$retriever" teller-mcp-bank-models-check /app/.venv/bin/python -c '
import resource, time
from mcp_server.server import search_policy
t = time.monotonic()
for q in ("تجميد بطاقة الخصم", "freeze my debit card", "zzqx vvkw plorb"):
    print(q, "->", [d["id"] for d in search_policy(q, 3)])
print(f"three searches offline in {time.monotonic() - t:.1f} s, peak memory "
      f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")
'
} 2>&1 | tee "$out"
