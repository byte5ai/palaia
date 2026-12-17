#!/usr/bin/env bash
# SPEC-603 acceptance: "rootfs inspection assertions green" — loop-mounts a
# built (uncompressed) .img read-only and checks the four things the SPEC
# names: Docker enabled, palaia unit enabled, mDNS on, SSH off — plus the
# port-80 redirect of issue #620, the cloud entry kept on loopback and the
# update button's host updater (issue #783).
# Exits non-zero with a clear reason on the first assertion that fails.
#
# Usage: sudo ./inspect.sh /path/to/palaia-appliance.img
set -euo pipefail

IMG="${1:?usage: inspect.sh <path-to-.img>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
#: Issue #668: the channel this checkout's release runs (release-channel.sh).
CHANNEL="$("${SCRIPT_DIR}/release-channel.sh")"

if [ "$(id -u)" -ne 0 ]; then
    echo "inspect.sh: must run as root (loop devices, mount) — try 'sudo $0 $*'" >&2
    exit 1
fi

WORK="$(mktemp -d)"
ROOTFS="${WORK}/rootfs"
BOOT="${WORK}/boot"
mkdir -p "${ROOTFS}" "${BOOT}"

declare -a CLEANUP_STACK=()
push_cleanup() { CLEANUP_STACK+=("$1"); }
unwind_all() {
    local i cmd
    for ((i = ${#CLEANUP_STACK[@]} - 1; i >= 0; i--)); do
        cmd="${CLEANUP_STACK[i]}"
        eval "${cmd}" || true
    done
    rm -rf "${WORK}"
}
trap unwind_all EXIT

loopdev="$(losetup --find --show -P -r "${IMG}")"
push_cleanup "losetup -d '${loopdev}' 2>/dev/null"

mount -o ro "${loopdev}p2" "${ROOTFS}"
push_cleanup "umount '${ROOTFS}'"
mount -o ro "${loopdev}p1" "${BOOT}"
push_cleanup "umount '${BOOT}'"

fail() {
    echo "inspect.sh: FAIL — $1" >&2
    exit 1
}
pass() {
    echo "inspect.sh: ok — $1"
}

# --- Docker enabled --------------------------------------------------------
if [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/docker.service" ] \
    || [ -L "${ROOTFS}/lib/systemd/system/multi-user.target.wants/docker.service" ]; then
    pass "docker.service is enabled (multi-user.target.wants symlink present)"
else
    fail "docker.service is not enabled — no multi-user.target.wants symlink found"
fi
[ -e "${ROOTFS}/lib/systemd/system/docker.service" ] \
    || fail "docker.service unit file is missing — docker.io did not install correctly"
[ -x "${ROOTFS}/usr/bin/dockerd" ] || [ -x "${ROOTFS}/usr/sbin/dockerd" ] \
    || fail "dockerd binary missing from the image"

# --- palaia unit enabled ----------------------------------------------------
PALAIA_UNIT="${ROOTFS}/etc/systemd/system/palaia.service"
[ -f "${PALAIA_UNIT}" ] || fail "palaia.service unit file is missing"
if [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/palaia.service" ]; then
    pass "palaia.service is enabled (multi-user.target.wants symlink present)"
else
    fail "palaia.service is not enabled — no multi-user.target.wants symlink found"
fi
if grep -q '@PALAIA_CHANNEL@' "${PALAIA_UNIT}"; then
    fail "palaia.service still says @PALAIA_CHANNEL@ — build.sh did not fill in the channel"
fi
grep -qx "Environment=PALAIA_IMAGE=ghcr\.io/byte5ai/palaia:${CHANNEL}" "${PALAIA_UNIT}" \
    || fail "palaia.service does not default to the :${CHANNEL} image of this release"
grep -qxE '[[:space:]]*\$\{PALAIA_IMAGE\}' "${PALAIA_UNIT}" \
    || fail "palaia.service does not run the image PALAIA_IMAGE names"
grep -qx 'EnvironmentFile=-/etc/palaia/palaia.env' "${PALAIA_UNIT}" \
    || fail "palaia.service does not read /etc/palaia/palaia.env, where the update button pins a version"
pass "palaia.service runs ghcr.io/byte5ai/palaia:${CHANNEL}, the release's channel, unless an update pinned a version"

# --- add-on supervisor unit enabled (ADR-008) ------------------------------
ADDONS_UNIT="${ROOTFS}/etc/systemd/system/palaia-addons.service"
[ -f "${ADDONS_UNIT}" ] || fail "palaia-addons.service unit file is missing — add-ons could not run"
[ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/palaia-addons.service" ] \
    || fail "palaia-addons.service is not enabled — add-ons could not run"
grep -qE "^Environment=PALAIA_IMAGE=ghcr\.io/byte5ai/palaia:${CHANNEL}\$" "${ADDONS_UNIT}" \
    || fail "palaia-addons.service does not default to the :${CHANNEL} image"
grep -qE '^[[:space:]]*\$\{PALAIA_IMAGE\} supervisor$' "${ADDONS_UNIT}" \
    || fail "palaia-addons.service does not run the image palaia.service runs"
grep -qx 'EnvironmentFile=-/etc/palaia/palaia.env' "${ADDONS_UNIT}" \
    || fail "palaia-addons.service does not read the version the update button installed"
grep -q -- '-v palaia_addons_control:/run/palaia-addons' "${PALAIA_UNIT}" \
    || fail "palaia.service does not mount the add-on supervisor's control volume"
pass "palaia-addons.service is enabled and runs the same image as palaia.service (:${CHANNEL} by default)"

# --- mDNS on -----------------------------------------------------------------
# The image's own mDNS announcer (v3/deploy/mdns_announce.py) runs inside
# the palaia container and needs the host network to reach the LAN —
# see systemd/palaia.service's own comment. "mDNS on" for this appliance
# means: the unit runs the container with host networking, and nothing in
# the image disables the announcer.
grep -q -- '--network host' "${PALAIA_UNIT}" \
    || fail "palaia.service does not run the container with --network host — mDNS could not reach the LAN"
if grep -rq 'PALAIA_MDNS_ENABLED=0' "${ROOTFS}/etc/systemd/system/" 2>/dev/null; then
    fail "found PALAIA_MDNS_ENABLED=0 — the appliance image must not disable mDNS"
fi
pass "mDNS announcer is on (host networking, not disabled)"

# --- Port 80 redirect (issue #620) -----------------------------------------
# http://palaia.local/ without a port: palaia-http-redirect.service adds a
# kernel redirect of incoming port 80 to the container's 8420 (nftables,
# its own table) unless something else already listens on port 80. It lives
# outside the container, which keeps its hardening untouched.
REDIRECT_UNIT="${ROOTFS}/etc/systemd/system/palaia-http-redirect.service"
REDIRECT_SCRIPT="${ROOTFS}/usr/local/lib/palaia/http-redirect"
[ -f "${REDIRECT_UNIT}" ] || fail "palaia-http-redirect.service unit file is missing — nothing leads port 80 to the hub"
[ -x "${REDIRECT_SCRIPT}" ] || fail "/usr/local/lib/palaia/http-redirect is missing or not executable"
if [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/palaia-http-redirect.service" ]; then
    pass "palaia-http-redirect.service is enabled (multi-user.target.wants symlink present)"
else
    fail "palaia-http-redirect.service is not enabled — no multi-user.target.wants symlink found"
fi
grep -qF 'fib daddr type local tcp dport 80 redirect to :${HUB_PORT}' "${REDIRECT_SCRIPT}" \
    || fail "the http-redirect script no longer redirects incoming port 80"
grep -qx 'HUB_PORT=8420' "${REDIRECT_SCRIPT}" \
    || fail "the http-redirect script does not redirect to the hub's port 8420"
grep -qF "ss -Hltn 'sport = :80'" "${REDIRECT_SCRIPT}" \
    || fail "the http-redirect script no longer checks whether port 80 is taken"
[ -x "${ROOTFS}/usr/sbin/nft" ] || fail "nft is missing from the image — nftables did not install"
[ -x "${ROOTFS}/usr/bin/ss" ] || [ -x "${ROOTFS}/bin/ss" ] || fail "ss is missing from the image"
# Debian's nftables.service loads /etc/nftables.conf, which starts with
# `flush ruleset` — it would wipe Docker's rules and this redirect.
if [ -L "${ROOTFS}/etc/systemd/system/sysinit.target.wants/nftables.service" ] \
    || [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/nftables.service" ]; then
    fail "nftables.service is enabled — its default config flushes the whole ruleset"
fi
# Issue #443: the redirect runs after multi-user.target, which waited for
# Raspberry Pi OS's first-user wizard on tty8 while it was a oneshot: on a
# card written without a user, port 80 stayed closed until someone finished
# it at a keyboard and screen.
grep -qx 'Type=simple' "${ROOTFS}/etc/systemd/system/userconfig.service.d/palaia.conf" 2>/dev/null \
    || fail "userconfig.service.d/palaia.conf is missing — the first-user wizard holds port 80 closed"
pass "port 80 leads to the hub (palaia-http-redirect.service → :8420, nftables.service off, first-user wizard not waited for)"

# --- Cloud entry on loopback only ---------------------------------------------
# On the host network the container's cloud entry (8422) must not listen on
# the Pi's LAN addresses; a tunnel reaches it on loopback.
grep -q -- '-e PALAIA_CLOUD_BIND=127.0.0.1' "${PALAIA_UNIT}" \
    || fail "palaia.service does not keep the cloud entry on loopback (PALAIA_CLOUD_BIND=127.0.0.1)"
grep -q -- '-e PALAIA_INSTALL=pi' "${PALAIA_UNIT}" \
    || fail "palaia.service does not tell the hub it runs on the Pi image (PALAIA_INSTALL=pi)"
pass "the cloud entry listens on loopback only"

# --- Helper for the AI tools (SPEC-701) ----------------------------------------
# The helper runs as the system user palaia-tools, never root, started by its
# socket; the hub gets the socket's folder and its own address.
TOOLS_SOCKET_UNIT="${ROOTFS}/etc/systemd/system/palaia-tools.socket"
TOOLS_SERVICE_UNIT="${ROOTFS}/etc/systemd/system/palaia-tools.service"
[ -f "${ROOTFS}/usr/local/lib/palaia/palaia-tools-helper.py" ] \
    || fail "the helper for the AI tools (/usr/local/lib/palaia/palaia-tools-helper.py) is missing"
[ -f "${TOOLS_SOCKET_UNIT}" ] && [ -f "${TOOLS_SERVICE_UNIT}" ] \
    || fail "palaia-tools.socket or palaia-tools.service is missing"
[ -L "${ROOTFS}/etc/systemd/system/sockets.target.wants/palaia-tools.socket" ] \
    || fail "palaia-tools.socket is not enabled — no sockets.target.wants symlink found"
grep -qx 'User=palaia-tools' "${TOOLS_SERVICE_UNIT}" \
    || fail "palaia-tools.service does not run as the system user palaia-tools"
grep -q '^palaia-tools:' "${ROOTFS}/etc/passwd" || fail "the system user palaia-tools is missing"
grep -q -- '-v /var/lib/palaia-tools:/palaia-tools:ro' "${PALAIA_UNIT}" \
    || fail "palaia.service does not give the hub the helper's socket folder"
pass "the helper for the AI tools is installed (palaia-tools.socket enabled, runs as palaia-tools)"

# --- Backup folder (issue #1057) -----------------------------------------------
# The hub gets a folder of the Pi for the backups it writes by itself, made
# for its user before every start when it is missing.
grep -q -- '-v /var/lib/palaia/backups/palaia:/backups' "${PALAIA_UNIT}" \
    || fail "palaia.service does not give the hub its backup folder (/var/lib/palaia/backups/palaia as /backups)"
grep -q -- 'install -d -m 0700 -o 1000 -g 1000 /var/lib/palaia/backups/palaia' "${PALAIA_UNIT}" \
    || fail "palaia.service does not create the backup folder for the hub's user"
pass "the hub gets its backup folder (/var/lib/palaia/backups/palaia as /backups)"

# --- Update button (issue #783) ----------------------------------------------
# palaia-updater.path watches host/update-request.json in palaia's data
# volume and starts palaia-updater.service (python3, no open port);
# palaia-updater-setup.service writes host/updater.json once palaia runs.
UPDATER="${ROOTFS}/usr/local/lib/palaia/palaia-updater"
[ -f "${UPDATER}" ] || fail "/usr/local/lib/palaia/palaia-updater is missing"
[ -x "${ROOTFS}/usr/bin/python3" ] || fail "python3 is missing from the image — the updater cannot run"
[ -f "${ROOTFS}/etc/palaia/updater.conf" ] || fail "/etc/palaia/updater.conf is missing"
grep -q '"kind": "pi"' "${ROOTFS}/etc/palaia/updater.conf" || fail "updater.conf is not the Pi's"
for unit in palaia-updater.path palaia-updater.service palaia-updater-setup.service; do
    [ -f "${ROOTFS}/etc/systemd/system/${unit}" ] || fail "${unit} is missing"
done
grep -qx 'PathExists=/var/lib/docker/volumes/palaia_home/_data/host/update-request.json' \
    "${ROOTFS}/etc/systemd/system/palaia-updater.path" \
    || fail "palaia-updater.path does not watch palaia_home's host/update-request.json"
for unit in palaia-updater.path palaia-updater.service palaia-updater-setup.service; do
    [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/${unit}" ] \
        || fail "${unit} is not enabled — no multi-user.target.wants symlink found"
done
pass "the update button's host updater is installed and enabled (palaia-updater.path, no open port)"

# --- Every program palaia's units start is in the image ----------------------
# Issue #443: Debian 13 ships the `docker` command apart from the daemon
# (docker-cli, only recommended by docker.io), so an image without it had
# palaia.service and palaia-addons.service fail at every start (203/EXEC)
# while dockerd ran fine. Read from the units the image carries, so a
# program a unit starts later on is checked as well.
for unit in "${ROOTFS}"/etc/systemd/system/palaia*.service; do
    [ -f "${unit}" ] || fail "no palaia unit found under /etc/systemd/system"
    while IFS= read -r program; do
        case "${program}" in
            /*) ;;
            *) fail "$(basename "${unit}") starts '${program}' without an absolute path" ;;
        esac
        [ -x "${ROOTFS}${program}" ] \
            || fail "$(basename "${unit}") starts ${program}, which is not in the image"
    done < <(sed -n -E 's/^Exec[A-Za-z]*=[-@!+:]*([^[:space:]]+).*/\1/p' "${unit}" | sort -u)
done
pass "every program palaia's units start is in the image (the docker command included)"

# --- SSH off -----------------------------------------------------------------
if [ -L "${ROOTFS}/etc/systemd/system/multi-user.target.wants/ssh.service" ] \
    || [ -L "${ROOTFS}/lib/systemd/system/multi-user.target.wants/ssh.service" ]; then
    fail "ssh.service is enabled — the appliance image must ship with SSH off by default"
fi
if [ -e "${BOOT}/ssh" ] || [ -e "${BOOT}/firmware/ssh" ]; then
    fail "found a /boot ssh marker file baked into the image — SSH must not be pre-enabled"
fi
pass "SSH is off (no enabled unit, no /boot ssh marker file)"

echo "inspect.sh: all rootfs assertions passed."
