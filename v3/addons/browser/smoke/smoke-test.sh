#!/bin/bash
# Smoke test for the managed browser image, under the exact runtime posture
# palaia's add-on supervisor applies. Needs only docker; the MCP client runs
# with the image's own node in a second container on the same network.
#
#   v3/addons/browser/smoke/smoke-test.sh <image>
#
# Checks, in order: healthy with a brand-new volume; MCP initialize, tools/list
# and browser_navigate to https://example.com ("Example Domain"); Chromium runs
# before any tool call and is still running after the MCP session ends (the
# owner's screen always shows a browser, issue #493); noVNC page on :6080
# answers 200; neither the VNC port 5900 nor Chromium's DevTools port 9222 is
# reachable from outside; a cookie and localStorage survive `docker restart`
# while the browser is open; `docker stop` takes under 10 s and exits 0;
# browser_run_code_unsafe is not offered. Then site access 'listed'
# (example.com only): example.org is refused as a page and as a request from
# a page, and the policy cannot be changed from inside the container; an empty
# list stops the add-on with a clear message. Cleans up after itself.
set -euo pipefail

IMAGE="${1:?usage: smoke-test.sh <image>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_ID="abr-smoke-$$"
NET="$RUN_ID-net"
VOL="$RUN_ID-data"
NAME="$RUN_ID-browser"
MCP_URL="http://$NAME:8931/mcp"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker volume rm "$VOL" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
}
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; docker logs --tail 40 "$NAME" >&2 || true; exit 1; }
ms() { echo $(( $(date +%s%N) / 1000000 )); }

# A second container on the same network, with the image's node as client.
client() {
  docker run --rm -i --network "$NET" --entrypoint node "$IMAGE" - "$@"
}

wait_healthy() {
  local status
  for _ in $(seq 1 90); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$NAME")
    [[ "$status" == healthy ]] && { echo "health: healthy"; return 0; }
    [[ "$(docker inspect -f '{{.State.Running}}' "$NAME")" == true ]] || fail "container exited"
    sleep 1
  done
  fail "not healthy after 90 s (last status: $status)"
}

docker network create "$NET" >/dev/null
docker volume create "$VOL" >/dev/null

echo "== start under the supervisor's posture (brand-new volume, no published ports)"
docker run -d --name "$NAME" --network "$NET" --init \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  --shm-size 256m --memory 1g --pids-limit 512 \
  -v "$VOL:/data" "$IMAGE" >/dev/null
wait_healthy
owner=$(docker exec "$NAME" stat -c '%u:%g' /data)
[[ "$owner" == 1000:1000 ]] || fail "/data owned by $owner, expected 1000:1000"
echo "/data owner: $owner"

chromium_running() {
  [[ "$(docker exec "$NAME" sh -c 'grep -l /chrome /proc/[0-9]*/cmdline 2>/dev/null | wc -l')" -gt 0 ]]
}

echo "== Chromium is open before any AI app connects"
chromium_running || fail "no Chromium running before the first tool call"

echo "== MCP over streamable HTTP"
client "$MCP_URL" basic < "$HERE/client.mjs" || fail "MCP check"
chromium_running || fail "Chromium closed when the MCP session ended"
echo "Chromium still running after the session ended"

echo "== noVNC, VNC and DevTools exposure"
client "$NAME" <<'EOF' || fail "noVNC/VNC/DevTools check"
const host = process.argv[2];
const net = require('node:net');
(async () => {
  const res = await fetch(`http://${host}:6080/vnc.html`);
  console.log(`GET :6080/vnc.html -> ${res.status}`);
  if (res.status !== 200) process.exit(1);
  for (const port of [5900, 9222]) {
    const reachable = await new Promise((resolve) => {
      const s = net.connect({ host, port, timeout: 3000 });
      s.on('connect', () => { s.destroy(); resolve(true); });
      s.on('error', () => resolve(false));
      s.on('timeout', () => { s.destroy(); resolve(false); });
    });
    console.log(`tcp :${port} from another container -> ${reachable ? 'REACHABLE' : 'refused'}`);
    if (reachable) process.exit(1);
  }
})();
EOF

echo "== profile survives a restart (browser open while restarting)"
probe="smoke$RANDOM"
client "$MCP_URL" set "$probe" < "$HERE/client.mjs" || fail "set state"
browser_procs=$(docker exec "$NAME" sh -c 'grep -l /chrome /proc/[0-9]*/cmdline 2>/dev/null | wc -l')
echo "browser processes running before restart: $browser_procs"
docker restart "$NAME" >/dev/null
wait_healthy
client "$MCP_URL" get "$probe" < "$HERE/client.mjs" || fail "profile did not survive the restart"

echo "== docker stop"
client "$MCP_URL" set "$probe" < "$HERE/client.mjs" >/dev/null || fail "reopen browser"
t0=$(ms)
docker stop -t 10 "$NAME" >/dev/null
took=$(( $(ms) - t0 ))
code=$(docker inspect -f '{{.State.ExitCode}}' "$NAME")
echo "docker stop: ${took} ms, exit code $code"
(( took < 10000 )) || fail "docker stop took ${took} ms"
[[ "$code" == 0 ]] || fail "exit code $code after docker stop"

echo "== site access 'listed' (example.com only)"
docker rm "$NAME" >/dev/null
docker run -d --name "$NAME" --network "$NET" --init \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  --shm-size 256m --memory 1g --pids-limit 512 \
  -e SITE_ACCESS=listed -e ALLOWED_SITES=example.com \
  -v "$VOL:/data" "$IMAGE" >/dev/null
wait_healthy
client "$MCP_URL" listed < "$HERE/client.mjs" || fail "site access check"
for attempt in \
  'echo "{}" > /tmp/chromium-policies/palaia-site-access.json' \
  'echo "{}" > /tmp/chromium-policies/more.json'; do
  if docker exec "$NAME" sh -c "$attempt" 2>/dev/null; then
    fail "the policy could be changed from inside the container: $attempt"
  fi
done
echo "policy directory: read-only from inside the container"
docker rm -f "$NAME" >/dev/null

echo "== site access 'listed' with no website stops the add-on"
out=$(docker run --rm --network "$NET" --init \
  --cap-drop ALL --security-opt no-new-privileges --read-only --tmpfs /tmp \
  -e SITE_ACCESS=listed -v "$VOL:/data" "$IMAGE" 2>&1) && fail "started with an empty list"
grep -q "names no website" <<<"$out" || fail "no clear message for an empty list: $out"
echo "empty list: refused ($(grep -o 'site_access is .*' <<<"$out"))"

echo "PASS"
