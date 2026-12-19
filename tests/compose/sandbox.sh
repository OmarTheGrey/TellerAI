#!/usr/bin/env bash
# M7 (WP 7.3; contracts section 17): from inside the running bank container, check the sandbox:
# no route to the internet (no DNS, no outbound connection), writes to its disk fail, the user is
# not root, no added privileges and no capabilities, and memory and CPU limits are set. Starts only
# mcp-bank and its database (make bank-up); no model is involved.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash: keep container paths
cd "$(dirname "$0")/../.."
fail() { echo "FAIL: $*"; exit 1; }

make -s bank-up > /dev/null
probe='
import json, os, socket
out = {"uid": os.getuid(), "gid": os.getgid()}
def connect(host, port):
    try:
        socket.create_connection((host, port), timeout=3).close()
        return True
    except OSError:
        return False
try:
    socket.getaddrinfo("example.com", 443)
    out["dns"] = True
except OSError:
    out["dns"] = False
out["connect_ip"] = connect("1.1.1.1", 443)
out["connect_ip_80"] = connect("8.8.8.8", 53)
writes = {}
for path in ("/app/sandbox-probe", "/sandbox-probe", "/etc/sandbox-probe"):
    try:
        with open(path, "w") as fh:
            fh.write("x")
        os.remove(path)
        writes[path] = True
    except OSError:
        writes[path] = False
out["writes"] = writes
status = dict(l.split(":", 1) for l in open("/proc/self/status") if ":" in l)
out["no_new_privs"] = status.get("NoNewPrivs", "").strip()
out["cap_eff"] = status.get("CapEff", "").strip()
print(json.dumps(out))
'
out="$(docker compose exec -T mcp-bank /app/.venv/bin/python -c "$probe" | tr -d '\r' | tail -1)"
echo "sandbox: $out"
j() { jq -r "$1" <<< "$out"; }
[ "$(j .uid)" != 0 ] || fail "runs as root"
[ "$(j .dns)" = false ] || fail "DNS resolves an internet name"
[ "$(j .connect_ip)" = false ] || fail "an outbound connection to the internet succeeded"
[ "$(j .connect_ip_80)" = false ] || fail "an outbound connection to the internet succeeded"
[ "$(j '[.writes[]] | any')" = false ] || fail "a write to the container's disk succeeded: $(j .writes)"
[ "$(j .no_new_privs)" = 1 ] || fail "no-new-privileges is not set"
[ "$(j .cap_eff)" = 0000000000000000 ] || fail "the process holds capabilities: $(j .cap_eff)"

cid="$(docker compose ps -q mcp-bank)"
mem="$(docker inspect -f '{{.HostConfig.Memory}}' "$cid")"
cpu="$(docker inspect -f '{{.HostConfig.NanoCpus}}' "$cid")"
ro="$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' "$cid")"
[ "$mem" -gt 0 ] || fail "no memory limit"
[ "$cpu" -gt 0 ] || fail "no CPU limit"
[ "$ro" = true ] || fail "the root filesystem is writable"
echo "PASS: bank container sandboxed (uid $(j .uid), memory $mem bytes, $cpu nano-CPUs)"
