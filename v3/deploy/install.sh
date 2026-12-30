#!/usr/bin/env bash
# palaia v3 — optional convenience installer.
#
# This script is never required: two `docker run` commands (see README.md)
# are the actual install. The first starts the hub; the second starts the
# add-on supervisor, the only palaia container with the docker socket, which
# lets palaia run the add-ons you install from its store (ADR-008). This
# just wraps both with a couple of sanity checks (Docker present and running)
# and prints the URL to open at the end, for anyone who would rather paste one
# command than read the README.
set -euo pipefail

# The default image is the `stable` channel, the newest release.
# server/tests/test_version_drift.py keeps this line in step with v3/VERSION;
# the Pi image takes its channel from it too (pi-image/release-channel.sh).
DEFAULT_CHANNEL="stable"
IMAGE="${PALAIA_IMAGE:-ghcr.io/byte5ai/palaia:${PALAIA_CHANNEL:-$DEFAULT_CHANNEL}}"
CONTAINER_NAME="${PALAIA_CONTAINER_NAME:-palaia}"
PORT="${PALAIA_INSTALL_PORT:-8420}"
# The cloud entry's port on this computer, named as in get-palaia.sh.
CLOUD_PORT="${PALAIA_CLOUD_PORT:-8422}"
# The hub's internal port. On Linux it is a port of this computer too.
HUB_PORT="${PALAIA_HUB_PORT:-8421}"
VOLUME="${PALAIA_VOLUME:-palaia_home}"
# The add-on supervisor and the volume it shares with the hub, named as in
# get-palaia.sh.
ADDONS_CONTAINER="${CONTAINER_NAME}-addons"
CONTROL_VOLUME="${CONTAINER_NAME}_addons_control"

if ! command -v docker >/dev/null 2>&1; then
    echo "palaia install: Docker is required but was not found on PATH." >&2
    echo "  Install it from https://docs.docker.com/get-docker/ and re-run this script." >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo "palaia install: Docker is installed but not reachable (daemon not running," >&2
    echo "  or this user lacks permission to talk to it — try 'sudo' or add yourself" >&2
    echo "  to the 'docker' group)." >&2
    exit 1
fi

echo "palaia install: pulling ${IMAGE} ..."
docker pull "${IMAGE}"

if docker inspect "${CONTAINER_NAME}" >/dev/null 2>&1; then
    echo "palaia install: a container named '${CONTAINER_NAME}' already exists."
    echo "  Remove it first (docker rm -f ${CONTAINER_NAME}) or set PALAIA_CONTAINER_NAME" >&2
    echo "  to a different name, then re-run this script." >&2
    exit 1
fi

if docker inspect "${ADDONS_CONTAINER}" >/dev/null 2>&1; then
    echo "palaia install: a container named '${ADDONS_CONTAINER}' already exists."
    echo "  Remove it first (docker rm -f ${ADDONS_CONTAINER}) or set PALAIA_CONTAINER_NAME" >&2
    echo "  to a different name, then re-run this script." >&2
    exit 1
fi

# The network (README.md, "Quick start" and "mDNS"). On Linux the container
# runs on the host network, so its palaia.local announcement reaches the
# other devices on this network; the cloud entry then stays on loopback
# (PALAIA_CLOUD_BIND), where only a tunnel on this machine reaches it.
# Docker Desktop (macOS, Windows, and Docker Desktop on Linux) runs
# containers inside a virtual machine, whose host network is not yours:
# there the ports are published instead, and the name cannot work.
if docker info --format '{{.OperatingSystem}}' 2>/dev/null | grep -qi 'docker desktop'; then
    DESKTOP=1
    # 8422 is the cloud entry, for a tunnel on this computer only (#1395).
    NETWORK_ARGS=(-p "${PORT}:8420" -p "127.0.0.1:${CLOUD_PORT}:8422"
        -e "PALAIA_CLOUD_HOST_PORT=${CLOUD_PORT}")
else
    DESKTOP=0
    NETWORK_ARGS=(--network host -e PALAIA_CLOUD_BIND=127.0.0.1)
    # On the host network nothing is mapped: the hub itself listens on PORT.
    [ "${PORT}" = "8420" ] || NETWORK_ARGS+=(-e "PUBLIC_PORT=${PORT}")
    [ "${CLOUD_PORT}" = "8422" ] \
        || NETWORK_ARGS+=(-e "CLOUD_PORT=${CLOUD_PORT}" -e "PALAIA_CLOUD_HOST_PORT=${CLOUD_PORT}")
    [ "${HUB_PORT}" = "8421" ] || NETWORK_ARGS+=(-e "PALAIA_PORT=${HUB_PORT}")
fi

# A port another program holds (#1431): said before anything is started. A
# hub whose port is taken does not start, but its container stays behind and
# stops the next run of this script. Each port is opened the way the hub
# opens it, by a container that ends at once.
port_works() {
    docker run --rm -p "$1" --entrypoint true "${IMAGE}" >/dev/null || {
        echo "palaia install: Docker cannot open port $2 on this computer (its message is above)." >&2
        echo "  If another program or another palaia uses it, set $3 to a free port," >&2
        echo "  for example $3=$4, then re-run this script." >&2
        exit 1
    }
}
if [ "${DESKTOP}" = "1" ]; then
    port_works "${PORT}:8420" "${PORT}" PALAIA_INSTALL_PORT 8430
    port_works "127.0.0.1:${CLOUD_PORT}:8422" "${CLOUD_PORT}" PALAIA_CLOUD_PORT 8432
fi

# PALAIA_INSTALL=docker tells the hub it was started with README.md's two
# commands, which the dashboard then shows when an update is due (#822). Only
# when this run is those commands as written: with another name, port, volume
# or image they would start a different palaia, so the hub is not told and
# links the update guide instead.
INSTALL_KIND_ARGS=()
if [ "${CONTAINER_NAME}" = "palaia" ] && [ "${PORT}" = "8420" ] && [ "${CLOUD_PORT}" = "8422" ] \
    && [ "${HUB_PORT}" = "8421" ] && [ "${VOLUME}" = "palaia_home" ] \
    && [ "${IMAGE#ghcr.io/byte5ai/palaia:}" != "${IMAGE}" ]; then
    INSTALL_KIND_ARGS=(-e PALAIA_INSTALL=docker)
fi

echo "palaia install: starting ${CONTAINER_NAME} on port ${PORT} ..."
# The hardening flags mirror docker-compose.yml's `security_opt`/`cap_drop`/
# `read_only`/`tmpfs` block (SPEC-502) — the one-liner and the compose file
# must not give different containers different postures. See that file for
# why each one is safe here. The `+` form expands an empty array under
# `set -u` in bash 3.2 too (macOS).
docker run -d \
    --name "${CONTAINER_NAME}" \
    "${NETWORK_ARGS[@]}" \
    ${INSTALL_KIND_ARGS[@]+"${INSTALL_KIND_ARGS[@]}"} \
    -v "${VOLUME}:/data" \
    -v "${CONTROL_VOLUME}:/run/palaia-addons" \
    --restart unless-stopped \
    --security-opt no-new-privileges:true \
    --cap-drop ALL \
    --read-only \
    --tmpfs /tmp \
    --tmpfs /run \
    "${IMAGE}"

# The add-on supervisor (ADR-008): the same flags as get-palaia.sh's
# run_addons. It is the only container with the docker socket and it has no
# network; the hub shares only the control volume with it and never gets the
# socket. Its health check is its own (the image's checks the hub over HTTP,
# which a container without a network never passes).
echo "palaia install: starting ${ADDONS_CONTAINER} ..."
docker run -d \
    --name "${ADDONS_CONTAINER}" \
    --entrypoint palaia \
    --workdir / \
    --user 0:0 \
    --network none \
    -v /var/run/docker.sock:/var/run/docker.sock \
    -v "${CONTROL_VOLUME}:/run/palaia-addons" \
    -e PALAIA_HUB_CONTAINER="${CONTAINER_NAME}" \
    --health-cmd 'grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix' \
    --health-interval 30s \
    --health-timeout 5s \
    --health-start-period 10s \
    --health-retries 3 \
    --restart unless-stopped \
    --security-opt no-new-privileges:true \
    --cap-drop ALL \
    --cap-add CHOWN \
    --read-only \
    --tmpfs /tmp \
    "${IMAGE}" supervisor

echo ""
if [ "${DESKTOP}" = "1" ]; then
    echo "palaia is starting. Open http://localhost:${PORT}/ in your browser."
    echo "  (Docker Desktop keeps containers off your network, so the palaia.local"
    echo "   name cannot reach your other devices — see v3/deploy/README.md, \"mDNS\".)"
else
    LAN_IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") { print $(i + 1); exit }}' || true)"
    [ -n "${LAN_IP}" ] || LAN_IP="<this machine's address>"
    echo "palaia is starting. Open it in your browser:"
    echo "  http://palaia.local:${PORT}/     (from any device on this network)"
    echo "  http://localhost:${PORT}/        (on this machine)"
    echo "  http://${LAN_IP}:${PORT}/  (if the name does not resolve —"
    echo "                                     some networks block it; see v3/deploy/README.md)"
fi
echo ""
echo "Follow startup logs with: docker logs -f ${CONTAINER_NAME}"
