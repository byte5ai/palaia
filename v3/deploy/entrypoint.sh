#!/usr/bin/env bash
# Container entrypoint: renders the nginx config, starts the hub (internal,
# loopback-only) and the mDNS announcer, then runs nginx (the container's
# only public listener) in the foreground.
#
# Signal handling: this script stays PID 1 (nginx and the hub run as its
# background jobs, never exec'd over it) so SIGTERM/SIGINT from `docker
# stop` / compose can be forwarded to both children, giving the hub its
# `graceful_shutdown_timeout` to drain in-flight requests.
set -euo pipefail

: "${PUBLIC_PORT:=8420}"
: "${CLOUD_PORT:=8422}"
: "${PALAIA_HOST:=127.0.0.1}"
: "${PALAIA_PORT:=8421}"
# Where the cloud entry listens (issue #619). Empty: every address of the
# container's own network, which on Docker's bridge network only the ports
# published with `-p` reach (the installer and compose publish it on the
# host's loopback). On the host network every address is the machine's
# own, the local network included, so the host-network commands set
# PALAIA_CLOUD_BIND=127.0.0.1: only a tunnel on the machine itself
# reaches it, as on every other install path.
: "${PALAIA_CLOUD_BIND:=}"
CLOUD_LISTEN="${PALAIA_CLOUD_BIND:+${PALAIA_CLOUD_BIND}:}${CLOUD_PORT}"
# The tunnel door: the whole hub, for a tunnel on this server. The installer
# publishes it on the server's loopback only. On the host network (where
# PALAIA_CLOUD_BIND is set) a tunnel reaches the private door from loopback
# itself, so this door takes no port of the machine there.
: "${TUNNEL_PORT:=8423}"
TUNNEL_LISTEN="${TUNNEL_PORT}"
[ -z "$PALAIA_CLOUD_BIND" ] || TUNNEL_LISTEN="unix:/tmp/nginx/tunnel.sock"
# Its one local hop: the gateway of Docker's bridge, this container's default
# gateway (the kernel writes it as hex, last byte first).
# On the host network, where Docker's own bridge is in sight, the default
# gateway is the network's router: no hop of palaia's.
TUNNEL_HOP=""
[ -n "$PALAIA_CLOUD_BIND" ] || [ -e "${NET_CLASS:-/sys/class/net}/docker0" ] || TUNNEL_HOP="$(awk '$2 == "00000000" && $3 != "00000000" { print $3; exit }' "${ROUTE_TABLE:-/proc/net/route}" 2>/dev/null || true)"
if [ -n "$TUNNEL_HOP" ]; then
    TUNNEL_HOP="$((16#${TUNNEL_HOP:6:2})).$((16#${TUNNEL_HOP:4:2})).$((16#${TUNNEL_HOP:2:2})).$((16#${TUNNEL_HOP:0:2}))"
else
    TUNNEL_HOP="127.0.0.1"
fi
# The private door's local hop besides loopback. With a tunnel door
# (PALAIA_TUNNEL_DOOR=1, get-palaia.sh) a tunnel has its own way in, and this
# door believes loopback alone. Without one, a tunnel on this server comes in
# here from the bridge's gateway, so the gateway may name the caller. A
# get-palaia.sh from before the setting is known by the port it passes, and
# stays with loopback alone.
if [ -z "${PALAIA_TUNNEL_DOOR:-}" ]; then
    PALAIA_TUNNEL_DOOR=0
    if [ -n "${PALAIA_HUB_HOST_PORT:-}" ] || [ "${PALAIA_INSTALL:-}" = "installer" ]; then
        PALAIA_TUNNEL_DOOR=1
    fi
fi
PRIVATE_HOP="127.0.0.1"
[ "$PALAIA_TUNNEL_DOOR" != "0" ] || PRIVATE_HOP="$TUNNEL_HOP"
export PUBLIC_PORT CLOUD_PORT CLOUD_LISTEN TUNNEL_LISTEN TUNNEL_HOP PRIVATE_HOP PALAIA_HOST PALAIA_PORT

rm -f /tmp/nginx/tunnel.sock
mkdir -p /tmp/nginx/body /tmp/nginx/proxy /tmp/nginx/fastcgi /tmp/nginx/uwsgi /tmp/nginx/scgi
envsubst '${PUBLIC_PORT} ${CLOUD_LISTEN} ${TUNNEL_LISTEN} ${TUNNEL_HOP} ${PRIVATE_HOP} ${PALAIA_HOST} ${PALAIA_PORT}' \
    < /opt/palaia/nginx.conf.template > /tmp/nginx/nginx.conf

pids=()

palaia serve --host "$PALAIA_HOST" --port "$PALAIA_PORT" &
hub_pid=$!
pids+=("$hub_pid")

if [ "${PALAIA_MDNS_ENABLED:-1}" = "1" ]; then
    python /opt/palaia/mdns_announce.py --port "$PUBLIC_PORT" &
    pids+=("$!")
else
    echo "palaia: mDNS announcing disabled (PALAIA_MDNS_ENABLED=0)" >&2
fi

nginx -c /tmp/nginx/nginx.conf -g "daemon off;" &
nginx_pid=$!
pids+=("$nginx_pid")

echo "palaia: channel=${PALAIA_CHANNEL:-edge} deployment=${PALAIA_DEPLOYMENT:-unknown}" >&2

# Issue #568: "ready" only once the hub's own health check answers through
# nginx — the static dashboard answers long before (or without) the hub, so
# a started nginx proves nothing. Bounded; if the hub dies first, the wait
# below ends the container anyway.
(
    for _ in $(seq 1 120); do
        if curl -fsS --max-time 2 "http://127.0.0.1:${PUBLIC_PORT}/api/health" 2>/dev/null \
            | grep -q '"status":"ok"'; then
            echo "palaia: ready — open http://<this-host's-ip>:${PUBLIC_PORT}/ " \
                 "(http://palaia.local:${PUBLIC_PORT}/ if mDNS reaches your LAN; see v3/deploy/README.md)" >&2
            exit 0
        fi
        sleep 1
    done
    echo "palaia: NOT ready — the hub has not answered its health check after 120 s;" \
         "see the lines above." >&2
) &
pids+=("$!")

_term() {
    trap - TERM INT
    for pid in "${pids[@]}"; do
        kill -TERM "$pid" 2>/dev/null || true
    done
}
trap _term TERM INT

# Exit as soon as either the hub or nginx dies, so `restart: unless-stopped`
# actually restarts a half-dead container rather than leaving it limping
# along on whichever process survived.
set +e
wait -n "$hub_pid" "$nginx_pid"
exit_code=$?
set -e
_term
wait 2>/dev/null || true
exit "$exit_code"
