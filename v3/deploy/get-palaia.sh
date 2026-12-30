#!/bin/sh
# palaia v3 — universal one-command installer.
#
#   curl -fsSL https://get.palaia.ai | sh
#
# Works on any Linux server you can log in to (Ubuntu and Debian tested), new
# or already in use: it installs Docker and Tailscale only if they are missing,
# joins your private network (tailnet) unless the server is on one already, and
# starts the hub bound to the tailnet address only — never the public internet.
# Plain POSIX sh, so `| sh` and `| bash` both work. Safe to run again: it keeps
# your data, its ports and its name, and replaces only the palaia container.
#
# Beside other services (issue #706) palaia moves aside, never they: it shares
# Docker and the server's Tailscale connection and name, adds only Serve and
# Funnel entries and firewall rules of its own, and stops with a free port to
# use when its own is taken. It never stops, resets or deletes anything else.
# Before the install it notes what else runs here and, at the end, says
# whether all of that is still as it was.
#
# It installs the newest release of palaia (while there is none yet, the
# newest test version, and says so) and a small update helper, so the
# dashboard's "Update now" button works: a systemd path unit that watches
# for an update request in palaia's data folder and a one-shot service that
# runs this installer for the requested version (no open port).
#
# palaia gets a folder of this server for the backups it can write by itself:
# /var/lib/palaia/backups/<container name> here, /backups for palaia (a
# backup target with `path: /backups` in its config.yaml), kept on every run.
#
# The install runs on the server on its own: closing the window or SSH
# session that started it, a dropped connection or a laptop going to sleep
# does not stop it. This command shows its progress while it runs; the same
# lines go to /var/log/palaia-install.log, which only root can read. Running
# the command again while an install is still running starts no second one:
# it shows that one's progress from its start and ends with it.
#
# Joining the tailnet: without a key it opens a one-time setup page
# (http://<server>:8420/, protected by the code it prints, or by
# PALAIA_SETUP_CODE) where you log in to Tailscale in the browser. The same page
# offers cloud access: Tailscale Funnel then forwards palaia's AI-connection
# endpoints, and nothing else, so ChatGPT and Claude can reach it over HTTPS.
#
# Options (environment variables):
#   PALAIA_SETUP_CODE=XXXX-XXXX-XXXX  code for the setup page (else made up)
#   PALAIA_TSKEY_FILE=/path           join with an auth key read from this file;
#                                     the file is deleted afterwards
#   PALAIA_CLOUD=0                    set up no cloud access (Funnel); later
#                                     runs and updates set none up either,
#                                     until PALAIA_CLOUD=1. Cloud access set
#                                     up before stays: choosing Private in
#                                     the dashboard keeps AI apps out
#   PALAIA_TS_HOSTNAME=name           palaia's name in your tailnet (default:
#                                     palaia); a server already on a tailnet
#                                     keeps the name it has there
#   PALAIA_INSTALL_PORT=8420          palaia's port: its setup page and dashboard
#   PALAIA_CLOUD_PORT=8422            its cloud entry, on 127.0.0.1 only
#   PALAIA_CHECK=1                    only look: say what runs on this server and
#                                     what palaia would share or change, and
#                                     whether the server is new (its `server:`
#                                     line); changes nothing
#   PALAIA_HARDEN=prepare|keyonly|close|confirm|undo
#                                     secure a new server, one step per run,
#                                     only after the person agreed (issue #823;
#                                     the install guide runs them in order):
#                                     prepare  automatic security updates,
#                                              fail2ban, and the firewall on:
#                                              Tailscale, its port 41641/udp
#                                              and SSH; with their own account
#                                              (PALAIA_HARDEN_USER, in the sudo
#                                              group) and their public key
#                                              (PALAIA_HARDEN_KEY, also put on
#                                              the provider's account, whose
#                                              password stays), both or neither
#                                     keyonly  once that account has a password
#                                              (`sudo passwd <account>`) and
#                                              logged in with its key: SSH by
#                                              key only, still open to the
#                                              internet
#                                     close    only if the person wants it, once
#                                              that account logged in over
#                                              Tailscale: SSH no longer open to
#                                              the internet; undone after 10
#                                              minutes unless confirmed
#                                     confirm  after a login of that account
#                                              over Tailscale: keeps it so
#                                     undo     what the 10-minute timer runs
#   PALAIA_FRESH=1                    start palaia from scratch: back up its data
#                                     to /var/backups/palaia/, then delete it
#   PALAIA_CHANNEL=stable|beta|edge   stable (default): the newest release;
#                                     beta: the newer of the newest release
#                                     and the newest test version
#   PALAIA_NO_TAILSCALE=1             LAN/local without Tailscale (binds 0.0.0.0)
#   PALAIA_TS_LOGIN_SERVER=URL        a self-hosted control server (Headscale)
#   PALAIA_FIREWALL=on                switch an inactive ufw on (SSH stays open)
#   PALAIA_NO_AI_TOOLS=1              no helper for the AI tools on this server
#                                     (palaia can still use an API key); one an
#                                     earlier run installed is removed. Later
#                                     runs keep it so until PALAIA_NO_AI_TOOLS=0
# A key in PALAIA_TSKEY still works but lands in your shell history; prefer
# the file. The key never appears in a command line: Tailscale reads the file.
set -eu
# pipefail where the shell has it (bash, ksh, newer dash); plain sh carries on.
# shellcheck disable=SC3040
(set -o pipefail) 2>/dev/null && set -o pipefail

log()  { echo "palaia: $*"; }
err()  { echo "palaia: ERROR: $*" >&2; }
die()  { err "$@"; exit 1; }

SUDO=""
[ "$(id -u)" = "0" ] || SUDO="sudo"

# --- Run the install on its own (issue #646) ----------------------------------
# `ssh server 'curl … | sh'` gives the installer no terminal: when that
# session ends (a timeout, a dropped connection, a laptop going to sleep), no
# hang-up signal arrives, but the next line written to the closed connection
# kills the shell, often before its clean-up runs. So this part only starts
# the install and shows it: the install itself (the text between the
# PALAIA_INSTALLER lines below) is saved to INSTALLER_FILE and runs as root
# in a service of its own (systemd-run; setsid where systemd is missing),
# with no terminal and its output going to INSTALL_LOG. INSTALL_PID names it
# while it runs, INSTALL_STATUS holds its exit status afterwards.
INSTALLER_FILE="/opt/palaia/installer.sh"
INSTALL_LOG="/var/log/palaia-install.log"
INSTALL_ENV="/run/palaia-install.env"
INSTALL_PID="/run/palaia-install.pid"
INSTALL_STATUS="/run/palaia-install.status"
INSTALL_UNIT="palaia-install"
# The options the install reads. They reach it through INSTALL_ENV, a file
# only root can read on a RAM disk, never through a command line; the install
# deletes it as it starts.
INSTALL_VARS="PALAIA_SETUP_CODE PALAIA_TSKEY_FILE PALAIA_TSKEY PALAIA_CLOUD PALAIA_CLOUD_WAIT
PALAIA_CHANNEL PALAIA_IMAGE PALAIA_NO_TAILSCALE PALAIA_TS_LOGIN_SERVER PALAIA_TS_HOSTNAME
PALAIA_FIREWALL PALAIA_CONTAINER_NAME PALAIA_INSTALL_PORT PALAIA_CLOUD_PORT PALAIA_VOLUME
PALAIA_FRESH PALAIA_CHECK PALAIA_NO_AI_TOOLS PALAIA_INSTALLED_BY"
# What the check (PALAIA_CHECK=1) reads: where palaia is, never a code or key,
# and who ran it (the provider's account, for its `server:` line).
CHECK_VARS="PALAIA_CONTAINER_NAME PALAIA_INSTALL_PORT PALAIA_CLOUD_PORT PALAIA_VOLUME
PALAIA_NO_TAILSCALE PALAIA_TS_HOSTNAME PALAIA_CHANNEL PALAIA_IMAGE PALAIA_INSTALLED_BY"
# What a step of securing a new server (PALAIA_HARDEN, issue #823) reads. Only
# that step gets them; an install never does.
HARDEN_VARS="PALAIA_HARDEN PALAIA_HARDEN_USER PALAIA_HARDEN_KEY PALAIA_HARDEN_PROVIDER
PALAIA_INSTALLED_BY PALAIA_CONTAINER_NAME"
# Where a step keeps the install text: the undo timer of `close` runs it again.
HARDEN_FILE="/opt/palaia/harden.sh"
# What runs in the service: $1 log, $2 pid file, $3 options, $4 install,
# $5 status file. Its name (palaia-install) marks it in the process list.
# When the install ends, `sync` puts everything it wrote (the services, the
# updater and its settings) on disk before the status says it ended: a power
# cut right after an install leaves no empty file behind (issue #829). The
# status comes before the pid file goes, never after (issue #750): once the
# pid file is gone the status is complete, and a new install cannot start
# while this one has not written its status yet.
# shellcheck disable=SC2016
INSTALL_RUNNER='exec </dev/null >>"$1" 2>&1
echo "$$" > "$2.new"
mv -f "$2.new" "$2"
HOME="${HOME:-/root}"
export HOME
if [ -f "$3" ]; then set -a; . "$3"; set +a; rm -f "$3"; fi
status=0
sh "$4" || status=$?
sync
echo "$status" > "$5"
rm -f "$2"
exit "$status"'

# One NAME='value' line for each option that is set.
launch_options() {
    for name in $INSTALL_VARS; do
        eval "is_set=\${${name}+1}"
        [ -n "$is_set" ] || continue
        value=""
        eval "value=\$${name}"
        printf "%s='%s'\n" "$name" "$(printf '%s' "$value" | sed "s/'/'\\\\''/g")"
    done
}

# The install that runs now, if any: prints its process id (empty while one
# is being started) and returns 0; returns 1 when none runs. INSTALL_PID
# holds the service's process id, or "starting <id>" while a command like
# this one starts it.
launch_running() {
    held="$(cat "$INSTALL_PID" 2>/dev/null)" || return 1
    # Empty for an instant while a command like this one creates it.
    [ -n "$held" ] || { sleep 1; held="$(cat "$INSTALL_PID" 2>/dev/null)" || return 1; }
    case "$held" in
        "starting "*)
            [ -d "/proc/${held#starting }" ] || return 1
            echo ""
            return 0 ;;
        ''|*[!0-9]*) return 1 ;;
    esac
    tr '\0' ' ' <"/proc/${held}/cmdline" 2>/dev/null | grep -q " palaia-install " || return 1
    echo "$held"
}

# Take INSTALL_PID for this command; fails when a live install holds it. A
# file left by an install that is gone (stopped, killed) is taken over.
launch_claim() {
    for _ in 1 2; do
        if $SUDO sh -c 'set -C; echo "starting $2" > "$1"' palaia "$INSTALL_PID" "$$" 2>/dev/null; then
            $SUDO chmod 644 "$INSTALL_PID"
            return 0
        fi
        launch_running >/dev/null && return 1
        $SUDO rm -f "$INSTALL_PID"
    done
    return 1
}

launch_start() {
    if [ -d /run/systemd/system ] && command -v systemd-run >/dev/null 2>&1; then
        # systemd expands $NAME in a service's command line; $$ keeps a $.
        $SUDO systemd-run --quiet --collect --unit="$INSTALL_UNIT" --description="palaia install" \
            /bin/sh -c "$(printf '%s' "$INSTALL_RUNNER" | sed 's/[$]/$$/g')" palaia-install \
            "$INSTALL_LOG" "$INSTALL_PID" "$INSTALL_ENV" "$INSTALLER_FILE" "$INSTALL_STATUS" </dev/null
    elif command -v setsid >/dev/null 2>&1; then
        $SUDO setsid sh -c "$INSTALL_RUNNER" palaia-install \
            "$INSTALL_LOG" "$INSTALL_PID" "$INSTALL_ENV" "$INSTALLER_FILE" "$INSTALL_STATUS" \
            </dev/null >/dev/null 2>&1 &
    else
        err "this server has neither systemd-run nor setsid to run the install on its own."
        return 1
    fi
}

# Shows the install's log from its start until it ends, then returns its exit
# status.
launch_follow() {
    pid=""
    i=0
    while [ -z "$pid" ]; do
        pid="$(launch_running)" || break
        [ -n "$pid" ] && break
        i=$((i + 1))
        [ "$i" -lt 60 ] || break
        sleep 1
    done
    if [ -n "$pid" ]; then
        $SUDO tail -n +1 --pid="$pid" -f "$INSTALL_LOG" </dev/null
    else
        $SUDO cat "$INSTALL_LOG" 2>/dev/null </dev/null || true
    fi
    status="$(cat "$INSTALL_STATUS" 2>/dev/null)" || status=""
    case "$status" in
        ''|*[!0-9]*)
            err "the install stopped before it finished (it was stopped, or the server restarted). Run this command again."
            return 1 ;;
    esac
    return "$status"
}

# A key file given to a command that does not run the install is not needed:
# deleted, as promised for every key file.
launch_drop_keyfile() {
    if [ -n "${PALAIA_TSKEY_FILE:-}" ]; then
        $SUDO rm -f "$PALAIA_TSKEY_FILE" 2>/dev/null || true
    fi
}

LAUNCHED=0
CLAIMED=0
launch_abort() {
    [ "$LAUNCHED" = "0" ] || return 0
    if [ "$CLAIMED" = "1" ]; then
        $SUDO rm -f "$INSTALL_ENV" "${INSTALLER_FILE}.new" "$INSTALL_PID" 2>/dev/null || true
        launch_drop_keyfile
    fi
}

# PALAIA_CHECK=1 only looks (issue #706): the install text runs right here,
# as root, reports what is on the server and ends before its first change. No
# service, no log file; only PATH and the options in CHECK_VARS reach it.
launch_check() {
    set -- PATH="$PATH" PALAIA_CHECK=1
    for name in $CHECK_VARS; do
        eval "is_set=\${${name}+1}"
        [ -n "$is_set" ] || continue
        value=""
        eval "value=\$${name}"
        set -- "$@" "${name}=${value}"
    done
    $SUDO env -i "$@" sh -s
}

# PALAIA_HARDEN=<step> (issue #823): one step of securing a new server, run
# right here as root like the check, with only the options in HARDEN_VARS.
# Each step is short, so no service of its own; the text is kept in
# HARDEN_FILE first, because `close` arms a timer that runs it again.
launch_harden() {
    $SUDO mkdir -p "$(dirname "$HARDEN_FILE")"
    $SUDO sh -c 'umask 077; cat > "$1"' palaia "${HARDEN_FILE}.new"
    if [ "$($SUDO tail -n 1 "${HARDEN_FILE}.new")" != "# palaia installer: end" ]; then
        $SUDO rm -f "${HARDEN_FILE}.new"
        die "the installer did not arrive complete (a network hiccup?). Nothing was changed; run this command again."
    fi
    $SUDO mv -f "${HARDEN_FILE}.new" "$HARDEN_FILE"
    set -- PATH="$PATH"
    for name in $HARDEN_VARS; do
        eval "is_set=\${${name}+1}"
        [ -n "$is_set" ] || continue
        value=""
        eval "value=\$${name}"
        set -- "$@" "${name}=${value}"
    done
    $SUDO env -i "$@" sh "$HARDEN_FILE" </dev/null
}

# Reads the install from stdin (the text below), then starts and shows it —
# or shows the install that is already running, without starting another.
launch() {
    if [ "${PALAIA_CHECK:-0}" = "1" ]; then
        launch_check
        return
    fi
    if [ -n "${PALAIA_HARDEN:-}" ]; then
        launch_harden
        return
    fi
    if ! launch_claim; then
        cat >/dev/null
        launch_drop_keyfile
        log "an install started earlier is still running on this server. Showing its progress"
        log "  from its start; no second install is started."
        status=0
        launch_follow || status=$?
        return "$status"
    fi
    CLAIMED=1
    trap launch_abort EXIT
    trap 'launch_abort; exit 130' INT TERM HUP
    $SUDO mkdir -p "$(dirname "$INSTALLER_FILE")"
    $SUDO sh -c 'umask 077; cat > "$1"' palaia "${INSTALLER_FILE}.new"
    # A download cut short ends before the install's last line: never run half of it.
    if [ "$($SUDO tail -n 1 "${INSTALLER_FILE}.new")" != "# palaia installer: end" ]; then
        die "the installer did not arrive complete (a network hiccup?). Run this command again."
    fi
    $SUDO mv -f "${INSTALLER_FILE}.new" "$INSTALLER_FILE"
    $SUDO rm -f "$INSTALL_STATUS"
    $SUDO sh -c 'umask 077; : > "$1"; chmod 600 "$1"' palaia "$INSTALL_LOG"
    launch_options | $SUDO sh -c 'umask 077; cat > "$1"' palaia "$INSTALL_ENV"
    launch_start || die "could not start the install. Nothing was changed; run this command again."
    LAUNCHED=1
    trap - EXIT
    trap 'echo; log "stopped showing the progress; the install goes on. Run this command again to follow it."; exit 130' INT
    trap - TERM HUP
    log "the install runs on its own now: closing this window or losing the connection"
    log "  does not stop it. Its progress shows below and in ${INSTALL_LOG};"
    log "  running this command again shows it again."
    status=0
    launch_follow || status=$?
    return "$status"
}

# SPEC-701: who ran this command, when that is not root. The helper for the
# AI tools runs as them, so the tools they installed and signed in to are
# found; the install runs as root in a service of its own and cannot tell.
# A PALAIA_INSTALLED_BY set for the command wins (root installing palaia
# for alice).
launch_installed_by() {
    if [ "$(id -u)" != "0" ]; then
        id -un 2>/dev/null || true
    elif [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
        printf '%s\n' "$SUDO_USER"
    fi
}
# shellcheck disable=SC2034 # launch_options reads it by name
PALAIA_INSTALLED_BY="${PALAIA_INSTALLED_BY:-$(launch_installed_by)}"

# The shell reads all of the text below before `launch` runs, so the install
# is complete in memory however it arrived (`| sh` reads it from stdin). Its
# exit status is this command's.
launch <<'PALAIA_INSTALLER'
#!/bin/sh
# palaia v3 — the install itself (issue #646). get-palaia.sh saves this text
# to /opt/palaia/installer.sh and runs it as root in a service of its own,
# with no terminal and its output going to /var/log/palaia-install.log, so
# the session that started it can end without stopping it. Start it with
# get-palaia.sh (`curl -fsSL https://get.palaia.ai | sh`), not by hand.
set -eu
# pipefail where the shell has it (bash, ksh, newer dash); plain sh carries on.
# shellcheck disable=SC3040
(set -o pipefail) 2>/dev/null && set -o pipefail

# The image (SPEC-501 amendment 2026-12-09, issue #783): the newest release
# by default (`stable`), and while there is none yet the newest test version;
# `beta` installs the newer of the two, `edge` follows the main branch.
# resolve_image decides just before the pull; PALAIA_IMAGE names one itself.
DEFAULT_CHANNEL="stable"
CHANNEL="${PALAIA_CHANNEL:-$DEFAULT_CHANNEL}"
IMAGE="${PALAIA_IMAGE:-}"
IMAGE_REPO="ghcr.io/byte5ai/palaia"
REGISTRY_API="https://ghcr.io"
CONTAINER_NAME="${PALAIA_CONTAINER_NAME:-palaia}"
PORT="${PALAIA_INSTALL_PORT:-8420}"
CLOUD_PORT="${PALAIA_CLOUD_PORT:-8422}"
VOLUME="${PALAIA_VOLUME:-palaia_home}"
# The add-on supervisor (ADR-008) and the volume it shares with the hub.
ADDONS_CONTAINER="${CONTAINER_NAME}-addons"
CONTROL_VOLUME="${CONTAINER_NAME}_addons_control"
HOSTNAME_TS="${PALAIA_TS_HOSTNAME:-palaia}"
LOGIN_SERVER="${PALAIA_TS_LOGIN_SERVER:-}"
CLOUD_TARGET="http://127.0.0.1:${CLOUD_PORT}"
# What this server chose before: cloud access, the helper for the AI tools and
# the user it runs as. The install keeps them in a file only root may change
# and reads them on every run, the update button's too; an option set for a
# run wins and is kept in turn.
CHOICES_FILE="/etc/palaia/install-choices"

log()  { echo "palaia: $*"; }
err()  { echo "palaia: ERROR: $*" >&2; }
die()  { err "$@"; exit 1; }

# A name the helper for the AI tools may run as: a plain user name, not root
# and not a number.
plain_user_name() {
    case "${1:-}" in
        ''|root|[-.0-9]*|*[!A-Za-z0-9_.-]*) return 1 ;;
    esac
    return 0
}

# What this server chose for $1 before, or nothing. Only a value the option
# allows counts, from a plain file root owns, so a damaged or planted file
# changes nothing.
recall_choice() {
    if [ ! -f "$CHOICES_FILE" ] || [ -L "$CHOICES_FILE" ] || [ ! -O "$CHOICES_FILE" ]; then
        return 0
    fi
    value="$(sed -n "s/^$1=//p" "$CHOICES_FILE" 2>/dev/null | tail -n1)"
    case "$1:$value" in
        PALAIA_CLOUD:[01]|PALAIA_NO_AI_TOOLS:[01]) printf '%s\n' "$value" ;;
        PALAIA_INSTALLED_BY:*) if plain_user_name "$value"; then printf '%s\n' "$value"; fi ;;
    esac
    return 0
}

# Cloud access for this run, 1 or 0: PALAIA_CLOUD when set, else this
# server's earlier choice, else on.
cloud_choice() {
    choice="${PALAIA_CLOUD:-}"
    [ -n "$choice" ] || choice="$(recall_choice PALAIA_CLOUD)"
    if [ "$choice" = "0" ]; then echo 0; else echo 1; fi
}

# PALAIA_CLOUD set for this run is this server's choice from now on.
keep_cloud_choice() {
    [ -z "${PALAIA_CLOUD:-}" ] || remember_choice PALAIA_CLOUD "$CLOUD"
}

# A rerun of an install made before this server kept its choices: no
# PALAIA_CLOUD, nothing kept, the setup page did not ask, and palaia's
# container is here. Cloud access then stays as palaia's Funnel is now, on or
# off, and is kept from now on; a fresh install offers it as before.
adopt_cloud_state() {
    if [ "$CLOUD" = "0" ] || [ "${CLOUD_ASKED:-0}" = "1" ] || [ -n "${PALAIA_CLOUD:-}" ]; then
        return 0
    fi
    [ -z "$(recall_choice PALAIA_CLOUD)" ] || return 0
    $DOCKER inspect "$CONTAINER_NAME" >/dev/null 2>&1 || return 0
    state="$($SUDO python3 /opt/palaia/setup-page.py cloud --target "$CLOUD_TARGET" --check-only </dev/null 2>/dev/null)" || true
    if printf '%s\n' "$state" | grep -q '^cloud_url=.'; then
        remember_choice PALAIA_CLOUD 1
    else
        CLOUD=0
        remember_choice PALAIA_CLOUD 0
        log "cloud access stays off, as before; PALAIA_CLOUD=1 turns it on."
    fi
}

# PALAIA_CLOUD=0 (or that choice kept from before) sets up no cloud access,
# and never turns off one set up before: the dashboard decides whether it
# answers, since palaia's cloud entry refuses every request while palaia is
# Private. Says so when palaia's Funnel is on here (#805).
note_cloud_left_on() {
    [ "$CLOUD" = "0" ] || return 0
    state="$($SUDO python3 /opt/palaia/setup-page.py cloud --target "$CLOUD_TARGET" --check-only </dev/null 2>/dev/null)" || state=""
    url="$(printf '%s\n' "$state" | sed -n 's/^cloud_url=//p' | tail -n1)"
    [ -n "$url" ] || return 0
    log "cloud access: kept private as chosen for this server, so palaia sets none up; the one set up before stays as it is: ${url}"
    log "  To keep AI apps on the internet out, choose Private in palaia's dashboard under Settings › Access & sign-in."
}

# Keeps $2 as this server's choice for $1.
remember_choice() {
    # shellcheck disable=SC2016
    if ! { grep -v "^$1=" "$CHOICES_FILE" 2>/dev/null || true; printf '%s=%s\n' "$1" "$2"; } \
        | $SUDO sh -c 'umask 022; mkdir -p "$(dirname "$1")" && cat > "$1.new" && mv -f "$1.new" "$1"' palaia "$CHOICES_FILE"; then
        log "WARNING: could not keep ${1}=${2} in ${CHOICES_FILE}; a later run may not know it."
    fi
}

SUDO=""
[ "$(id -u)" = "0" ] || SUDO="sudo"
CLOUD="$(cloud_choice)"
# The check and a securing step run with the PATH of the account that started
# them, which on Debian lacks root's folders (ufw, sshd, useradd live there).
case ":${PATH}:" in
    *:/usr/sbin:*) ;;
    *) PATH="${PATH}:/usr/local/sbin:/usr/sbin:/sbin"; export PATH ;;
esac

# Tailscale's own installer ends with "Log in to start using Tailscale by
# running: tailscale up". Here the setup page (or the key) does that login, and
# a `tailscale up` typed in the console would start one outside palaia's flow.
# So its output goes to a log and reaches the screen only when it fails; a
# download that fails stops here instead of piping nothing into sh (issue #616).
install_tailscale() {
    ts_dir="$(mktemp -d)"
    if ! curl -fsSL https://tailscale.com/install.sh -o "${ts_dir}/install.sh"; then
        rm -rf "${ts_dir}"
        die "could not download Tailscale's installer from tailscale.com. Check the network and run this again."
    fi
    if $SUDO sh "${ts_dir}/install.sh" >"${ts_dir}/install.log" 2>&1 && command -v tailscale >/dev/null 2>&1; then
        rm -rf "${ts_dir}"
        return 0
    fi
    err "installing Tailscale failed. Its last lines:"
    tail -n 20 "${ts_dir}/install.log" | sed 's/^/    /' >&2
    die "fix what they name and run this again (the whole log: ${ts_dir}/install.log)."
}

# --- Clean-up on every exit: the key file and a temporary firewall rule -------
KEYFILE=""
UFW_OPENED=0
TUN_DEVICE="/dev/net/tun"
# The folder a fresh start writes and checks its backup in (start_fresh): an
# aborted run leaves nothing of it behind.
FRESH_STAGING=""
# 1 while a fresh start has stopped a palaia that was running and has not
# handed over yet: every way out before that, an error or a signal, starts
# it again (#985).
FRESH_RESTART=0
# Removes that folder: only ever a `.writing-*` folder right inside
# FRESH_BACKUP_DIR, as start_fresh makes it.
fresh_unstage() {
    case "${FRESH_STAGING:-}" in
        */../*|*/..) ;;
        "${FRESH_BACKUP_DIR:-/nonexistent}"/.writing-*) $SUDO rm -rf "$FRESH_STAGING" 2>/dev/null || true ;;
    esac
    FRESH_STAGING=""
}
# Starts palaia again if a fresh start stopped it and did not hand over.
fresh_restart() {
    if [ "${FRESH_RESTART:-0}" = "1" ]; then
        FRESH_RESTART=0
        $DOCKER start "${CONTAINER_NAME}" >/dev/null 2>&1 || true
    fi
}
cleanup() {
    fresh_unstage
    fresh_restart
    if [ -n "$KEYFILE" ]; then
        # A secret is removed for good, never moved somewhere recoverable.
        # No `[ -e ]` first: run as a sudo user, /root is not searchable
        # without sudo, so the test would say "missing" and keep the key.
        $SUDO rm -f "$KEYFILE" 2>/dev/null || rm -f "$KEYFILE" 2>/dev/null || true
    fi
    if [ "$UFW_OPENED" = "1" ]; then
        $SUDO ufw delete allow "${PORT}/tcp" >/dev/null 2>&1 || true
        UFW_OPENED=0
    fi
}
# A signal ends sh without its EXIT trap (dash), so each one runs the clean-up
# itself — a closed output pipe (PIPE) included.
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM HUP
trap 'cleanup; exit 141' PIPE

# `tailscale up` with a key failed: shows what Tailscale said ($1, a file;
# any key masked) and the likely cause — the same causes the setup page
# names (issue #647). A key Tailscale refused is the usual one.
explain_tailscale_failure() {
    err "Tailscale could not join this server. What it said:"
    sed 's/tskey-[A-Za-z0-9_-]*/tskey-…/g; s/^/    /' "$1" >&2
    if [ ! -e "$TUN_DEVICE" ]; then
        err "this server has no ${TUN_DEVICE}, which Tailscale needs. Container-based server types (LXC, OpenVZ) often lack it: switch TUN/TAP on in the provider's control panel, or use a VM-based (KVM) server."
    elif grep -q "requires mentioning all" "$1"; then
        err "Tailscale on this server already has settings of its own, which another service may rely on, and palaia changes none of them. Whoever set Tailscale up here connects it again with those settings (the command Tailscale names above keeps them), then run this again: palaia then shares that connection. Never use '--reset' here: it drops those settings."
    elif grep -q "doesn't appear to be running" "$1"; then
        err "Tailscale's background service (tailscaled) is not running; 'journalctl -u tailscaled' shows why."
    else
        err "Tailscale rejected the key. It is likely expired, already used (non-reusable), or an access token rather than an auth key. Generate a fresh auth key and run this again."
    fi
}

# Frees PORT for the setup page. A page an earlier run left open — its install
# was stopped, or came from an installer before issue #646 — is closed, so
# this run opens a new one; the earlier page drops its pending login on the
# way out, so this waits until it is gone. Another program there stops the
# install with its name rather than a page that cannot open.
free_setup_port() {
    holders="$($SUDO ss -Hltnp "sport = :${PORT}" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u)" || holders=""
    pages=""
    for pid in $holders; do
        args="$(ps -o args= -p "$pid" 2>/dev/null)" || args=""
        case "$args" in
            *"/opt/palaia/setup-page.py"*) pages="${pages} ${pid}" ;;
            *) port_taken "$PORT" "${args:-process ${pid}}" ;;
        esac
    done
    [ -n "$pages" ] || return 0
    log "a setup page from an earlier run is still open — closing it to open a new one ..."
    # shellcheck disable=SC2086
    $SUDO kill $pages 2>/dev/null || true
    i=0
    for pid in $pages; do
        while $SUDO kill -0 "$pid" 2>/dev/null; do
            i=$((i + 1))
            [ "$i" -lt 60 ] || die "the earlier setup page (process ${pid}) does not close. Stop it, then run this command again."
            sleep 1
        done
    done
}

# Does an active ufw already let everyone reach PORT/tcp? Only a rule from
# Anywhere on every interface counts: the tailnet-only rule a previous run
# left ("on tailscale0") or a rule for one source address would keep the
# setup page unreachable from the browser.
ufw_allows_everyone() {
    $SUDO ufw status 2>/dev/null | grep -Eq "^$1(/tcp)?[[:space:]]+ALLOW( IN)?[[:space:]]+Anywhere([[:space:]]|$)"
}

# The setup page's rule carries this comment: it marks the rule as palaia's
# (a rule for the same port without it is someone's own and stays). Only the
# end of the run that opened the page takes it out; a restart while the page
# is open skips that end, so later runs look for it too (issue #828).
SETUP_RULE_NOTE="palaia setup page, temporary"

# The ports ("8420/tcp") of the setup page rules ufw holds, one a line;
# nothing without ufw. ufw keeps its rules while it is off, too.
setup_rules() {
    command -v ufw >/dev/null 2>&1 || return 0
    $SUDO ufw show added </dev/null 2>/dev/null \
        | sed -n "s|^ufw allow \([0-9][0-9]*/tcp\) comment '${SETUP_RULE_NOTE}'\$|\1|p"
}

# Is a setup page open, this run's or another's?
setup_page_open() {
    ps -eo args= 2>/dev/null | grep -q '/opt/palaia/setup-page\.py --port'
}

# Lets the setup page's port in, only if ufw is on and does not let it in
# already; cleanup takes out only a rule this run owns (UFW_OPENED), also
# when the run is interrupted. A rule of palaia's for this port that a
# stopped run left is this run's now: it goes at this run's end (#828).
open_setup_rule() {
    drop_setup_rules
    [ "$(ufw_state)" = active ] || return 0
    if setup_rules | grep -qx "${PORT}/tcp"; then
        UFW_OPENED=1
    elif ! ufw_allows_everyone "$PORT"; then
        $SUDO ufw allow "${PORT}/tcp" comment "$SETUP_RULE_NOTE" >/dev/null && UFW_OPENED=1
    fi
    return 0
}

# Takes out the setup page rules a run left that never reached its end, when
# no setup page is open (an open page's own run takes its rule out).
drop_setup_rules() {
    rules="$(setup_rules)"
    [ -n "$rules" ] || return 0
    ! setup_page_open || return 0
    for rule in $rules; do
        if $SUDO ufw delete allow "$rule" </dev/null >/dev/null 2>&1 \
            && ! setup_rules | grep -qx "$rule"; then
            log "firewall: took out port ${rule}, which a setup page left open when its run stopped before its end (a restart)."
        else
            log "WARNING: the firewall still lets in port ${rule}, left open by a setup page that is closed now; this takes it out: sudo ufw delete allow ${rule}"
        fi
    done
}

# Port 80 of the tailnet address too, so palaia opens as http://palaia/,
# without a port number (#620). Docker publishes it straight to the
# container's front door: its forwarding keeps each caller's own tailnet
# address, so the hub's per-device sign-in limits stay per device, and the
# container needs no extra permission. Only when nothing listens there yet —
# on every address (0.0.0.0, [::], *) or on the given address itself; a
# listener on another single address (say 127.0.0.1:80) is no conflict.
# Without an address (before the join, when the tailnet address does not
# exist yet) only the every-address listeners count. A Tailscale Serve or
# Funnel entry on port 80 takes it too (TS_LOOK, issue #706): tailscaled
# answers those connections itself, before Docker's publish would see them.
# The listeners in OWN_PORT80 are palaia's own (the check sets it from the
# container an update replaces; the install removes that container first).
port80_free() {
    if has_line "${TS_LOOK:-}" "served_port=80"; then
        return 1
    fi
    listeners="$($SUDO ss -Hltn "sport = :80" 2>/dev/null | awk '{print $4}')" || listeners=""
    for listener in $listeners; do
        case " ${OWN_PORT80:-} " in *" ${listener} "*) continue ;; esac
        case "$listener" in
            "0.0.0.0:80"|"*:80"|"[::]:80") return 1 ;;
        esac
        if [ -n "$1" ] && [ "$listener" = "${1}:80" ]; then
            return 1
        fi
    done
    return 0
}

# Sets HTTP_PUBLISH (the port-80 publish, or nothing) and PORT80 (1 when
# palaia answers on port 80 of the tailnet address). Never without Tailscale:
# that path (BIND_ADDR 0.0.0.0) stays as it is.
choose_port80() {
    HTTP_PUBLISH=""
    PORT80=0
    [ "$BIND_ADDR" != "0.0.0.0" ] || return 0
    if [ "$PORT" = "80" ]; then
        PORT80=1
    elif port80_free "$BIND_ADDR"; then
        HTTP_PUBLISH="-p ${BIND_ADDR}:80:8420"
        PORT80=1
    fi
}

# The last line: where to open palaia. On the tailnet that is a name, not a
# number (#619): with MagicDNS on, the machine's tailnet name — without a port
# when the hub is on port 80 there too (#620), so http://palaia/. The
# setup page shows the same address on its "Done" screen. The first sign-in
# fixes the address palaia issues its sign-in for, so the name is what to open
# from the start. Without an answer the address stays the one in URL.
report_address() {
    full_url=""
    url_note=""
    if [ "$BIND_ADDR" != "0.0.0.0" ]; then
        out="$($SUDO python3 /opt/palaia/setup-page.py address \
            --port "$PORT" --port-80 "${PORT80:-0}" </dev/null 2>/dev/null)" || out=""
        name_url="$(printf '%s\n' "$out" | sed -n 's/^address=//p' | tail -n1)"
        full_url="$(printf '%s\n' "$out" | sed -n 's/^full_address=//p' | tail -n1)"
        url_note="$(printf '%s\n' "$out" | sed -n 's/^address_note=//p' | tail -n1)"
        [ -z "$name_url" ] || URL="$name_url"
    fi
    log "done ✓  Open ${URL} from any device on your tailnet to finish setup."
    [ -z "$full_url" ] || log "  full name: ${full_url}"
    [ -z "$url_note" ] || log "  ${url_note}"
}

# The setup page (and its helper commands), written to /opt/palaia/setup-page.py
# by the install; the check runs it from here without writing anything.
setup_page_source() {
    cat <<'PALAIA_SETUP_PAGE'
#!/usr/bin/env python3
# palaia v3 — one-time setup page (SPEC-605).
#
# Joins this server to the owner's Tailscale network without anyone handling
# a key: it starts `tailscale up` without an auth key, takes the login link
# Tailscale prints, and shows it on a small web page — but only to someone
# who enters the one-time setup code. The person opens
# http://<server-address>:8420/, types the code, clicks "Connect with
# Tailscale" and logs in.
#
# Once the server is on the tailnet, the same page offers cloud access
# (--cloud-target): Tailscale Funnel then forwards palaia's cloud entry — the
# AI-connection endpoints only, never the dashboard — so ChatGPT and Claude
# can reach it over HTTPS. If the tailnet has not allowed Funnel yet, the page
# shows Tailscale's own "allow" link; "Keep it private" skips the step.
#
# The page closes itself once nothing has happened on it for its time limit
# (--timeout, default 30 minutes). Each step behind the code — the code
# entered, "Connect with Tailscale" or "Allow in Tailscale" clicked — gives
# it its full time again, so it never closes on someone who is using it; the
# page shows the time it has left and warns in its last five minutes (#732).
# Nothing without the code keeps it open.
#
# Exit status: 0 once the server is on the tailnet (cloud access on or not set up),
# 1 when the page closed without the join, 4 when another program holds the
# port, 5 when `tailscale up` fails: then Tailscale's own lines and the likely
# cause go to stderr (issue #647), 6 when the server joined only as the page
# closed (a login at Tailscale finished in its last seconds): it is on the
# tailnet, but the page could no longer ask about cloud access (#732), 7 once
# the server is on the tailnet and the person chose "Keep it private": the
# installer keeps that choice for every later run, the update button's too.
# In every case the port is closed again the moment it exits; the installer then
# starts the hub bound to the private-network address only.
#
# `setup-page.py cloud --target URL` runs only the cloud step, without a page:
# it prints Tailscale's link if one is needed, waits, and ends with a line
# `cloud_url=https://...` (exit 0) or `cloud_url=` (exit 3: not set up), then
# `cloud_note=` saying why the address carries a port number, if it does;
# `--check-only` just reports. Funnel takes 443 when it is free; a port another
# Serve or Funnel entry of this machine uses is never touched (issue #706).
#
# `setup-page.py look --target URL` only reads Tailscale's settings, for the
# installer's check of what else runs on this server (#706): this machine's
# tailnet name, every port Serve or Funnel answers on (Tailscale takes those
# connections on the tailnet address before any program listening there),
# the entries of other services, and the cloud address palaia would get.
#
# palaia's private address is a name, not a number (issues #619, #620): with
# MagicDNS on, the machine's tailnet name — and no port number when the
# installer also publishes the hub on port 80 of the tailnet address, which it
# does only when port 80 is free there (`--port-80 1`). So `http://palaia/`.
# `setup-page.py address --port N --port-80 0|1` prints `address=`,
# `full_address=` and `address_note=` lines; the "Done" screen shows the same
# address. Nothing here changes Tailscale's settings.
#
# The page speaks English, German, Spanish, French and Italian (issues #704,
# #718): the language comes from the browser's Accept-Language header,
# English when it names none of them. What goes to the terminal and the log
# stays English, for the installer and the AI assistant that reads it.
#
# Standard library only — python3 is on every image that runs cloud-init.
# The code comes from the PALAIA_SETUP_CODE environment variable, not the
# command line, so it never shows up in a process list. Without one, a fresh
# code is made up and printed together with the address to open.
#
# This file is the single source: get-palaia.sh embeds it verbatim (checked
# by server/tests/deploy/test_setup_page.py).

import argparse
import hmac
import html
import http.client
import json
import math
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

LINK_RE = re.compile(r"https?://\S+")
WRONG_CODE_DELAY = 1.0
MAX_CLIENTS = 32  # concurrent connections; more are dropped, not queued
CLIENT_TIMEOUT = 10  # seconds a connection may take to send its request
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I look-alikes
FUNNEL_PORTS = (443, 8443, 10000)  # the only HTTPS ports Funnel offers
NO_MAGICDNS_NOTE = (
    "Your Tailscale network has MagicDNS turned off, so palaia has no name there "
    "and is opened by its number; turn MagicDNS on under DNS in Tailscale's admin "
    "console to open it by name."
)
TUN_DEVICE = "/dev/net/tun"
KEY_RE = re.compile(r"tskey-[\w-]+")
NO_TUN_CAUSE = (
    "This server has no /dev/net/tun, which Tailscale needs. Container-based server "
    "types (LXC, OpenVZ) often lack it: switch TUN/TAP on in the provider's control "
    "panel, or use a VM-based (KVM) server."
)
SETTINGS_CAUSE = (
    "Tailscale on this server already has settings of its own, which another service "
    "may rely on, and palaia changes none of them. Whoever set Tailscale up here "
    "connects it again with those settings (the command Tailscale names above keeps "
    "them), then run the installer again: palaia then shares that connection. Never "
    "use '--reset' here: it drops those settings."
)
DAEMON_CAUSE = (
    "Tailscale's background service (tailscaled) is not running; "
    "'journalctl -u tailscaled' shows why."
)
PORT_80_BUSY_NOTE = (
    "Port 80 on this server's tailnet address is already used by another program, "
    "so palaia keeps its port number."
)
CLOUD_TIMEOUT = "nobody allowed cloud access in time"
CLOUD_NOT_ON = "Tailscale did not turn on Funnel"
#: `tailscale` could not be run at all; {error} is the system's own words.
TAILSCALE_START_FAILED = "could not start tailscale: {error}"
WARN_BEFORE = 300  # seconds: the page warns this long before it closes (#732)


def log(message):
    # stderr: in `cloud` mode stdout carries only the result line.
    print(f"palaia setup page: {message}", file=sys.stderr, flush=True)


def normalise(code):
    """Codes are compared without case, spaces or dashes."""
    return re.sub(r"[\s-]", "", code or "").upper()


def new_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def public_address():
    """The address this server reaches the internet from — no packet is sent."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 80))
            return sock.getsockname()[0]
    except OSError:
        return "<this server's address>"


def countdown(seconds):
    """A function that says how many of `seconds`, counted from now, are left."""
    end = time.monotonic() + seconds
    return lambda: end - time.monotonic()


def tailscale_json(*args):
    try:
        out = subprocess.run(
            ["tailscale", *args, "--json"], capture_output=True, text=True, timeout=15, check=False
        )
        return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}


def tailnet_ip():
    try:
        out = subprocess.run(
            ["tailscale", "ip", "-4"], capture_output=True, text=True, timeout=10, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    first = out.stdout.strip().splitlines()[:1]
    return first[0] if out.returncode == 0 and first else None


# --- the page's Tailscale login (#751) -------------------------------------------
#
# While the login the page started waits for the person at Tailscale,
# tailscaled holds it in memory only: the new node key and the wait for the
# login link (Tailscale's controlclient Direct.tryingNewKey and
# Auto.authRoutine). Ending `tailscale up` does not end that wait, and
# `tailscale logout` leaves it be, since there is no node key to log out yet
# (LocalBackend.Logout). So a login finished at Tailscale minutes after the
# page closed would still join this server. Switching tailscaled to a new,
# empty profile (its local API's PUT /localapi/v0/profiles/) drops the
# waiting login and writes nothing to disk; restarting tailscaled does the
# same where that fails. Read in Tailscale 1.106.4.

#: Where tailscaled takes local requests: its systemd unit's --socket, then
#: the CLI's default (a link to the first on most systems).
TAILSCALED_SOCKETS = ("/run/tailscale/tailscaled.sock", "/var/run/tailscale/tailscaled.sock")


class LocalApiConnection(http.client.HTTPConnection):
    """HTTP to tailscaled's local API over its Unix socket."""

    def __init__(self, path, timeout=15):
        # The host name tailscaled's local API takes (its validHost).
        super().__init__("local-tailscaled.sock", timeout=timeout)
        self.socket_path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self.socket_path)
        except OSError:
            sock.close()
            raise
        self.sock = sock


def local_api(method, path, sockets):
    """(status, body) of one request to tailscaled's local API, or None when
    no socket in `sockets` answers."""
    for socket_path in sockets:
        conn = LocalApiConnection(socket_path)
        try:
            conn.request(method, path)
            response = conn.getresponse()
            return response.status, response.read()
        except (OSError, http.client.HTTPException):
            continue
        finally:
            conn.close()
    return None


def saved_profiles(sockets):
    """The IDs of the Tailscale profiles tailscaled keeps (a profile is kept
    once its login finished), or None when it does not say."""
    answer = local_api("GET", "/localapi/v0/profiles/", sockets)
    if not answer or answer[0] != 200:
        return None
    try:
        profiles = json.loads(answer[1])
    except ValueError:
        return None
    if not isinstance(profiles, list):
        return None
    return {str(p.get("ID")) for p in profiles if isinstance(p, dict) and p.get("ID")}


def current_profile(sockets):
    """The ID of the profile tailscaled uses now ("" for a new one whose
    login has not finished), or None when it does not say."""
    answer = local_api("GET", "/localapi/v0/profiles/current", sockets)
    if not answer or answer[0] != 200:
        return None
    try:
        profile = json.loads(answer[1])
    except ValueError:
        return None
    return str(profile.get("ID") or "") if isinstance(profile, dict) else None


def login_waits():
    """Does a Tailscale login wait for someone at Tailscale? None when
    tailscaled does not answer."""
    status = tailscale_json("status")
    if not status:
        return None
    return bool(status.get("AuthURL"))


def stop_pending_login(sockets, profiles_before):
    """Ends the login the page started, so that finishing it at Tailscale
    later cannot join this server. A login that finished just before (a
    profile tailscaled kept that was not there when the page opened) counts,
    as #732 decided: tailscaled is switched back to it, and its tailnet
    address is returned. None otherwise."""
    if tailscale_json("status").get("HaveNodeKey"):
        current = current_profile(sockets)
        if current and profiles_before is not None and current in profiles_before:
            # A login of an account this server had before: it has a node
            # key, and `tailscale logout` ends that one. Unless it finished
            # after the page's last look: then the server is on the tailnet.
            ip = tailnet_ip()
            if ip:
                return ip
            try:
                subprocess.run(
                    ["tailscale", "logout"], capture_output=True, timeout=30, check=False
                )
            except (OSError, subprocess.TimeoutExpired):
                log("could not reset the pending Tailscale login — run 'tailscale logout'.")
            return None
        if current and profiles_before is not None:
            # A node key in a profile that was not there when the page
            # opened: the page's own login finished after its last look
            # (review of rc16, #879). It counts, as #732 decided; a logout
            # would delete it.
            for _ in range(15):
                ip = tailnet_ip()
                if ip:
                    return ip
                time.sleep(1)
            return None
        # Which profile holds the key is not known: end the login below,
        # which logs nothing out.
    answer = local_api("PUT", "/localapi/v0/profiles/", sockets)
    if answer and 200 <= answer[0] < 300:
        new = (saved_profiles(sockets) or set()) - (profiles_before or set())
        if profiles_before is not None and len(new) == 1:
            joined = new.pop()
            local_api("POST", f"/localapi/v0/profiles/{joined}", sockets)
            for _ in range(15):
                ip = tailnet_ip()
                if ip:
                    return ip
                time.sleep(1)
        if login_waits() is False:
            return None
    log(
        "Tailscale's local API did not end the pending login; "
        "restarting Tailscale's service to end it ..."
    )
    try:
        subprocess.run(
            ["systemctl", "restart", "tailscaled"], capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
    for _ in range(15):
        if login_waits() is False:
            return None
        time.sleep(1)
    log(
        "WARNING: the Tailscale login started on this page may still be finished at "
        "Tailscale, and would then join this server. This ends it: "
        "sudo systemctl restart tailscaled"
    )
    return None


# --- cloud access (Tailscale Funnel) -------------------------------------------


def dns_name():
    """This machine's tailnet name, e.g. palaia.tail1234.ts.net."""
    return str((tailscale_json("status").get("Self") or {}).get("DNSName") or "").rstrip(".")


def _proxies(web_entry):
    handlers = (web_entry or {}).get("Handlers") or {}
    return {str(h.get("Proxy") or "") for h in handlers.values() if isinstance(h, dict)}


def serve_config():
    """This machine's Serve and Funnel entries: `tailscale serve status --json`
    with the entries of its foreground sessions merged in.

    A `tailscale serve` or `tailscale funnel` run without `--bg` lands in the
    config's `Foreground` map (one config per session, ipn.ServeConfig) and
    holds its port just the same. Tailscale Services (`Services`) answer on
    their own addresses, not this machine's, so they hold none of its ports.
    """
    config = tailscale_json("serve", "status")
    merged = {"TCP": {}, "Web": {}, "AllowFunnel": {}}
    layers = [config, *((config.get("Foreground") or {}).values())]
    for layer in layers:
        if not isinstance(layer, dict):
            continue
        for part, entries in merged.items():
            for key, value in (layer.get(part) or {}).items():
                entries.setdefault(str(key), value)
    return merged


def funnel_url(target):
    """The public https URL Funnel already serves `target` at, or None."""
    name = dns_name()
    config = serve_config()
    for port in FUNNEL_PORTS:
        key = f"{name}:{port}"
        on = (config.get("AllowFunnel") or {}).get(key)
        if name and on and _proxies((config.get("Web") or {}).get(key)) == {target}:
            return f"https://{name}" + ("" if port == 443 else f":{port}")
    return None


def free_funnel_port(target):
    """A Funnel port that is unused, or already serves `target`; None if all are taken.

    A port another service of this machine already uses is never touched.
    """
    name = dns_name()
    if not name:
        return None
    config = serve_config()
    for port in FUNNEL_PORTS:
        web = (config.get("Web") or {}).get(f"{name}:{port}")
        tcp = (config.get("TCP") or {}).get(str(port))
        if web is None and tcp is None:
            return port
        if web is not None and _proxies(web) == {target}:
            return port
    return None


FUNNEL_PORTS_TAKEN = (
    "all three ports Funnel offers (443, 8443 and 10000) are already used by other "
    "Serve or Funnel entries of this machine, and palaia leaves those as they are"
)


FUNNEL_PORT_NOTE = (
    "Port 443 of this machine's Tailscale name is already used by another Serve or "
    "Funnel entry, which palaia leaves as it is, so its cloud address ends in :{port}."
)


def funnel_other_port(url):
    """The port in palaia's cloud address when it is not 443, else None."""
    port = urlparse(url or "").port
    return port if port and port != 443 else None


def funnel_note(url):
    """Why palaia's cloud address carries a port number, or "" when it does not.

    Funnel takes 443 when it is free; it moves to another port only because
    another Serve or Funnel entry of this machine already holds 443 (issue #706).
    """
    port = funnel_other_port(url)
    return FUNNEL_PORT_NOTE.format(port=port) if port else ""


def served_ports(config):
    """Every TCP port Serve or Funnel answers on this machine's tailnet address.

    tailscaled takes the connections to those ports itself (netstack), before
    a program listening on the same port of the tailnet address sees them, so
    for palaia such a port is taken.
    """
    ports = {str(port) for port in (config.get("TCP") or {})}
    ports |= {key.rsplit(":", 1)[-1] for key in (config.get("Web") or {})}
    return sorted((int(port) for port in ports if port.isdigit()), key=int)


def other_entries(config, target):
    """The Serve and Funnel entries that are not palaia's own, one line each,
    e.g. `https://box.tail1234.ts.net:443/ -> http://127.0.0.1:3000 (Funnel on)`."""
    funnel = config.get("AllowFunnel") or {}
    tcp = config.get("TCP") or {}
    lines = []
    for key, web in (config.get("Web") or {}).items():
        if _proxies(web) == {target}:
            continue
        on = " (Funnel on)" if funnel.get(key) else ""
        port = tcp.get(key.rsplit(":", 1)[-1])
        scheme = "http" if isinstance(port, dict) and port.get("HTTP") else "https"
        handlers = (web or {}).get("Handlers") or {}
        for mount, handler in handlers.items():
            handler = handler if isinstance(handler, dict) else {}
            what = handler.get("Proxy") or handler.get("Path") or "text"
            lines.append(f"{scheme}://{key}{mount} -> {what}{on}")
    for port, handler in (config.get("TCP") or {}).items():
        forward = (handler or {}).get("TCPForward") if isinstance(handler, dict) else None
        if forward:
            lines.append(f"tcp port {port} -> {forward}")
    return sorted(lines)


def look_main(args):
    """Only reads: prints `name=`, `magicdns=`, a `served_port=` line per port,
    an `other_entry=` line per entry of another service, then `cloud_url=` when
    palaia's Funnel is on already, else `funnel_port=` (empty: none is free)."""
    status = tailscale_json("status")
    name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    magic = bool((status.get("CurrentTailnet") or {}).get("MagicDNSEnabled"))
    config = serve_config()
    print(f"name={name}", flush=True)
    print(f"magicdns={1 if magic else 0}", flush=True)
    for port in served_ports(config):
        print(f"served_port={port}", flush=True)
    for entry in other_entries(config, args.target):
        print(f"other_entry={entry}", flush=True)
    url = funnel_url(args.target)
    if url:
        print(f"cloud_url={url}", flush=True)
    else:
        port = free_funnel_port(args.target)
        print(f"funnel_port={port or ''}", flush=True)
    return 0


class Cloud:
    """Turns on Funnel for `target` and remembers what happened."""

    def __init__(self, target):
        self.target = target
        self.link = None
        self.text = []
        self.url = None
        self.result = None  # "on", "skipped" or a reason it is off
        self.start_error = None  # the system's words when `tailscale` could not start
        self.proc = None

    def run(self, wait):
        """Turns Funnel on; if Tailscale asks the owner to allow it first,
        waits `wait` seconds for that — or, when `wait` is a function, as long
        as it says time is left: the setup page's own limit, which each step
        on the page extends (#732)."""
        left = wait if callable(wait) else countdown(wait)
        self.url = funnel_url(self.target)
        if self.url:
            self.result = "on"
            return
        port = free_funnel_port(self.target)
        if port is None:
            self.result = FUNNEL_PORTS_TAKEN
            return
        cmd = ["tailscale", "funnel", "--bg", "--yes", f"--https={port}", self.target]
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
            )
        except OSError as exc:
            self.start_error = str(exc)
            self.result = TAILSCALE_START_FAILED.format(error=exc)
            return
        ended = threading.Event()
        threading.Thread(target=self.watch, args=(left, ended), daemon=True).start()
        for line in self.proc.stdout:
            line = line.strip()
            match = LINK_RE.search(line)
            # Tailscale asks the owner to allow HTTPS or Funnel for the tailnet
            # with a login.tailscale.com/f/... link and waits; other links in
            # its output point at documentation.
            if match and "/f/" in match.group(0):
                self.link = match.group(0)
                log(f"Tailscale asks to allow cloud access: {self.link}")
            elif line:
                self.text.append(line)
        self.proc.wait()
        ended.set()
        if self.result == "skipped":
            return
        self.url = funnel_url(self.target)
        if self.url:
            self.result = "on"
        elif self.result is None:
            self.result = " ".join(self.text[-3:]) or CLOUD_NOT_ON

    def watch(self, left, ended):
        """Stops the waiting `tailscale funnel` once no time is left; looks
        again every second, since the time left can grow."""
        while not ended.wait(min(1.0, max(0.0, left()))):
            if left() <= 0:
                self.stop()
                return

    def stop(self):
        if self.result is None:
            self.result = CLOUD_TIMEOUT
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def skip(self):
        self.result = "skipped"
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


# --- the private address (MagicDNS name) ---------------------------------------


def tailnet_name():
    """(short, full) MagicDNS name of this machine, e.g. ("palaia",
    "palaia.tail1234.ts.net"); None when the tailnet has MagicDNS off.

    The short name comes from the name Tailscale gave the machine, which is
    `palaia-1` when another machine already has `palaia`.
    """
    status = tailscale_json("status")
    full = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if not full or not (status.get("CurrentTailnet") or {}).get("MagicDNSEnabled"):
        return None
    return full.split(".", 1)[0], full


def private_address(hub_port, port_80):
    """Where palaia opens on the tailnet: (address, full address, note key).

    `http://palaia/` when the installer publishes the hub on port 80 of the
    tailnet address too (`port_80`), `http://palaia:<port>/` when port 80 is
    taken there, and the tailnet IP with the port when MagicDNS is off. The
    note is a key of TEXT ("" for none), so the page can say it in the
    reader's language.
    """
    names = tailnet_name()
    if names is None:
        ip = tailnet_ip() or "<tailnet address>"
        return f"http://{ip}:{hub_port}/", "", "note_no_magicdns"
    short, full = names
    if port_80:
        return f"http://{short}/", f"http://{full}/", ""
    return f"http://{short}:{hub_port}/", f"http://{full}:{hub_port}/", "note_port_80_busy"


def address_main(args):
    address, full, note = private_address(args.port, args.port_80)
    log(f"palaia's private address: {address}")
    print(f"address={address}", flush=True)
    print(f"full_address={full}", flush=True)
    print(f"address_note={TEXT['en'][note] if note else ''}", flush=True)
    return 0


def cloud_main(args):
    cloud = Cloud(args.target)
    if args.check_only:
        cloud.url = funnel_url(args.target)
        cloud.result = "on" if cloud.url else "not set up"
    else:
        cloud.run(args.wait)
    if cloud.url:
        print(f"cloud_url={cloud.url}", flush=True)
        print(f"cloud_note={funnel_note(cloud.url)}", flush=True)
        return 0
    log(f"cloud access is not set up: {str(cloud.result).rstrip('.')}.")
    print("cloud_url=", flush=True)
    return 3


# --- the page ------------------------------------------------------------------


class State:
    def __init__(self, code, port, timeout=1800, clock=time.monotonic):
        self.code = normalise(code)
        self.port = port
        self.timeout = timeout  # seconds the page stays open after a step on it
        self.clock = clock
        self.deadline = clock() + timeout
        self.login_url = None
        self.ip = None
        self.address = None  # (address, full address, note key) once joined
        self.failed = None  # what went wrong, in English (terminal and log)
        self.failed_said = None  # Tailscale's last line when `tailscale up` failed
        self.failed_cause = ""  # its likely cause (a *_CAUSE text), if known
        self.start_error = None  # the system's words when `tailscale` could not start
        self.stopping = False  # the page itself ends `tailscale up`
        self.proc = None
        self.cloud = None  # a Cloud while the cloud step runs
        self.finished = threading.Event()
        self.lock = threading.Lock()

    def code_ok(self, given):
        return hmac.compare_digest(normalise(given).encode(), self.code.encode())

    def touch(self):
        """A step behind the code happened: the page stays open its full time
        from now (#732). Only callers that checked the code call this, so
        nobody without it can keep the page open."""
        with self.lock:
            self.deadline = max(self.deadline, self.clock() + self.timeout)

    def left(self):
        """Seconds until the page closes, never below 0."""
        return max(0.0, self.deadline - self.clock())


def tailscale_cause(lines, tun_present):
    """The likely cause of a failed `tailscale up`, from its output, or ""."""
    text = "\n".join(lines)
    if not tun_present:
        return NO_TUN_CAUSE
    if "requires mentioning all" in text:
        return SETTINGS_CAUSE
    if "doesn't appear to be running" in text:
        return DAEMON_CAUSE
    return ""


def run_tailscale(state, hostname, login_server):
    """`tailscale up` without a key prints a login link and waits for the login.

    Its other lines are kept: when it fails they are the only explanation
    (issue #647). The login link itself never reaches the log; an auth key
    never could (none is used here), but one is masked all the same.
    """
    cmd = ["tailscale", "up", f"--hostname={hostname}"]
    if login_server:
        cmd.append(f"--login-server={login_server}")
    try:
        state.proc = proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    except OSError as exc:
        state.start_error = str(exc)
        state.failed = TAILSCALE_START_FAILED.format(error=exc)
        return
    said = []
    for line in proc.stdout:
        match = LINK_RE.search(line)
        if match and state.login_url is None:
            with state.lock:
                state.login_url = match.group(0)
            log("login link ready — waiting for the code on the setup page.")
        text = line.rstrip()
        if state.login_url:
            text = text.replace(state.login_url, "<login link>")
        if text.strip():
            said = [*said[-19:], KEY_RE.sub("tskey-…", text)]
    if proc.wait() != 0 and not state.stopping and tailnet_ip() is None:
        log("Tailscale could not join this server. What it said:")
        for text in said or ["(nothing)"]:
            print(f"    {text}", file=sys.stderr, flush=True)
        cause = tailscale_cause(said, os.path.exists(TUN_DEVICE))
        if cause:
            log(cause)
        last = next((t.strip() for t in reversed(said) if t.strip()), "no message")
        state.failed_said = "" if last == "no message" else last
        state.failed_cause = cause
        state.failed = f"Tailscale could not join this server ({last}). {cause}".strip()


# The design system's colours (v3/design/tokens.json), carried inline: this
# page runs on the bare server before palaia exists and loads nothing.
COLORS = {
    "canvas": ("#F4F6FA", "#060A12"),
    "surface": ("#FFFFFF", "#0D1320"),
    "surface-muted": ("#EEF1F6", "#141B2B"),
    "border": ("#E2E6EE", "#222A3A"),
    "border-control": ("#808B9B", "#6F7B8C"),
    "text": ("#1D232C", "#EEF2F8"),
    "text-2": ("#4B5563", "#BEC9DC"),
    "brand": ("#009FE3", "#48E3FF"),
    "brand-from": ("#4F6BEA", "#92ACFF"),
    "brand-via": ("#0A9FD0", "#48E3FF"),
    "brand-to": ("#8B5CF6", "#AD80FF"),
    "glow-1": ("rgba(96,150,255,.12)", "rgba(18,36,85,.53)"),
    "glow-2": ("rgba(160,110,255,.08)", "rgba(54,22,90,.33)"),
    "action": ("#0369A1", "#88EAFF"),
    "action-hover": ("#04618F", "#CBF8FF"),
    "on-action": ("#FFFFFF", "#060A12"),
    "focus": ("#0369A1", "#48E3FF"),
    "ok": ("#157A3A", "#4ADE80"),
    "error": ("#B91C1C", "#F87171"),
}
LIGHT = "".join(f"--{name}: {light};" for name, (light, _) in COLORS.items())
DARK = "".join(f"--{name}: {dark};" for name, (_, dark) in COLORS.items())

MARK = (
    '<svg viewBox="0 0 40 40" fill="none" stroke-width="3" aria-hidden="true">'
    '<defs><linearGradient id="palaia-mark" x2="1" y2="1">'
    '<stop style="stop-color:var(--brand-from)"/>'
    '<stop offset=".55" style="stop-color:var(--brand-via)"/>'
    '<stop offset="1" style="stop-color:var(--brand-to)"/></linearGradient></defs>'
    '<g stroke="url(#palaia-mark)"><ellipse cx="20" cy="16" rx="9" ry="14"/>'
    '<ellipse cx="20" cy="16" rx="9" ry="14" transform="rotate(120 20 20)"/>'
    '<ellipse cx="20" cy="16" rx="9" ry="14" transform="rotate(240 20 20)"/></g></svg>'
)

PAGE = (
    (
        """<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root{{color-scheme:light;@LIGHT@}}
@media (prefers-color-scheme: dark){{:root{{color-scheme:dark;@DARK@}}}}
body{{margin:0;color:var(--text);
background:radial-gradient(ellipse 42rem 36rem at 76% 21rem,var(--glow-1),transparent) fixed,
radial-gradient(ellipse 35rem 30rem at 95% 35rem,var(--glow-2),transparent) fixed,var(--canvas);
font:14px/20px "Inter",system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:32rem;margin:8vh auto;padding:0 16px}}
.brand{{display:flex;align-items:center;gap:8px;margin-bottom:16px;font-size:20px;font-weight:700}}
.brand svg{{width:24px;height:24px}}
.card{{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:32px}}
h1{{font-size:24px;line-height:30px;font-weight:600;margin:0 0 8px}}
p{{margin:8px 0}}
a{{color:var(--action)}}
.steps{{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 20px;font-size:13px;color:var(--text-2)}}
.steps span{{padding:2px 10px;border:1px solid var(--border);border-radius:999px}}
.steps .on{{border-color:var(--action);color:var(--action);font-weight:600}}
label{{display:block;font-weight:600;margin-top:16px}}
input{{font:inherit;font-size:18px;padding:10px 12px;margin-top:6px;width:100%;
box-sizing:border-box;letter-spacing:.12em;text-transform:uppercase;
border:1px solid var(--border-control);border-radius:8px;
background:var(--surface);color:var(--text)}}
.row{{display:flex;gap:12px;flex-wrap:wrap;align-items:center;margin-top:20px}}
.row form{{margin:0}}
button,a.btn{{display:inline-flex;align-items:center;justify-content:center;
min-height:44px;box-sizing:border-box;font:inherit;font-weight:600;padding:0 22px;
border:1px solid transparent;border-radius:8px;background:var(--action);
color:var(--on-action);text-decoration:none;cursor:pointer}}
button:hover,a.btn:hover{{background:var(--action-hover)}}
button.ghost{{background:var(--surface);color:var(--text);border-color:var(--border-control)}}
button.ghost:hover{{background:var(--surface-muted)}}
:focus-visible{{outline:2px solid var(--focus);outline-offset:2px}}
.err{{color:var(--error)}} .ok{{color:var(--ok)}}
.muted{{color:var(--text-2);font-size:13px}}
code{{font:13px ui-monospace,"SF Mono",Menlo,Consolas,monospace;background:var(--surface-muted);
padding:1px 6px;border-radius:6px;overflow-wrap:anywhere}}
@media (max-width: 480px){{.card{{padding:20px}} .row>*,.row form button{{width:100%}}}}
</style></head><body><main><div class="brand">"""
        + MARK
        + """palaia</div>
<div class="card">{body}</div></main></body></html>"""
    )
    .replace("@LIGHT@", LIGHT)
    .replace("@DARK@", DARK)
)


# --- the page's words, in five languages (issues #704, #718) -------------------
#
# Every string the page shows is a key here, in every language (a test fails
# on a key one language lacks). `{name}` marks a value filled in when the
# page is drawn; the values are escaped, the texts themselves are trusted
# HTML. The translations follow the website's tone: plain and informal ("du",
# "tú", "tu"). Tailscale's own labels stay as Tailscale shows them.

TEXT = {
    "en": {
        "title": "palaia setup",
        "step_code": "Code",
        "step_network": "Private network",
        "step_cloud": "Cloud access",
        "step_done": "Done",
        "code_title": "Set up palaia",
        "code_intro": "Enter the setup code you were given.",
        "code_label": "Setup code",
        "continue": "Continue",
        "wrong_code": "That code is not right.",
        "not_found": "Not found.",
        "failed": "Something went wrong: {reason}",
        "failed_join": "Tailscale could not join this server ({said}).",
        "failed_join_silent": "Tailscale could not join this server.",
        "preparing_title": "Preparing the connection",
        "few_seconds": "This takes a few seconds.",
        "join_title": "Connect this server to your private network",
        "join_text": (
            "Log in with the Tailscale account you use on your own devices. "
            "Your devices and this server then reach each other privately."
        ),
        "join_button": "Connect with Tailscale",
        "join_moves_on": "This page moves on by itself once you have logged in.",
        "cloud_check_title": "Setting up cloud access",
        "cloud_title": "Let ChatGPT and Claude reach palaia",
        "cloud_text": (
            "Cloud AI apps connect from the internet. Tailscale can forward "
            "<strong>only palaia's AI connection</strong> to this server over HTTPS; "
            "the dashboard stays on your private network. Each app still has to sign in."
        ),
        "cloud_allow_text": (
            "Your Tailscale network has not allowed this yet. Open the link, "
            "allow it, then come back."
        ),
        "cloud_allow": "Allow in Tailscale",
        "cloud_skip": "Keep it private",
        "cloud_later": "You can turn cloud access on later.",
        "done_title": "Done",
        "done_text": "This server is now on your private network.",
        "cloud_ready": "Cloud access is ready at {url} — you finish it in palaia.",
        "cloud_off": "Cloud access is off. You can turn it on later.",
        "cloud_off_because": "Cloud access is off ({reason}). You can turn it on later.",
        "cloud_ports_taken": FUNNEL_PORTS_TAKEN,
        "cloud_port_note": FUNNEL_PORT_NOTE,
        "cloud_timeout": CLOUD_TIMEOUT,
        "cloud_not_on": CLOUD_NOT_ON,
        "start_failed": TAILSCALE_START_FAILED,
        "opens_at": (
            "In a minute or two, palaia opens at {link} on any device with the "
            "Tailscale app turned on."
        ),
        "full_name": "Full name: {name}",
        "closes": "This setup page closes itself now.",
        "left_open": "This page stays open for another {minutes} minutes.",
        "left_soon": (
            "This page closes in {time}. Take the next step now: each one keeps it open longer."
        ),
        "note_no_magicdns": NO_MAGICDNS_NOTE,
        "note_port_80_busy": PORT_80_BUSY_NOTE,
        "cause_no_tun": NO_TUN_CAUSE,
        "cause_settings": SETTINGS_CAUSE,
        "cause_daemon": DAEMON_CAUSE,
    },
    "de": {
        "title": "palaia einrichten",
        "step_code": "Code",
        "step_network": "Privates Netzwerk",
        "step_cloud": "Cloud-Zugang",
        "step_done": "Fertig",
        "code_title": "palaia einrichten",
        "code_intro": "Gib den Setup-Code ein, den du bekommen hast.",
        "code_label": "Setup-Code",
        "continue": "Weiter",
        "wrong_code": "Dieser Code stimmt nicht.",
        "not_found": "Nicht gefunden.",
        "failed": "Etwas ist schiefgegangen: {reason}",
        "failed_join": (
            "Tailscale konnte diesen Server nicht mit deinem privaten Netzwerk verbinden ({said})."
        ),
        "failed_join_silent": (
            "Tailscale konnte diesen Server nicht mit deinem privaten Netzwerk verbinden."
        ),
        "preparing_title": "Die Verbindung wird vorbereitet",
        "few_seconds": "Das dauert ein paar Sekunden.",
        "join_title": "Verbinde diesen Server mit deinem privaten Netzwerk",
        "join_text": (
            "Melde dich mit dem Tailscale-Konto an, das du auf deinen eigenen Geräten "
            "nutzt. Danach erreichen sich deine Geräte und dieser Server privat."
        ),
        "join_button": "Mit Tailscale verbinden",
        "join_moves_on": "Die Seite geht von selbst weiter, sobald du angemeldet bist.",
        "cloud_check_title": "Der Cloud-Zugang wird eingerichtet",
        "cloud_title": "Lass ChatGPT und Claude palaia erreichen",
        "cloud_text": (
            "KI-Apps in der Cloud verbinden sich über das Internet. Tailscale kann "
            "<strong>nur palaias KI-Verbindung</strong> per HTTPS an diesen Server "
            "weiterleiten; das Dashboard bleibt in deinem privaten Netzwerk. Jede App "
            "muss sich trotzdem anmelden."
        ),
        "cloud_allow_text": (
            "Dein Tailscale-Netzwerk erlaubt das noch nicht. Öffne den Link, erlaube es "
            "und komm dann hierher zurück."
        ),
        "cloud_allow": "In Tailscale erlauben",
        "cloud_skip": "Privat lassen",
        "cloud_later": "Du kannst den Cloud-Zugang auch später einschalten.",
        "done_title": "Fertig",
        "done_text": "Dieser Server ist jetzt in deinem privaten Netzwerk.",
        "cloud_ready": "Der Cloud-Zugang ist unter {url} bereit. Fertig einrichten "
        "kannst du ihn in palaia.",
        "cloud_off": "Der Cloud-Zugang ist aus. Du kannst ihn später einschalten.",
        "cloud_off_because": (
            "Der Cloud-Zugang ist aus ({reason}). Du kannst ihn später einschalten."
        ),
        "cloud_ports_taken": (
            "alle drei Ports, die Funnel anbietet (443, 8443 und 10000), nutzen schon andere "
            "Serve- oder Funnel-Einträge dieses Servers, und palaia lässt sie, wie sie sind"
        ),
        "cloud_port_note": (
            "Port 443 des Tailscale-Namens dieses Servers nutzt schon ein anderer Serve- oder "
            "Funnel-Eintrag, den palaia lässt, wie er ist. Deshalb endet die Cloud-Adresse "
            "auf :{port}."
        ),
        "cloud_timeout": "niemand hat den Cloud-Zugang rechtzeitig erlaubt",
        "cloud_not_on": "Tailscale hat Funnel nicht eingeschaltet",
        "start_failed": "Tailscale ließ sich nicht starten: {error}",
        "opens_at": (
            "In ein, zwei Minuten öffnet sich palaia unter {link}, auf jedem Gerät mit "
            "eingeschalteter Tailscale-App."
        ),
        "full_name": "Vollständiger Name: {name}",
        "closes": "Diese Einrichtungsseite schließt sich jetzt von selbst.",
        "left_open": "Diese Seite bleibt noch {minutes} Minuten offen.",
        "left_soon": (
            "Diese Seite schließt sich in {time}. Mach jetzt den nächsten Schritt: Jeder hält "
            "sie länger offen."
        ),
        "note_no_magicdns": (
            "In deinem Tailscale-Netzwerk ist MagicDNS ausgeschaltet. Deshalb hat palaia "
            "dort keinen Namen und öffnet sich über seine Nummer. Schalte MagicDNS in der "
            "Admin-Konsole von Tailscale unter DNS ein, dann öffnest du palaia über seinen "
            "Namen."
        ),
        "note_port_80_busy": (
            "Port 80 auf der Tailnet-Adresse dieses Servers nutzt schon ein anderes "
            "Programm. Deshalb behält palaia seine Portnummer."
        ),
        "cause_no_tun": (
            "Diesem Server fehlt /dev/net/tun, das Tailscale braucht. Bei Servern auf "
            "Container-Basis (LXC, OpenVZ) fehlt es oft: Schalte TUN/TAP im Kundenbereich "
            "deines Anbieters ein oder nimm einen Server auf VM-Basis (KVM)."
        ),
        "cause_settings": (
            "Tailscale hat auf diesem Server schon eigene Einstellungen, auf die sich ein "
            "anderer Dienst verlassen kann, und palaia ändert keine davon. Wer Tailscale hier "
            "eingerichtet hat, verbindet es mit diesen Einstellungen wieder (der Befehl, den "
            "Tailscale oben nennt, behält sie bei); starte danach das Installationsprogramm "
            "noch einmal: palaia nutzt dann diese Verbindung mit. Nimm hier nie '--reset': "
            "Das verwirft diese Einstellungen."
        ),
        "cause_daemon": (
            "Der Hintergrunddienst von Tailscale (tailscaled) läuft nicht; "
            "'journalctl -u tailscaled' zeigt, warum."
        ),
    },
    "es": {
        "title": "Configurar palaia",
        "step_code": "Código",
        "step_network": "Red privada",
        "step_cloud": "Acceso en la nube",
        "step_done": "Listo",
        "code_title": "Configura palaia",
        "code_intro": "Escribe el código de configuración que te dieron.",
        "code_label": "Código de configuración",
        "continue": "Continuar",
        "wrong_code": "Ese código no es correcto.",
        "not_found": "No encontrado.",
        "failed": "Algo salió mal: {reason}",
        "failed_join": "Tailscale no pudo conectar este servidor a tu red privada ({said}).",
        "failed_join_silent": "Tailscale no pudo conectar este servidor a tu red privada.",
        "preparing_title": "Preparando la conexión",
        "few_seconds": "Esto tarda unos segundos.",
        "join_title": "Conecta este servidor a tu red privada",
        "join_text": (
            "Inicia sesión con la cuenta de Tailscale que usas en tus propios dispositivos. "
            "Así tus dispositivos y este servidor se comunican de forma privada."
        ),
        "join_button": "Conectar con Tailscale",
        "join_moves_on": "Esta página avanza sola en cuanto inicies sesión.",
        "cloud_check_title": "Configurando el acceso en la nube",
        "cloud_title": "Deja que ChatGPT y Claude lleguen a palaia",
        "cloud_text": (
            "Las apps de IA en la nube se conectan desde internet. Tailscale puede reenviar "
            "<strong>solo la conexión de IA de palaia</strong> a este servidor por HTTPS; "
            "el panel se queda en tu red privada. Cada app tiene que iniciar sesión igualmente."
        ),
        "cloud_allow_text": (
            "Tu red de Tailscale todavía no lo permite. Abre el enlace, permítelo y luego "
            "vuelve aquí."
        ),
        "cloud_allow": "Permitir en Tailscale",
        "cloud_skip": "Mantenerlo privado",
        "cloud_later": "Puedes activar el acceso en la nube más tarde.",
        "done_title": "Listo",
        "done_text": "Este servidor ya está en tu red privada.",
        "cloud_ready": (
            "El acceso en la nube está listo en {url}; terminas de configurarlo en palaia."
        ),
        "cloud_off": "El acceso en la nube está desactivado. Puedes activarlo más tarde.",
        "cloud_off_because": (
            "El acceso en la nube está desactivado ({reason}). Puedes activarlo más tarde."
        ),
        "cloud_ports_taken": (
            "los tres puertos que ofrece Funnel (443, 8443 y 10000) ya los usan otras entradas "
            "de Serve o Funnel de este servidor, y palaia las deja como están"
        ),
        "cloud_port_note": (
            "El puerto 443 del nombre de Tailscale de este servidor ya lo usa otra entrada de "
            "Serve o Funnel, que palaia deja como está; por eso su dirección en la nube "
            "termina en :{port}."
        ),
        "cloud_timeout": "nadie permitió el acceso en la nube a tiempo",
        "cloud_not_on": "Tailscale no activó Funnel",
        "start_failed": "no se pudo iniciar Tailscale: {error}",
        "opens_at": (
            "En un par de minutos, palaia se abre en {link} en cualquier dispositivo con la "
            "app de Tailscale activada."
        ),
        "full_name": "Nombre completo: {name}",
        "closes": "Esta página de configuración se cierra sola ahora.",
        "left_open": "Esta página sigue abierta {minutes} minutos más.",
        "left_soon": (
            "Esta página se cierra en {time}. Da el siguiente paso ahora: cada paso la mantiene "
            "abierta más tiempo."
        ),
        "note_no_magicdns": (
            "Tu red de Tailscale tiene MagicDNS desactivado, así que palaia no tiene nombre "
            "allí y se abre por su número; activa MagicDNS en DNS, en la consola de "
            "administración de Tailscale, para abrirlo por su nombre."
        ),
        "note_port_80_busy": (
            "El puerto 80 de la dirección de tailnet de este servidor ya lo usa otro programa, "
            "así que palaia mantiene su número de puerto."
        ),
        "cause_no_tun": (
            "A este servidor le falta /dev/net/tun, que Tailscale necesita. A los servidores "
            "basados en contenedores (LXC, OpenVZ) les suele faltar: activa TUN/TAP en el "
            "panel de control de tu proveedor o usa un servidor basado en VM (KVM)."
        ),
        "cause_settings": (
            "Tailscale ya tiene en este servidor ajustes propios, de los que puede depender "
            "otro servicio, y palaia no cambia ninguno. Quien configuró Tailscale aquí lo "
            "vuelve a conectar con esos ajustes (el comando que Tailscale indica arriba los "
            "conserva); después ejecuta de nuevo el instalador: palaia comparte entonces esa "
            "conexión. No uses nunca '--reset' aquí: borra esos ajustes."
        ),
        "cause_daemon": (
            "El servicio en segundo plano de Tailscale (tailscaled) no está en marcha; "
            "'journalctl -u tailscaled' muestra por qué."
        ),
    },
    "fr": {
        "title": "Configurer palaia",
        "step_code": "Code",
        "step_network": "Réseau privé",
        "step_cloud": "Accès cloud",
        "step_done": "Terminé",
        "code_title": "Configure palaia",
        "code_intro": "Saisis le code de configuration que tu as reçu.",
        "code_label": "Code de configuration",
        "continue": "Continuer",
        "wrong_code": "Ce code n'est pas le bon.",
        "not_found": "Introuvable.",
        "failed": "Un problème est survenu : {reason}",
        "failed_join": "Tailscale n'a pas pu connecter ce serveur à ton réseau privé ({said}).",
        "failed_join_silent": "Tailscale n'a pas pu connecter ce serveur à ton réseau privé.",
        "preparing_title": "Préparation de la connexion",
        "few_seconds": "Cela prend quelques secondes.",
        "join_title": "Connecte ce serveur à ton réseau privé",
        "join_text": (
            "Connecte-toi avec le compte Tailscale que tu utilises sur tes propres appareils. "
            "Tes appareils et ce serveur se joignent ensuite en privé."
        ),
        "join_button": "Connecter avec Tailscale",
        "join_moves_on": "Cette page continue d'elle-même dès que la connexion est faite.",
        "cloud_check_title": "Configuration de l'accès cloud",
        "cloud_title": "Laisse ChatGPT et Claude joindre palaia",
        "cloud_text": (
            "Les apps d'IA dans le cloud se connectent depuis internet. Tailscale peut "
            "transmettre <strong>uniquement la connexion d'IA de palaia</strong> à ce serveur "
            "en HTTPS ; le tableau de bord reste sur ton réseau privé. Chaque app doit quand "
            "même se connecter."
        ),
        "cloud_allow_text": (
            "Ton réseau Tailscale ne l'autorise pas encore. Ouvre le lien, autorise-le, puis "
            "reviens ici."
        ),
        "cloud_allow": "Autoriser dans Tailscale",
        "cloud_skip": "Garder privé",
        "cloud_later": "Tu peux activer l'accès cloud plus tard.",
        "done_title": "Terminé",
        "done_text": "Ce serveur est maintenant sur ton réseau privé.",
        "cloud_ready": (
            "L'accès cloud est prêt à l'adresse {url} ; tu termines sa configuration dans palaia."
        ),
        "cloud_off": "L'accès cloud est désactivé. Tu peux l'activer plus tard.",
        "cloud_off_because": "L'accès cloud est désactivé ({reason}). Tu peux l'activer plus tard.",
        "cloud_ports_taken": (
            "les trois ports que propose Funnel (443, 8443 et 10000) sont déjà utilisés par "
            "d'autres entrées Serve ou Funnel de ce serveur, et palaia les laisse telles quelles"
        ),
        "cloud_port_note": (
            "Le port 443 du nom Tailscale de ce serveur est déjà utilisé par une autre entrée "
            "Serve ou Funnel, que palaia laisse telle quelle ; son adresse cloud se termine "
            "donc par :{port}."
        ),
        "cloud_timeout": "personne n'a autorisé l'accès cloud à temps",
        "cloud_not_on": "Tailscale n'a pas activé Funnel",
        "start_failed": "impossible de démarrer Tailscale : {error}",
        "opens_at": (
            "D'ici une minute ou deux, palaia s'ouvre à l'adresse {link} sur tout appareil où "
            "l'app Tailscale est activée."
        ),
        "full_name": "Nom complet : {name}",
        "closes": "Cette page de configuration se ferme maintenant d'elle-même.",
        "left_open": "Cette page reste ouverte encore {minutes} minutes.",
        "left_soon": (
            "Cette page se ferme dans {time}. Passe à l'étape suivante maintenant : chacune la "
            "garde ouverte plus longtemps."
        ),
        "note_no_magicdns": (
            "MagicDNS est désactivé dans ton réseau Tailscale : palaia n'y a donc pas de nom et "
            "s'ouvre par son numéro. Active MagicDNS sous DNS dans la console d'administration "
            "de Tailscale pour l'ouvrir par son nom."
        ),
        "note_port_80_busy": (
            "Le port 80 de l'adresse tailnet de ce serveur est déjà utilisé par un autre "
            "programme : palaia garde donc son numéro de port."
        ),
        "cause_no_tun": (
            "Il manque à ce serveur /dev/net/tun, dont Tailscale a besoin. Les serveurs à base "
            "de conteneurs (LXC, OpenVZ) en sont souvent privés : active TUN/TAP dans le "
            "panneau de ton hébergeur, ou prends un serveur à base de VM (KVM)."
        ),
        "cause_settings": (
            "Tailscale a déjà ses propres réglages sur ce serveur, dont un autre service peut "
            "dépendre, et palaia n'en change aucun. La personne qui a configuré Tailscale ici "
            "le reconnecte avec ces réglages (la commande que Tailscale indique ci-dessus les "
            "conserve) ; relance ensuite l'installateur : palaia partage alors cette connexion. "
            "N'utilise jamais '--reset' ici : cela supprime ces réglages."
        ),
        "cause_daemon": (
            "Le service d'arrière-plan de Tailscale (tailscaled) ne tourne pas ; "
            "'journalctl -u tailscaled' indique pourquoi."
        ),
    },
    "it": {
        "title": "Configura palaia",
        "step_code": "Codice",
        "step_network": "Rete privata",
        "step_cloud": "Accesso cloud",
        "step_done": "Fatto",
        "code_title": "Configura palaia",
        "code_intro": "Inserisci il codice di configurazione che hai ricevuto.",
        "code_label": "Codice di configurazione",
        "continue": "Continua",
        "wrong_code": "Questo codice non è corretto.",
        "not_found": "Non trovato.",
        "failed": "Qualcosa è andato storto: {reason}",
        "failed_join": (
            "Tailscale non è riuscito a collegare questo server alla tua rete privata ({said})."
        ),
        "failed_join_silent": (
            "Tailscale non è riuscito a collegare questo server alla tua rete privata."
        ),
        "preparing_title": "Preparazione della connessione",
        "few_seconds": "Ci vuole qualche secondo.",
        "join_title": "Collega questo server alla tua rete privata",
        "join_text": (
            "Accedi con l'account Tailscale che usi sui tuoi dispositivi. Poi i tuoi "
            "dispositivi e questo server si raggiungono in privato."
        ),
        "join_button": "Collega con Tailscale",
        "join_moves_on": "Questa pagina va avanti da sola appena hai effettuato l'accesso.",
        "cloud_check_title": "Configurazione dell'accesso cloud",
        "cloud_title": "Fai raggiungere palaia a ChatGPT e Claude",
        "cloud_text": (
            "Le app di AI nel cloud si collegano da internet. Tailscale può inoltrare "
            "<strong>solo la connessione AI di palaia</strong> a questo server via HTTPS; "
            "la dashboard resta nella tua rete privata. Ogni app deve comunque accedere."
        ),
        "cloud_allow_text": (
            "La tua rete Tailscale non lo consente ancora. Apri il link, consentilo, poi torna qui."
        ),
        "cloud_allow": "Consenti in Tailscale",
        "cloud_skip": "Lascialo privato",
        "cloud_later": "Puoi attivare l'accesso cloud più tardi.",
        "done_title": "Fatto",
        "done_text": "Questo server ora è nella tua rete privata.",
        "cloud_ready": "L'accesso cloud è pronto all'indirizzo {url}: lo completi in palaia.",
        "cloud_off": "L'accesso cloud è disattivato. Puoi attivarlo più tardi.",
        "cloud_off_because": (
            "L'accesso cloud è disattivato ({reason}). Puoi attivarlo più tardi."
        ),
        "cloud_ports_taken": (
            "tutte e tre le porte che Funnel offre (443, 8443 e 10000) sono già usate da altre "
            "voci Serve o Funnel di questo server, e palaia le lascia come sono"
        ),
        "cloud_port_note": (
            "La porta 443 del nome Tailscale di questo server è già usata da un'altra voce "
            "Serve o Funnel, che palaia lascia com'è, quindi il suo indirizzo cloud finisce "
            "con :{port}."
        ),
        "cloud_timeout": "nessuno ha consentito l'accesso cloud in tempo",
        "cloud_not_on": "Tailscale non ha attivato Funnel",
        "start_failed": "impossibile avviare Tailscale: {error}",
        "opens_at": (
            "Tra un paio di minuti palaia si apre all'indirizzo {link}, su qualsiasi "
            "dispositivo con l'app Tailscale attiva."
        ),
        "full_name": "Nome completo: {name}",
        "closes": "Questa pagina di configurazione ora si chiude da sola.",
        "left_open": "Questa pagina resta aperta ancora per {minutes} minuti.",
        "left_soon": (
            "Questa pagina si chiude tra {time}. Fai subito il passo successivo: ogni passo la "
            "tiene aperta più a lungo."
        ),
        "note_no_magicdns": (
            "Nella tua rete Tailscale MagicDNS è disattivato, quindi lì palaia non ha un nome e "
            "si apre con il suo numero; attiva MagicDNS sotto DNS nella console di "
            "amministrazione di Tailscale per aprirlo con il suo nome."
        ),
        "note_port_80_busy": (
            "La porta 80 dell'indirizzo tailnet di questo server è già usata da un altro "
            "programma, quindi palaia mantiene il suo numero di porta."
        ),
        "cause_no_tun": (
            "A questo server manca /dev/net/tun, che serve a Tailscale. Sui server basati su "
            "container (LXC, OpenVZ) spesso manca: attiva TUN/TAP nel pannello di controllo "
            "del tuo provider o usa un server basato su VM (KVM)."
        ),
        "cause_settings": (
            "Tailscale ha già impostazioni proprie su questo server, da cui un altro servizio "
            "può dipendere, e palaia non ne cambia nessuna. Chi ha configurato Tailscale qui lo "
            "ricollega con quelle impostazioni (il comando che Tailscale indica sopra le "
            "mantiene); poi esegui di nuovo l'installer: palaia condivide allora quella "
            "connessione. Non usare mai '--reset' qui: elimina quelle impostazioni."
        ),
        "cause_daemon": (
            "Il servizio in background di Tailscale (tailscaled) non è in esecuzione; "
            "'journalctl -u tailscaled' mostra perché."
        ),
    },
}
LANGUAGES = tuple(TEXT)  # the first one is the fallback
#: The English texts the program reports in, and the keys the page says them by.
CAUSE_KEYS = {
    NO_TUN_CAUSE: "cause_no_tun",
    SETTINGS_CAUSE: "cause_settings",
    DAEMON_CAUSE: "cause_daemon",
}
CLOUD_REASON_KEYS = {
    FUNNEL_PORTS_TAKEN: "cloud_ports_taken",
    CLOUD_TIMEOUT: "cloud_timeout",
    CLOUD_NOT_ON: "cloud_not_on",
}


def pick_language(accept_language):
    """The page's language from an Accept-Language header (RFC 9110 §12.5.4).

    The supported language the browser weighs highest; at equal weight the
    one it names first; English when it names none (or only with q=0).
    """
    best, best_q = LANGUAGES[0], 0.0
    for part in (accept_language or "").split(","):
        tag, *params = part.split(";")
        weight = 1.0
        for param in params:
            name, _, value = param.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    weight = float(value)
                except ValueError:
                    weight = 0.0
        primary = tag.strip().lower().split("-")[0]
        if primary in LANGUAGES and weight > best_q:
            best, best_q = primary, weight
    return best


def render(body, lang):
    return PAGE.format(body=body, lang=lang, title=html.escape(TEXT[lang]["title"]))


def steps(active, t):
    names = (t["step_code"], t["step_network"], t["step_cloud"], t["step_done"])
    marks = (f'<span class="{"on" if i == active else ""}">{n}</span>' for i, n in enumerate(names))
    return '<div class="steps">' + "".join(marks) + "</div>"


def code_form(t, error="", left=None):
    hint = f'<p class="err" role="alert">{html.escape(error)}</p>' if error else ""
    return (
        steps(0, t) + f"<h1>{t['code_title']}</h1>"
        f"<p>{t['code_intro']}</p>"
        f"{hint}"
        f'<form method="get" action="/connect"><label for="code">{t["code_label"]}</label>'
        '<input id="code" name="code" autocomplete="off" autofocus required '
        'placeholder="XXXX-XXXX-XXXX"><div class="row">'
        f'<button type="submit">{t["continue"]}</button>'
        "</div></form>" + ("" if left is None else time_left(left, t))
    )


def left_text(left, t):
    """What the page says about the `left` seconds it has: (CSS class, text).

    Whole minutes while there is plenty, minutes and seconds as a warning in
    the last WARN_BEFORE seconds (#732). The script from time_left() counts
    down in the browser the same way.
    """
    seconds = math.ceil(left)
    if seconds <= 0:
        return "muted", t["closes"]
    if seconds > WARN_BEFORE:
        return "muted", t["left_open"].format(minutes=math.ceil(seconds / 60))
    return "err", t["left_soon"].format(time=f"{seconds // 60}:{seconds % 60:02d}")


def time_left(left, t):
    """The line saying how long the page stays open, and the script that
    counts it down; poll_script() moves its end when a step on the page —
    perhaps in another tab — gave the page more time."""
    css, text = left_text(left, t)
    words = json.dumps(
        {"open": t["left_open"], "soon": t["left_soon"], "over": t["closes"]}, ensure_ascii=False
    ).replace("<", "\\u003c")
    return (
        f'<p class="{css}" id="left">{text}</p>'
        f"<script>const T={words},W={WARN_BEFORE};let end=Date.now()+{round(left * 1000)};"
        "function setLeft(s){end=Date.now()+s*1000;show();}"
        "function show(){const e=document.getElementById('left'),"
        "s=Math.max(0,Math.ceil((end-Date.now())/1000));"
        "e.className=s>0&&s<=W?'err':'muted';"
        "e.textContent=s<=0?T.over:s>W?T.open.replace('{minutes}',Math.ceil(s/60))"
        ":T.soon.replace('{time}',Math.floor(s/60)+':'+String(s%60).padStart(2,'0'));}"
        "setInterval(show,1000);</script>"
    )


def poll_script(code, shown):
    """Reload once the phase differs from the one this page shows — also when
    it changed between rendering and the first poll; otherwise keep the time
    line to the page's own time."""
    status_url = "/status?code=" + html.escape(normalise(code))
    return (
        f'<script>const p="{html.escape(shown)}";setInterval(async()=>{{try{{'
        f'const r=await fetch("{status_url}");const s=await r.json();'
        "if(s.phase!==p)location.reload();else setLeft(s.left);}catch(e){}},2500)</script>"
    )


def phase(state):
    if state.failed:
        return "failed"
    if not state.ip:
        return "join" if state.login_url else "preparing"
    if state.cloud is not None and state.cloud.result is None:
        return "cloud-link" if state.cloud.link else "cloud-check"
    return "done"


def start_failed_text(error: str, t: dict[str, str]) -> str:
    """`tailscale` could not start: palaia's words in the page's language,
    the system's own (`error`) as they are."""
    return t["start_failed"].format(error=html.escape(error))


def failure_text(state, t):
    """Why the join failed, in the page's language; Tailscale's own words stay its own."""
    if state.start_error is not None:
        return start_failed_text(state.start_error, t)
    if state.failed_said is None:
        return html.escape(state.failed)
    said = (
        t["failed_join"].format(said=html.escape(state.failed_said))
        if state.failed_said
        else t["failed_join_silent"]
    )
    cause = CAUSE_KEYS.get(state.failed_cause)
    return f"{said} {t[cause]}" if cause else said


def connect_body(state, code, t):
    """The screen behind the code. Its Tailscale buttons lead through the
    page (/login, /allow), so opening one counts as a step on it (#732)."""
    current = phase(state)
    safe_code = html.escape(normalise(code))
    if current == "failed":
        reason = failure_text(state, t)
        return steps(1, t) + f'<p class="err">{t["failed"].format(reason=reason)}</p>'
    if current == "done":
        return done_body(state, t)
    waiting = time_left(state.left(), t) + poll_script(code, current)
    if current == "preparing":
        return steps(1, t) + f"<h1>{t['preparing_title']}</h1><p>{t['few_seconds']}</p>" + waiting
    if current == "join":
        return (
            steps(1, t) + f"<h1>{t['join_title']}</h1>"
            f"<p>{t['join_text']}</p>"
            f'<div class="row"><a class="btn" href="/login?code={safe_code}" '
            f'target="_blank" rel="noopener">{t["join_button"]}</a></div>'
            f'<p class="muted">{t["join_moves_on"]}</p>' + waiting
        )
    if current == "cloud-check":
        return steps(2, t) + f"<h1>{t['cloud_check_title']}</h1><p>{t['few_seconds']}</p>" + waiting
    return (
        steps(2, t) + f"<h1>{t['cloud_title']}</h1>"
        f"<p>{t['cloud_text']}</p>"
        f"<p>{t['cloud_allow_text']}</p>"
        f'<div class="row"><a class="btn" href="/allow?code={safe_code}" '
        f'target="_blank" rel="noopener">{t["cloud_allow"]}</a>'
        f'<form method="post" action="/skip?code={safe_code}">'
        f'<button class="ghost" type="submit">{t["cloud_skip"]}</button></form></div>'
        f'<p class="muted">{t["cloud_later"]}</p>' + waiting
    )


def done_body(state, t):
    url, full, note = state.address or (f"http://{state.ip}:{state.port}/", "", "")
    cloud = state.cloud
    if cloud is None:
        cloud_line = ""
    elif cloud.url:
        ready = t["cloud_ready"].format(url=f"<code>{html.escape(cloud.url)}</code>")
        port = funnel_other_port(cloud.url)
        cloud_line = f'<p class="ok">{ready}</p>' + (
            f'<p class="muted">{t["cloud_port_note"].format(port=port)}</p>' if port else ""
        )
    elif cloud.result == "skipped":
        cloud_line = f'<p class="muted">{t["cloud_off"]}</p>'
    elif cloud.start_error is not None:
        said = start_failed_text(cloud.start_error, t)
        cloud_line = f'<p class="muted">{t["cloud_off_because"].format(reason=said)}</p>'
    else:
        reason = CLOUD_REASON_KEYS.get(cloud.result or "")
        said = t[reason] if reason else html.escape(cloud.result or "")
        cloud_line = f'<p class="muted">{t["cloud_off_because"].format(reason=said)}</p>'
    link = f'<a href="{html.escape(url)}">{html.escape(url)}</a>'
    full_name = t["full_name"].format(name=f"<code>{html.escape(full)}</code>")
    return (
        steps(3, t) + f"<h1>{t['done_title']}</h1><p>{t['done_text']}</p>"
        f"{cloud_line}"
        f"<p>{t['opens_at'].format(link=link)}</p>"
        + (f'<p class="muted">{full_name}</p>' if full else "")
        + (f'<p class="muted">{t[note]}</p>' if note else "")
        + f'<p class="muted">{t["closes"]}</p>'
    )


def tailscale_link(state, path):
    """Where "Connect with Tailscale" (/login) or "Allow in Tailscale"
    (/allow) leads while its screen is current; None once it is not."""
    current = phase(state)
    if path == "/login" and current == "join":
        return state.login_url
    if path == "/allow" and current == "cloud-link":
        return state.cloud.link
    return None


class BoundedServer(ThreadingHTTPServer):
    """One thread per connection, but never more than MAX_CLIENTS at once."""

    daemon_threads = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.slots = threading.BoundedSemaphore(MAX_CLIENTS)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def make_handler(state):
    class Handler(BaseHTTPRequestHandler):
        timeout = CLIENT_TIMEOUT

        def log_message(self, *args):
            pass

        def lang(self):
            return pick_language(self.headers.get("Accept-Language"))

        def page(self, status, body):
            lang = self.lang()
            self.send(status, render(body, lang), lang=lang)

        def send(self, status, body, ctype="text/html; charset=utf-8", location=None, lang=None):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if lang:
                self.send_header("Content-Language", lang)
                self.send_header("Vary", "Accept-Language")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            if location:
                self.send_header("Location", location)
            self.end_headers()
            self.wfile.write(data)

        def checked(self):
            parsed = urlparse(self.path)
            code = parse_qs(parsed.query).get("code", [""])[0]
            if state.code_ok(code):
                return parsed.path, code
            time.sleep(WRONG_CODE_DELAY)
            if parsed.path == "/status":
                self.send(403, json.dumps({"joined": False}), "application/json")
            else:
                t = TEXT[self.lang()]
                self.page(403, code_form(t, t["wrong_code"], state.left()))
            return None, None

        def do_GET(self):
            path = urlparse(self.path).path
            t = TEXT[self.lang()]
            if path == "/":
                return self.page(200, code_form(t, left=state.left()))
            if path not in ("/connect", "/status", "/login", "/allow"):
                return self.page(404, f"<p>{t['not_found']}</p>")
            path, code = self.checked()
            if path is None:
                return None
            if path == "/status":
                # An open page polls this by itself: no step, so no more time.
                answer = {
                    "joined": bool(state.ip),
                    "phase": phase(state),
                    "left": math.ceil(state.left()),
                }
                return self.send(200, json.dumps(answer), "application/json")
            # The code entered, or a Tailscale link opened: a step on the page.
            state.touch()
            if path == "/connect":
                return self.page(200, connect_body(state, code, t))
            return self.send(
                303, "", location=tailscale_link(state, path) or f"/connect?code={normalise(code)}"
            )

        def do_POST(self):
            if urlparse(self.path).path != "/skip":
                return self.page(404, f"<p>{TEXT[self.lang()]['not_found']}</p>")
            path, code = self.checked()
            if path is None:
                return None
            if state.cloud is not None:
                state.cloud.skip()
            return self.send(303, "", location=f"/connect?code={normalise(code)}")

    return Handler


def page_main(args):
    code = os.environ.get("PALAIA_SETUP_CODE", "").strip() or new_code()
    if len(normalise(code)) < 8:
        log("ERROR: PALAIA_SETUP_CODE is shorter than 8 characters.")
        return 2

    state = State(code, args.hub_port, args.timeout)
    if tailnet_ip():
        log("this server is already on a tailnet — nothing to set up.")
        return 0

    # A plain `kill` (SIGTERM) or a closed terminal (SIGHUP) must still run the
    # clean-up below, not leave the page or a pending login behind.
    def stop(signum, _frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)

    try:
        server = BoundedServer((args.bind, args.port), make_handler(state))
    except OSError as exc:
        # Nothing was started yet, so there is nothing to clean up (#646).
        log(f"ERROR: cannot open port {args.port}: {exc.strerror or exc}.")
        return 4
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sockets = (args.tailscaled_socket,) if args.tailscaled_socket else TAILSCALED_SOCKETS
    # Kept before the login starts: a profile that appears later is its.
    profiles_before = saved_profiles(sockets)
    joiner = threading.Thread(
        target=run_tailscale, args=(state, args.hostname, args.login_server), daemon=True
    )
    joiner.start()
    print(
        "\n"
        "  ============================================================\n"
        f"   Open   http://{public_address()}:{args.port}/\n"
        f"   Code   {code}\n"
        "   Then click 'Connect with Tailscale' and log in.\n"
        "  ============================================================\n",
        flush=True,
    )

    try:
        # The tailnet is checked before the time is: a login finished in the
        # page's last moment still counts (#732).
        while not state.failed:
            ip = tailnet_ip()
            if ip:
                # Joining is a step too: the cloud step gets the full time.
                state.touch()
                # The address first: setting state.ip shows "Done", and that
                # screen must name palaia's address, not just its number.
                state.address = private_address(args.hub_port, args.port_80)
                state.ip = ip
                log(f"joined the tailnet as {ip}; palaia's address: {state.address[0]}")
                if args.cloud_target:
                    state.cloud = Cloud(args.cloud_target)
                    state.cloud.run(state.left)
                    log(f"cloud access: {state.cloud.url or state.cloud.result}.")
                time.sleep(args.linger)
                if state.cloud is not None and state.cloud.result == "skipped":
                    return 7
                return 0
            left = state.left()
            if left <= 0:
                break
            time.sleep(min(2.0, left))
    finally:
        state.stopping = True
        server.shutdown()
        server.server_close()
        if state.cloud is not None and state.cloud.proc and state.cloud.proc.poll() is None:
            state.cloud.proc.terminate()
        if state.proc and state.proc.poll() is None:
            state.proc.terminate()
            try:
                state.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                state.proc.kill()
        # Its last word first: a `tailscale up` that failed on its own says
        # so before the page reports how it ended.
        joiner.join(timeout=15)
        # A login finished at Tailscale while the page closed has joined the
        # server: no failure, and ending it would undo it (#732).
        late_ip = None if state.ip else tailnet_ip()
        if not state.ip and not late_ip:
            # Otherwise the login the page started ends here, so that
            # finishing it at Tailscale later cannot join the server (#751).
            late_ip = stop_pending_login(sockets, profiles_before)
    if late_ip:
        log(f"the Tailscale login finished as the page closed: joined the tailnet as {late_ip}.")
        return 6
    log(f"ERROR: {state.failed or 'nobody completed the setup page in time'} — the page is closed.")
    return 5 if state.failed else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["cloud"]:
        parser = argparse.ArgumentParser(description="Turn on cloud access (Tailscale Funnel).")
        parser.add_argument("--target", required=True, help="e.g. http://127.0.0.1:8422")
        parser.add_argument("--wait", type=int, default=600, help="seconds to wait for approval")
        parser.add_argument("--check-only", action="store_true", help="only report, change nothing")
        return cloud_main(parser.parse_args(argv[1:]))
    if argv[:1] == ["look"]:
        parser = argparse.ArgumentParser(description="Report Tailscale's settings; change nothing.")
        parser.add_argument("--target", required=True, help="palaia's cloud entry")
        return look_main(parser.parse_args(argv[1:]))
    port_80_help = "1 when the hub is also published on port 80 of the tailnet address"
    if argv[:1] == ["address"]:
        parser = argparse.ArgumentParser(description="Print palaia's private address.")
        parser.add_argument("--port", type=int, default=8420, help="where palaia answers")
        parser.add_argument("--port-80", type=int, choices=(0, 1), default=0, help=port_80_help)
        return address_main(parser.parse_args(argv[1:]))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8420, help="where this page listens")
    parser.add_argument("--hub-port", type=int, default=8420, help="where palaia will answer")
    parser.add_argument("--port-80", type=int, choices=(0, 1), default=0, help=port_80_help)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--hostname", default="palaia")
    parser.add_argument("--login-server", default="", help="a self-hosted control server")
    parser.add_argument("--cloud-target", default="", help="offer cloud access for this URL")
    parser.add_argument("--timeout", type=int, default=1800, help="seconds")
    parser.add_argument("--linger", type=int, default=30, help="seconds to show 'done'")
    parser.add_argument(
        "--tailscaled-socket",
        default="",
        help="tailscaled's local API socket (default: where its service puts it)",
    )
    return page_main(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
PALAIA_SETUP_PAGE
}

# Firewall. What keeps the hub private is the bind to the tailnet address
# below: Docker forwards its published ports before ufw sees them, so the hub
# needs no rule. An active ufw is someone's choice (issues #706, #823): the
# install changes none of its rules, so who may reach SSH or any other port
# stays exactly as it was (only the setup page's rule comes and goes while
# that page is open). One palaia's securing switched on (PALAIA_HARDEN) lets
# in the whole tailnet already. An inactive one is switched on only when
# asked (PALAIA_FIREWALL=on), because on a server that already runs other
# services it would cut them off; then SSH, including a non-standard sshd
# port, stays open.
firewall_rules() {
    case "$(ufw_state)" in
        active)
            log "ufw: on; palaia changed none of its rules."
            ;;
        inactive)
            if [ "${PALAIA_FIREWALL:-}" = "on" ]; then
                $SUDO ufw allow OpenSSH >/dev/null 2>&1 || true
                for ssh_port in $($SUDO ss -tlnpH 2>/dev/null | grep '"sshd"' | awk '{print $4}' | sed 's/.*://' | sort -u); do
                    $SUDO ufw allow "${ssh_port}/tcp" comment 'ssh' >/dev/null 2>&1 || true
                done
                $SUDO ufw allow in on tailscale0 to any port "${PORT}" proto tcp comment 'palaia hub, tailnet only' >/dev/null 2>&1 || true
                $SUDO ufw --force enable >/dev/null 2>&1 || true
                log "ufw: switched on (PALAIA_FIREWALL=on); SSH open, ${PORT}/tcp on tailscale0 only."
            fi
            ;;
    esac
}

# --- Which image (SPEC-501 amendment 2026-12-09, issue #783) -----------------
# The release version the tag $1 of palaia's image carries (the
# org.opencontainers.image.version annotation the release workflow sets):
# empty when the tag does not exist, "?" when the registry cannot say.
tag_version() {
    token="$(curl -fsS --max-time 15 "${REGISTRY_API}/token?service=ghcr.io&scope=repository:byte5ai/palaia:pull" </dev/null 2>/dev/null \
        | sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')" || token=""
    if [ -z "$token" ]; then
        echo "?"
        return 0
    fi
    manifest="$(curl -sS --max-time 15 -w '\nhttp=%{http_code}' -H "Authorization: Bearer ${token}" \
        -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json' \
        "${REGISTRY_API}/v2/byte5ai/palaia/manifests/$1" </dev/null 2>/dev/null)" || manifest=""
    case "$(printf '%s\n' "$manifest" | tail -n 1)" in
        http=404) return 0 ;;
        http=200) ;;
        *) echo "?"; return 0 ;;
    esac
    version="$(printf '%s\n' "$manifest" | grep -o '"org.opencontainers.image.version"[[:space:]]*:[[:space:]]*"[^"]*"' \
        | head -n 1 | sed 's/.*"\([^"]*\)"$/\1/')" || version=""
    echo "${version:-?}"
}

# Is version $1 newer than version $2? The hub's order (palaia_hub.update):
# SemVer precedence, a release above its test versions, and the text and
# digit runs of a test version compared run by run, so rc9 comes before rc10.
version_newer() {
    awk -v a="$1" -v b="$2" '
    function runs(id, out,    n, m) {
        n = 0
        while (id != "") {
            if (match(id, /^[0-9]+/) || match(id, /^[^0-9]+/)) {
                out[++n] = substr(id, 1, RLENGTH)
                id = substr(id, RLENGTH + 1)
            }
        }
        return n
    }
    function cmp_id(x, y,    rx, ry, nx, ny, i, dx, dy) {
        nx = runs(x, rx); ny = runs(y, ry)
        for (i = 1; i <= nx && i <= ny; i++) {
            dx = (rx[i] ~ /^[0-9]+$/); dy = (ry[i] ~ /^[0-9]+$/)
            if (dx && dy) { if (rx[i] + 0 != ry[i] + 0) return (rx[i] + 0 > ry[i] + 0) ? 1 : -1; continue }
            if (dx != dy) return dx ? -1 : 1
            if (rx[i] != ry[i]) return ("" rx[i] > "" ry[i]) ? 1 : -1
        }
        return (nx > ny) ? 1 : (nx < ny) ? -1 : 0
    }
    function cmp(x, y,    px, py, i, ax, ay, nx, ny, c) {
        sub(/\+.*/, "", x); sub(/\+.*/, "", y)
        px = ""; py = ""
        if ((i = index(x, "-")) > 0) { px = substr(x, i + 1); x = substr(x, 1, i - 1) }
        if ((i = index(y, "-")) > 0) { py = substr(y, i + 1); y = substr(y, 1, i - 1) }
        nx = split(x, ax, "."); ny = split(y, ay, ".")
        for (i = 1; i <= nx || i <= ny; i++)
            if (ax[i] + 0 != ay[i] + 0) return (ax[i] + 0 > ay[i] + 0) ? 1 : -1
        if (px == "" || py == "") return (px == py) ? 0 : (px == "") ? 1 : -1
        nx = split(px, ax, "."); ny = split(py, ay, ".")
        for (i = 1; i <= nx && i <= ny; i++)
            if ((c = cmp_id(ax[i], ay[i])) != 0) return c
        return (nx > ny) ? 1 : (nx < ny) ? -1 : 0
    }
    BEGIN { exit (cmp(a, b) > 0) ? 0 : 1 }'
}

# Sets IMAGE (unless PALAIA_IMAGE names one), IMAGE_NOTE (one plain line
# saying why, when the channel alone does not) and IMAGE_MISSING=1 when
# PALAIA_CHANNEL=stable asks for a release that does not exist yet.
resolve_image() {
    IMAGE_NOTE=""
    IMAGE_MISSING=""
    if [ -n "${PALAIA_IMAGE:-}" ]; then
        IMAGE="$PALAIA_IMAGE"
        return 0
    fi
    IMAGE="${IMAGE_REPO}:${CHANNEL}"
    case "$CHANNEL" in
        stable)
            [ -z "$(tag_version stable)" ] || return 0
            if [ -n "${PALAIA_CHANNEL:-}" ]; then
                IMAGE_MISSING=1
                IMAGE_NOTE="PALAIA_CHANNEL=stable: no release of palaia exists yet. Run this again without PALAIA_CHANNEL, or with PALAIA_CHANNEL=beta, to install the newest test version."
            else
                IMAGE="${IMAGE_REPO}:beta"
                IMAGE_NOTE="no release of palaia exists yet, so this installs a test version (the newest beta)."
            fi
            ;;
        beta)
            stable_version="$(tag_version stable)"
            beta_version="$(tag_version beta)"
            case "$stable_version" in ''|'?') return 0 ;; esac
            if [ -z "$beta_version" ] \
                || { [ "$beta_version" != "?" ] && version_newer "$stable_version" "$beta_version"; }; then
                IMAGE="${IMAGE_REPO}:stable"
                IMAGE_NOTE="PALAIA_CHANNEL=beta: the newest release (${stable_version}) is newer than the newest test version${beta_version:+ (${beta_version})}, so this installs the release."
            fi
            ;;
    esac
    return 0
}

# --- The update button (SPEC-501 amendment 2026-12-09, issue #783) ----------
# The hub cannot update itself (no Docker socket in its container). It writes
# host/update-request.json into its data volume instead; palaia-updater.path
# watches for that file and starts palaia-updater.service, which checks the
# request and runs this installer of the requested release with the image
# pinned to it and the options this install was made with. Nothing listens
# on a port. The helper writes host/updater.json, which turns the button on,
# once palaia-updater.path runs.
UPDATER_BIN="/usr/local/lib/palaia/palaia-updater"
UPDATER_UNITS="/etc/systemd/system"

# What a re-run needs to find this install again, one KEY=value per line;
# ports, data and the tailnet name it reads from the install itself, and
# cloud access and the AI tools' helper from CHOICES_FILE, as every run does.
# Never a key or code. The update helper keeps them for its re-runs, and the
# hub gets them (PALAIA_INSTALL_OPTIONS) to show the exact line that updates
# this install where the update button is missing (#822).
rerun_options() {
    echo "PALAIA_CONTAINER_NAME=${CONTAINER_NAME}"
    [ "${PALAIA_NO_TAILSCALE:-0}" != "1" ] || echo "PALAIA_NO_TAILSCALE=1"
    [ -z "${PALAIA_TS_LOGIN_SERVER:-}" ] || echo "PALAIA_TS_LOGIN_SERVER=${PALAIA_TS_LOGIN_SERVER}"
    [ -z "${PALAIA_TS_HOSTNAME:-}" ] || echo "PALAIA_TS_HOSTNAME=${PALAIA_TS_HOSTNAME}"
    [ -z "${PALAIA_VOLUME:-}" ] || echo "PALAIA_VOLUME=${VOLUME}"
}

install_updater() {
    if [ ! -d "$UPDATER_UNITS" ] || ! command -v systemctl >/dev/null 2>&1; then
        log "this server has no systemd, so the dashboard's update button stays off; run this command again to update palaia."
        return 0
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        log "installing python3 for the update button ..."
        $SUDO apt-get install -y python3 >/dev/null 2>&1 || true
    fi
    if ! command -v python3 >/dev/null 2>&1; then
        log "WARNING: python3 is not available, so the dashboard's update button stays off; run this command again to update palaia."
        return 0
    fi
    case "$VOLUME" in
        /*) host_dir="${VOLUME%/}/host" ;;
        *) host_dir="$($DOCKER volume inspect --format '{{.Mountpoint}}' "$VOLUME" 2>/dev/null)/host" || host_dir="" ;;
    esac
    case "$host_dir" in
        /?*/host) ;;
        *)
            log "WARNING: could not find where '${VOLUME}' keeps its files, so the dashboard's update button stays off; run this command again to update palaia."
            return 0 ;;
    esac
    case "$host_dir" in
        *[!A-Za-z0-9._/-]*)
            log "WARNING: palaia's data folder ${host_dir%/host} has characters in its name the update helper cannot watch, so the dashboard's update button stays off; run this command again to update palaia."
            return 0 ;;
    esac
    $SUDO mkdir -p "$(dirname "$UPDATER_BIN")"
    # shellcheck disable=SC2016
    updater_source | $SUDO sh -c 'umask 022; cat > "$1.new" && chmod 755 "$1.new" && mv -f "$1.new" "$1"' palaia "$UPDATER_BIN"
    updater_path_unit | sed "s|@HOST_DIR@|${host_dir}|g" | $SUDO tee "${UPDATER_UNITS}/palaia-updater.path" >/dev/null
    updater_service_unit | $SUDO tee "${UPDATER_UNITS}/palaia-updater.service" >/dev/null
    set --
    while IFS= read -r option; do
        set -- "$@" --option "$option"
    done <<PALAIA_RERUN_OPTIONS
$(rerun_options)
PALAIA_RERUN_OPTIONS
    $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
    # The service runs once at boot too: an update cut off by a power loss
    # then ends in a final status instead of `running` forever.
    $SUDO systemctl enable palaia-updater.path palaia-updater.service >/dev/null 2>&1 || true
    # A unit can also "start" without running (a condition not met): what
    # counts is that it runs now.
    $SUDO systemctl restart palaia-updater.path >/dev/null 2>&1 || true
    watcher=1
    $SUDO systemctl is-active --quiet palaia-updater.path >/dev/null 2>&1 || watcher=0
    # setup writes the configuration and host/, and turns the button on
    # (host/updater.json) only while the watcher runs: a watcher that did not
    # start leaves no button whose requests nobody acts on (#805).
    if ! $SUDO python3 -I "$UPDATER_BIN" setup --kind installer --host-dir "$host_dir" \
        --container "$CONTAINER_NAME" "$@" </dev/null >/dev/null; then
        if [ "$watcher" = "0" ]; then
            log "WARNING: the update helper did not start ('systemctl status palaia-updater.path' says why), so the dashboard's update button stays off; palaia runs, and running this command again updates it."
        else
            log "WARNING: the dashboard's update button could not be set up (journalctl has no more on it; ${host_dir} must be a plain folder). palaia runs; run this command again to update it."
        fi
        return 0
    fi
    log "update button: on — the dashboard can update palaia (helper palaia-updater.path; no open port)."
}

# The units, the same text the Pi image installs (pi-image/systemd/).
updater_path_unit() {
    cat <<'PALAIA_UPDATER_PATH'
# palaia v3 — the dashboard's update button, host half (SPEC-501 amendment
# 2026-12-09, issue #783). The hub writes host/update-request.json into its
# data volume; this starts palaia-updater.service when that file appears.
# Nothing listens on a port. @HOST_DIR@ is the volume's host/ folder on this
# server, filled in when the unit is installed.
[Unit]
Description=palaia: watch for an update the dashboard asks for
Documentation=https://github.com/byte5ai/palaia/issues/783

[Path]
PathExists=@HOST_DIR@/update-request.json
Unit=palaia-updater.service

[Install]
WantedBy=multi-user.target
PALAIA_UPDATER_PATH
}

updater_service_unit() {
    cat <<'PALAIA_UPDATER_SERVICE'
# palaia v3 — carries out an update the dashboard asked for (issue #783).
# Started by palaia-updater.path; reads /etc/palaia/updater.conf, checks the
# request, updates, and writes host/update-status.json. Runs as root because
# it replaces the palaia container; it opens no port.
#
# Every end of a run leaves a final status, so the hub never waits for one
# that is gone: a stop signal is turned into `failed` by the program itself;
# ExecStopPost runs after every end, also a kill or crash, and turns a status
# still `running` into `failed`; and at boot the service runs once, which
# does the same for an update cut off by a power loss.
[Unit]
Description=palaia: carry out an update the dashboard asked for
Documentation=https://github.com/byte5ai/palaia/issues/783
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/lib/palaia/palaia-updater run
ExecStopPost=/usr/bin/python3 -I /usr/local/lib/palaia/palaia-updater finish
TimeoutStartSec=3600

[Install]
WantedBy=multi-user.target
PALAIA_UPDATER_SERVICE
}

# The update helper, written to /usr/local/lib/palaia/palaia-updater
# (deploy/palaia-updater.py; test_palaia_updater.py keeps the two equal).
updater_source() {
    cat <<'PALAIA_UPDATER'
#!/usr/bin/env python3
# palaia v3 — host updater: the host half of the dashboard's update button
# (SPEC-501 amendment 2026-12-09, issue #783).
#
# The hub runs in a container without the Docker socket, so it cannot update
# itself. It writes a request into its own data volume instead
# (`/data/host/update-request.json`, on this server `<volume>/host/`), and a
# systemd path unit (palaia-updater.path) starts this program as root
# (palaia-updater.service) when the file appears. Nothing listens on a port.
#
#   run                 act on the request: check it, update, write the status
#   finish              after every end of a run (ExecStopPost): a status a
#                       killed or crashed run left `running` becomes `failed`
#   setup ...           write the configuration, create `host/` (owned by the
#                       hub's user) and, while palaia-updater.path watches
#                       for requests, `host/updater.json`, which tells the
#                       hub that the update button works here
#   remove-old-images   after an update that worked: delete palaia's own
#                       images that are older than the one before the update
#                       and that no container uses (the installer calls it at
#                       its end; `run` does it itself on a Pi)
#
# It accepts exactly one request shape:
#   {"action": "update", "version": "<semver>", "request_id": "<uuid4>",
#    "requested_at": "<ISO-8601 UTC>"}
# The version must be published as ghcr.io/byte5ai/palaia:<version> and newer
# than the running one. Anything else is rejected and nothing changes. Progress
# and result go to `host/update-status.json`.
#
#   installer install   runs the installer of that release
#                       (https://get.palaia.ai/v3.<version>/install) with the
#                       image pinned to that version and the options this
#                       server was installed with; it keeps data, ports, the
#                       tailnet name and cloud access. If the new version
#                       or its add-on supervisor (`<container>-addons`,
#                       ADR-008) does not start, it goes back to the one
#                       before.
#   Pi image            pulls the pinned image, writes it into the
#                       environment file of palaia.service and
#                       palaia-addons.service (the add-on supervisor, the
#                       same image) and restarts both; if the new version
#                       does not answer or its supervisor is not healthy,
#                       it restores the file and restarts the old version.
#                       The helper for the AI tools and its two units come
#                       out of the new image with it (issue #1237), as the
#                       installer takes them, and go back with it. Every
#                       failure after the first replaced file (a full disk,
#                       a unit that ran before and does not start again)
#                       puts all of them back, by a rename, and starts the
#                       units that ran before again. None of that needs free
#                       space or a log that can be written.
#
# The add-on supervisor counts as started once Docker reports it healthy:
# every install path gives it its own health check (it listens on its
# control socket; a socket file an earlier container left does not count),
# never the hub's HTTP check, which a container without a network can never
# pass.
#
# `host/` belongs to the hub's user, so everything in it is opened relative
# to the directory, never following a link, and written to a new file that is
# renamed into place: a hub that has been taken over cannot point this
# program, which runs as root, at another file.
#
# Only the unit's own environment can change where it downloads from
# (PALAIA_UPDATER_INSTALLER_BASE, PALAIA_UPDATER_REGISTRY; for tests), never
# the request. Standard library only; run with `python3 -I`.
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Iterator
from typing import Any

UPDATER_VERSION = 1
IMAGE_REPO = "ghcr.io/byte5ai/palaia"
REGISTRY_REPO = "byte5ai/palaia"
VERSION_ANNOTATION = "org.opencontainers.image.version"

REQUEST = "update-request.json"
TAKEN = REQUEST + ".taken"
STATUS = "update-status.json"
MARKER = "updater.json"
#: The systemd path unit that starts this program when a request appears.
WATCHER = "palaia-updater.path"

INSTALLER_BASE = os.environ.get("PALAIA_UPDATER_INSTALLER_BASE", "https://get.palaia.ai")
REGISTRY = os.environ.get("PALAIA_UPDATER_REGISTRY", "https://ghcr.io")
CONFIG = os.environ.get("PALAIA_UPDATER_CONFIG", "/etc/palaia/updater.conf")
LOCK = os.environ.get("PALAIA_UPDATER_LOCK", "/run/palaia-updater.lock")
WORK = os.environ.get("PALAIA_UPDATER_WORK", "/run")
#: The hub's user in the container (the image pins it, issue #329).
DATA_UID = int(os.environ.get("PALAIA_UPDATER_DATA_UID", "1000"))
#: How long one installer run, pull or restart may take.
STEP_TIMEOUT = int(os.environ.get("PALAIA_UPDATER_STEP_TIMEOUT", "3000"))
#: How long a restarted Pi hub may take to answer (arm64 starts slowly).
HEALTH_TIMEOUT = int(os.environ.get("PALAIA_UPDATER_HEALTH_TIMEOUT", "600"))
POLL_SECONDS = float(os.environ.get("PALAIA_UPDATER_POLL", "1"))

VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?")
UUID4_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
REQUESTED_AT_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?(Z|\+00:00)")
#: An absolute path without white space: host_dir also goes into a unit file.
HOST_DIR_RE = re.compile(r"/[^\s]*")
CONTAINER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
UNIT_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.@-]{0,250}\.service")
REQUEST_FIELDS = frozenset(("action", "version", "request_id", "requested_at"))
#: The installer options a re-run needs to find this install again. Ports,
#: data volume and tailnet name it reads from the running install itself.
INSTALL_OPTIONS = frozenset(
    (
        "PALAIA_CONTAINER_NAME",
        "PALAIA_NO_TAILSCALE",
        "PALAIA_CLOUD",
        "PALAIA_TS_LOGIN_SERVER",
        "PALAIA_TS_HOSTNAME",
        "PALAIA_VOLUME",
        "PALAIA_INSTALL_PORT",
        "PALAIA_CLOUD_PORT",
    )
)
MAX_REQUEST_BYTES = 4096
#: The helper for the AI tools (SPEC-701) as the hub image carries it: the
#: program and its two unit templates, whose @HELPER_USER@ the user it runs
#: as replaces (get-palaia.sh, tools_helper_extract and tools_helper_render).
TOOLS_IMAGE_DIR = "/usr/share/palaia/tools-helper"
TOOLS_HELPER_NAME = "palaia-tools-helper.py"
TOOLS_SOCKET = "palaia-tools.socket"
TOOLS_SERVICE = "palaia-tools.service"
TOOLS_USER_RE = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
MAX_TOOLS_FILE_BYTES = 4 * 1024 * 1024
#: This program, its configuration and its units on a Pi as the hub image
#: carries them (pi-image/build.sh installs the same files): an update
#: replaces them with the new image's, so the next run is the new updater.
UPDATER_IMAGE_DIR = "/usr/share/palaia/pi-updater"
UPDATER_PROGRAM = "palaia-updater"
UPDATER_CONF = "updater.conf"
UPDATER_PATH_UNIT = WATCHER
UPDATER_SERVICE = "palaia-updater.service"
UPDATER_SETUP_SERVICE = "palaia-updater-setup.service"
#: The Pi's environment file with the image to run, by the name its
#: :class:`HostFiles` knows it.
ENV_NAME = "palaia.env"
MAX_DOWNLOAD_BYTES = 4 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
LOG_TAIL_LINES = 20
_MANIFEST_ACCEPT = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)
_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017 - runs on Python 3.9+


def say(line: str) -> None:
    # The journal may take no more lines (a full disk); nothing waits for that.
    with contextlib.suppress(Exception):
        print(f"palaia-updater: {line}", flush=True)


class Rejected(Exception):
    """The request is not carried out; nothing was changed."""


class RegistryError(Exception):
    pass


class Stopped(BaseException):
    """A stop signal (systemctl stop, shutdown, timeout) arrived mid-run."""


_STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


def _on_signal(signum: int, _frame: object) -> None:
    # The run ends with the first one: a second must not interrupt putting
    # things back and writing the final status.
    for each in _STOP_SIGNALS:
        signal.signal(each, signal.SIG_IGN)
    raise Stopped(signal.Signals(signum).name)


#: Why a run ended early, as systemd reports it to ExecStopPost ($SERVICE_RESULT).
_SERVICE_RESULTS = {
    "signal": "it was killed",
    "core-dump": "it crashed",
    "timeout": "it ran out of time",
    "exit-code": "it failed",
    "oom-kill": "the server ran out of memory",
    "watchdog": "it stopped answering",
}


def stopped_message(version: str, why: str) -> str:
    what = f"The update to {version}" if version else "The update"
    return (
        f"{what} stopped before it finished because {why}; check which version of palaia runs now."
    )


# --- versions -----------------------------------------------------------------


_RUNS_RE = re.compile(r"\d+|\D+")


def _semver_key(version: str) -> tuple[Any, ...]:
    """The hub's own ordering (palaia_hub.update._parse_version): SemVer 2.0
    precedence, with an alphanumeric identifier split into its text and
    digit runs so that rc9 < rc10, as the hub offers them."""
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    if not pre:
        return (numbers, 1, ())
    identifiers = tuple(
        tuple(
            (0, int(run), "") if run.isdigit() else (1, 0, run) for run in _RUNS_RE.findall(ident)
        )
        for ident in pre.split(".")
    )
    return (numbers, 0, identifiers)


def is_newer(candidate: str, current: str) -> bool:
    """SemVer 2.0 precedence: is ``candidate`` newer than ``current``?"""
    return _semver_key(candidate) > _semver_key(current)


def valid_version(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 64 and VERSION_RE.fullmatch(value) is not None


# --- the shared directory -----------------------------------------------------


def _write_all(fd: int, data: bytes) -> None:
    """All of ``data``: a disk that fills up may take a part of it without
    an error, which only the next write then reports."""
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


class HostDir:
    """`<volume>/host/`, opened once; every access is relative to it and never
    follows a link (the hub's user owns the directory)."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)

    def exists(self, name: str) -> bool:
        try:
            os.stat(name, dir_fd=self.fd, follow_symlinks=False)
        except FileNotFoundError:
            return False
        return True

    def rename(self, src: str, dst: str) -> bool:
        try:
            os.rename(src, dst, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except FileNotFoundError:
            return False
        return True

    def read(self, name: str, limit: int = MAX_REQUEST_BYTES) -> bytes | None:
        """The file's bytes; None when it is not a plain file or too large."""
        try:
            fd = os.open(
                name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC,
                dir_fd=self.fd,
            )
        except OSError:
            return None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                return None
            chunks: list[bytes] = []
            size = 0
            while size <= limit:
                chunk = os.read(fd, limit + 1 - size)
                if not chunk:
                    break
                chunks.append(chunk)
                size += len(chunk)
            data = b"".join(chunks)
            return data if len(data) <= limit else None
        finally:
            os.close(fd)

    def remove(self, name: str) -> None:
        with contextlib.suppress(FileNotFoundError, IsADirectoryError, PermissionError):
            os.unlink(name, dir_fd=self.fd)

    def write_json(self, name: str, document: dict[str, Any]) -> None:
        """Root-owned, mode 0644, written to a new file and renamed into place."""
        data = (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")
        tmp = f".{name}.{uuid.uuid4().hex}.tmp"
        fd = os.open(
            tmp,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o600,
            dir_fd=self.fd,
        )
        try:
            try:
                _write_all(fd, data)
                os.fchmod(fd, 0o644)
                os.fsync(fd)
            finally:
                os.close(fd)
            os.rename(tmp, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
        except BaseException:
            self.remove(tmp)
            raise


# --- configuration --------------------------------------------------------------


def load_config(path: str = CONFIG) -> dict[str, Any]:
    with open(path, encoding="utf-8") as handle:
        cfg = json.load(handle)
    return check_config(cfg, path)


def check_config(cfg: object, path: str) -> dict[str, Any]:
    """``cfg`` when it is a configuration this program can act on."""
    if not isinstance(cfg, dict) or cfg.get("kind") not in ("installer", "pi"):
        raise ValueError(f"{path}: kind must be 'installer' or 'pi'")
    host_dir = cfg.get("host_dir")
    if not isinstance(host_dir, str) or not HOST_DIR_RE.fullmatch(host_dir):
        raise ValueError(f"{path}: host_dir must be an absolute path")
    container = cfg.get("container")
    if not isinstance(container, str) or not CONTAINER_RE.fullmatch(container):
        raise ValueError(f"{path}: container is not a container name")
    if cfg["kind"] == "installer":
        options = cfg.get("install_options", {})
        if not isinstance(options, dict) or not all(
            key in INSTALL_OPTIONS and isinstance(value, str) for key, value in options.items()
        ):
            raise ValueError(f"{path}: install_options holds an unknown option")
    else:
        for key in ("env_file", "health_url"):
            if not isinstance(cfg.get(key), str) or not cfg[key]:
                raise ValueError(f"{path}: {key} is missing")
        services = cfg.get("services")
        if (
            not isinstance(services, list)
            or not services
            or not all(isinstance(unit, str) and UNIT_RE.fullmatch(unit) for unit in services)
        ):
            raise ValueError(f"{path}: services must name the units to restart")
        addons = cfg.get("addons_container")
        if addons is not None and not (isinstance(addons, str) and CONTAINER_RE.fullmatch(addons)):
            raise ValueError(f"{path}: addons_container is not a container name")
        tools = cfg.get("tools_helper")
        if tools is not None and not (
            isinstance(tools, dict)
            and set(tools) == {"user", "helper_file", "unit_dir"}
            and isinstance(tools["user"], str)
            and TOOLS_USER_RE.fullmatch(tools["user"])
            and all(
                isinstance(tools[key], str) and os.path.isabs(tools[key])
                for key in ("helper_file", "unit_dir")
            )
        ):
            raise ValueError(
                f"{path}: tools_helper must name the helper's user, helper_file and unit_dir"
            )
        own = cfg.get("updater")
        if own is not None and not (
            isinstance(own, dict)
            and set(own) == {"program", "unit_dir"}
            and all(isinstance(value, str) and os.path.isabs(value) for value in own.values())
        ):
            raise ValueError(f"{path}: updater must name the program and unit_dir")
    return cfg


def _write_root_file(path: str, data: bytes, mode: int) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o755, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".palaia-updater-")
    try:
        _write_all(fd, data)
        os.fchmod(fd, mode)
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.close(fd)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


# --- registry -----------------------------------------------------------------


def _get(url: str, headers: dict[str, str], limit: int, timeout: float = 20) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed bases
            data = response.read(limit + 1)
            status = getattr(response, "status", None) or 200
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise RegistryError(str(exc)) from exc
    if len(data) > limit:
        raise RegistryError(f"answer from {url} is too large")
    return status, data


def _registry_token() -> str:
    url = f"{REGISTRY}/token?service=ghcr.io&scope=repository:{REGISTRY_REPO}:pull"
    status, data = _get(url, {}, MAX_MANIFEST_BYTES)
    if status != 200:
        raise RegistryError(f"the registry's token endpoint answered HTTP {status}")
    try:
        token = json.loads(data).get("token")
    except (ValueError, AttributeError) as exc:
        raise RegistryError("the registry's token answer was not JSON") from exc
    if not isinstance(token, str) or not token:
        raise RegistryError("the registry gave no token")
    return token


def _manifest(reference: str, token: str) -> dict[str, Any] | None:
    """The manifest (or index) of a tag or digest; None when it is not published."""
    url = f"{REGISTRY}/v2/{REGISTRY_REPO}/manifests/{reference}"
    headers = {"Authorization": f"Bearer {token}", "Accept": _MANIFEST_ACCEPT}
    status, data = _get(url, headers, MAX_MANIFEST_BYTES)
    if status == 404:
        return None
    if status != 200:
        raise RegistryError(f"the registry answered HTTP {status} for {reference}")
    try:
        document = json.loads(data)
    except ValueError as exc:
        raise RegistryError(f"the registry's answer for {reference} was not JSON") from exc
    if not isinstance(document, dict):
        raise RegistryError(f"the registry's answer for {reference} was not a manifest")
    return document


def _annotation(document: object) -> str | None:
    if not isinstance(document, dict):
        return None
    annotations = document.get("annotations")
    if not isinstance(annotations, dict):
        return None
    version = annotations.get(VERSION_ANNOTATION)
    return version if valid_version(version) else None


def published(version: str) -> bool:
    return _manifest(version, _registry_token()) is not None


def version_of_digest(digest: str) -> str | None:
    """The release version an image digest (index or manifest) carries."""
    token = _registry_token()
    document = _manifest(digest, token)
    if document is None:
        return None
    version = _annotation(document)
    children = document.get("manifests")
    if version is None and isinstance(children, list):
        for child in children:
            platform = child.get("platform") if isinstance(child, dict) else None
            if not isinstance(platform, dict) or platform.get("os") != "linux":
                continue
            if platform.get("architecture") not in ("amd64", "arm64"):
                continue
            version = _annotation(child)
            digest_value = child.get("digest")
            if version is None and isinstance(digest_value, str):
                version = _annotation(_manifest(digest_value, token))
            break
    return version


# --- docker -------------------------------------------------------------------


def _docker(*args: str, timeout: float = 60) -> str | None:
    try:
        result = subprocess.run(
            ["docker", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def container_image(name: str) -> str | None:
    """The image id the container runs; None when there is no such container."""
    return _docker("inspect", "--format", "{{.Image}}", name) or None


def container_running(name: str) -> bool:
    return _docker("inspect", "--format", "{{.State.Running}}", name) == "true"


def container_healthy(name: str) -> bool:
    """Docker's own health check of the container says healthy (a container
    without one never counts)."""
    status = _docker(
        "inspect", "--format", "{{if .State.Health}}{{.State.Health.Status}}{{end}}", name
    )
    return status == "healthy"


def supervisor_on(name: str, image_id: str | None) -> bool:
    """The add-on supervisor ``name`` runs ``image_id`` and is healthy."""
    return (
        image_id is not None
        and container_running(name)
        and container_image(name) == image_id
        and container_healthy(name)
    )


def image_info(reference: str) -> dict[str, Any] | None:
    out = _docker("image", "inspect", reference)
    if not out:
        return None
    try:
        info = json.loads(out)
    except ValueError:
        return None
    if isinstance(info, list) and info and isinstance(info[0], dict):
        return info[0]
    return None


def running_version(name: str) -> str | None:
    """`org.opencontainers.image.version` of the running image: its label, or
    the release annotation of the digest it was pulled by."""
    image = container_image(name)
    info = image_info(image) if image else None
    if info is None:
        return None
    labels = (info.get("Config") or {}).get("Labels") or {}
    label = labels.get(VERSION_ANNOTATION) if isinstance(labels, dict) else None
    if valid_version(label):
        return str(label)
    for digest in info.get("RepoDigests") or []:
        if isinstance(digest, str) and digest.startswith(IMAGE_REPO + "@sha256:"):
            try:
                version = version_of_digest(digest.split("@", 1)[1])
            except RegistryError:
                continue
            if version:
                return version
    return None


def image_reference(info: dict[str, Any]) -> str | None:
    """A reference that pulls exactly this image again: its digest, else a tag."""
    for digest in info.get("RepoDigests") or []:
        if isinstance(digest, str) and digest.startswith(IMAGE_REPO + "@sha256:"):
            return digest
    for tag in info.get("RepoTags") or []:
        if isinstance(tag, str) and tag.startswith(IMAGE_REPO + ":"):
            return tag
    return None


def _repository(reference: str) -> str:
    """The repository of an image's tag or digest reference."""
    name = reference.split("@", 1)[0]
    head, _, last = name.rpartition("/")
    last = last.split(":", 1)[0]
    return f"{head}/{last}" if head else last


def _docker_all(command: list[str], ids: list[str]) -> list[Any] | None:
    """The `inspect` output of every one of ``ids``; None when one is missing."""
    out = _docker(*command, *ids)
    try:
        found = json.loads(out or "")
    except ValueError:
        return None
    if not isinstance(found, list) or not all(isinstance(item, dict) for item in found):
        return None
    return found


def remove_old_images(container: str, previous: str | None) -> list[str]:
    """Delete the images palaia's earlier updates left (issue #1397), once
    ``container`` runs the new one; the ids that are gone.

    Every update pulls a whole image. ``previous``, the id of the one that ran
    before this update, stays for going back. An image goes only when all of
    this holds: every name it has is one of palaia's own repository, no
    container on this server uses it, running or not, and it was built before
    the one that runs now. Never forced, so Docker refuses one in use as well.
    When anything cannot be read, or nothing was updated, all of them stay.
    """
    current = container_image(container)
    if not current or not previous or current == previous:
        return []
    containers = _docker("ps", "--all", "--quiet", "--no-trunc")
    images = _docker("image", "ls", "--quiet", "--no-trunc", IMAGE_REPO)
    if not containers or not images:
        return []
    running = _docker_all(["inspect"], containers.split())
    found = _docker_all(["image", "inspect"], sorted({*images.split(), current, previous}))
    if running is None or found is None:
        return []
    keep = {current, previous, *(str(item.get("Image")) for item in running)}
    # "2026-12-30T01:22:22.4…Z", always UTC: to the second it compares as text.
    built = {str(info.get("Id")): str(info.get("Created") or "")[:19] for info in found}
    gone = []
    for info in found:
        image_id = str(info.get("Id"))
        tags = [str(ref) for ref in info.get("RepoTags") or []]
        names = tags + [str(ref) for ref in info.get("RepoDigests") or []]
        if (
            image_id in keep
            or not names
            or any(_repository(name) != IMAGE_REPO for name in names)
            or not built[image_id]
            or built[image_id] >= built.get(current, "")
        ):
            continue
        # By its tags first: Docker deletes an image with several only so.
        for tag in tags:
            _docker("image", "rm", tag, timeout=300)
        if image_info(image_id) is not None:
            _docker("image", "rm", image_id, timeout=300)
        if image_info(image_id) is None:
            gone.append(image_id)
    if gone:
        say(f"deleted {len(gone)} old palaia image(s); the one before this update stays")
    return gone


# --- one update ---------------------------------------------------------------


def parse_request(raw: bytes | None) -> tuple[dict[str, str] | None, str | None, str]:
    """(request, request_id, reason): the request when it is valid; otherwise
    the reason it is rejected and its request_id when that much is valid."""
    if raw is None:
        return None, None, "The update request is not a plain file of at most 4 KB."

    def no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        keys = [key for key, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate field")
        return dict(pairs)

    try:
        document = json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return None, None, "The update request is not valid JSON."
    if not isinstance(document, dict):
        return None, None, "The update request is not a JSON object."
    request_id = document.get("request_id")
    rid = (
        request_id
        if isinstance(request_id, str) and UUID4_RE.fullmatch(request_id.lower())
        else None
    )
    if set(document) != REQUEST_FIELDS:
        return (
            None,
            rid,
            "The update request must have exactly the fields action, version, "
            "request_id and requested_at.",
        )
    if not all(isinstance(value, str) for value in document.values()):
        return None, rid, "Every field of the update request must be a text value."
    if document["action"] != "update":
        return None, rid, "The update request's action must be 'update'."
    if rid is None:
        return None, None, "The update request's request_id is not a UUID."
    if not valid_version(document["version"]):
        return None, rid, "The update request's version is not a version number like 3.1.0."
    requested_at = document["requested_at"]
    try:
        valid_time = REQUESTED_AT_RE.fullmatch(requested_at) is not None and bool(
            dt.datetime.fromisoformat(requested_at.replace("Z", "+00:00"))
        )
    except ValueError:
        valid_time = False
    if not valid_time:
        return None, rid, "The update request's requested_at is not an ISO-8601 time in UTC."
    return {key: str(value) for key, value in document.items()}, rid, ""


def _clean(line: str) -> str:
    line = re.sub(r"tskey-[A-Za-z0-9_-]*", "tskey-…", line)
    line = "".join(ch if ch.isprintable() else " " for ch in line)
    return line.strip()[:300]


def log_tail(path: str | None) -> list[str]:
    if not path:
        return []
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 65536))
            text = handle.read(65536).decode("utf-8", "replace")
    except OSError:
        return []
    lines = [_clean(line) for line in text.splitlines()]
    return [line for line in lines if line][-LOG_TAIL_LINES:]


class Run:
    """One request, from the moment it is taken to its final status."""

    def __init__(self, host: HostDir, cfg: dict[str, Any]) -> None:
        self.host = host
        self.cfg = cfg
        self.container: str = cfg["container"]
        #: The add-on supervisor next to the hub (ADR-008): the installer
        #: names it after the hub, the Pi's configuration names it.
        self.addons: str | None = cfg.get("addons_container")
        if cfg["kind"] == "installer":
            self.addons = f"{self.container}-addons"
        self.status: dict[str, Any] = {
            "request_id": None,
            "state": "running",
            "version": "",
            "from_version": "",
            "message": "",
            "log_tail": [],
            "started_at": now(),
            "finished_at": None,
        }
        self.log_path: str | None = None
        #: A final state (done, failed, rejected) has been reached.
        self.final = False
        #: It could not be written yet (a full disk): :meth:`settle` tries again.
        self.unwritten = False

    def write(self, state: str, message: str) -> None:
        self.status["state"] = state
        self.status["message"] = message
        self.status["log_tail"] = log_tail(self.log_path)
        self.status["finished_at"] = None if state == "running" else now()
        say(f"{state}: {message}")
        if state == "running":
            self.host.write_json(STATUS, self.status)
            return
        self.final = True
        self.unwritten = True
        self.settle()

    def settle(self) -> None:
        """Writes the final status, if that did not work yet."""
        if not self.unwritten:
            return
        try:
            self.host.write_json(STATUS, self.status)
        except OSError as exc:
            say(f"could not write the status: {exc}")
        else:
            self.unwritten = False

    def note(self, line: str) -> None:
        """One line in the log. Never fails: nothing an update does, least of
        all undoing it, depends on the log."""
        self._log(f"palaia-updater: {line}\n".encode("utf-8", "replace"))

    def _log(self, data: bytes) -> None:
        if self.log_path:
            with contextlib.suppress(Exception), open(self.log_path, "ab") as handle:
                handle.write(data)

    # Requests that arrive while this one runs are rejected right away.
    def reject_newcomer(self) -> None:
        if not self.host.exists(REQUEST):
            return
        raw = self.host.read(REQUEST)
        self.host.remove(REQUEST)
        _, rid, _ = parse_request(raw)
        rejected = {
            "request_id": rid,
            "state": "rejected",
            "version": self.status["version"],
            "from_version": self.status["from_version"],
            "message": (
                f"Another update (to {self.status['version']}) is running, "
                "so this request was not carried out."
            ),
            "log_tail": [],
            "started_at": now(),
            "finished_at": now(),
        }
        try:
            self.host.write_json(STATUS, rejected)
        except OSError as exc:
            # A full disk: no reason to break off the update that runs.
            say(f"could not write the status of a request that was not carried out: {exc}")
            return
        say("rejected a request that arrived while an update was running")

    def step(self, argv: list[str], env: dict[str, str] | None = None) -> int:
        """Runs one command with its output in the log; watches for new
        requests while it runs."""
        assert self.log_path
        try:
            log = open(self.log_path, "ab", buffering=0)  # noqa: SIM115 - closed below
        except OSError:
            # It runs without a log rather than not at all.
            log = open(os.devnull, "ab", buffering=0)  # noqa: SIM115 - closed below
        with log:
            try:
                proc = subprocess.Popen(
                    argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env
                )
            except OSError as exc:
                self.note(f"could not start {argv[0]}: {exc}")
                return 127
            deadline = time.monotonic() + STEP_TIMEOUT
            try:
                while True:
                    try:
                        return proc.wait(timeout=POLL_SECONDS)
                    except subprocess.TimeoutExpired:
                        pass
                    self.reject_newcomer()
                    if time.monotonic() > deadline:
                        proc.kill()
                        proc.wait()
                        self.note("stopped after the time limit")
                        return 124
            except BaseException:
                # Stopped (or crashed) while it ran: never leave it behind.
                proc.kill()
                proc.wait()
                raise

    def on(self, image_id: str | None) -> bool:
        return (
            image_id is not None
            and container_running(self.container)
            and container_image(self.container) == image_id
        )

    def all_on(self, image_id: str | None, *, supervisor: bool = True) -> bool:
        """The hub runs ``image_id``, and so does its add-on supervisor
        (the same image), healthy; ``supervisor=False`` when there was none
        before the update to go back to."""
        return self.on(image_id) and (
            not supervisor or self.addons is None or supervisor_on(self.addons, image_id)
        )


def _check(run: Run, request: dict[str, str]) -> None:
    version = request["version"]
    current = run.status["from_version"]
    if not current:
        raise Rejected("Could not tell which version of palaia runs now, so nothing was changed.")
    if not is_newer(version, current):
        raise Rejected(
            f"Version {version} is not newer than the running {current}; "
            "this only updates, it never goes back."
        )
    try:
        is_published = published(version)
    except RegistryError as exc:
        raise Rejected(
            f"Could not ask the image registry whether {version} exists ({exc}); "
            "nothing was changed, try again later."
        ) from exc
    if not is_published:
        raise Rejected(f"Version {version} is not published, so nothing was changed.")


def _installer_env(cfg: dict[str, Any], image: str) -> dict[str, str]:
    env = {"PATH": _PATH, "HOME": "/root", "LANG": "C.UTF-8"}
    env.update(cfg.get("install_options", {}))
    env["PALAIA_CONTAINER_NAME"] = cfg["container"]
    env["PALAIA_IMAGE"] = image
    return env


def _download(url: str, path: str) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "palaia-updater"})
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310 - fixed base
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("the download is larger than an installer can be")
    lines = data.decode("utf-8", "replace").rstrip("\n").splitlines()
    if not lines or lines[0] != "#!/bin/sh" or lines[-1] != "PALAIA_INSTALLER":
        raise ValueError("the download is not a complete palaia installer")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        _write_all(fd, data)
    finally:
        os.close(fd)


def update_installer(run: Run, version: str, work: str) -> None:
    current = run.status["from_version"]
    target = f"{IMAGE_REPO}:{version}"
    old_id = container_image(run.container)
    old_info = image_info(old_id) if old_id else None
    old_ref = image_reference(old_info) if old_info else None
    # Going back brings the supervisor back only where one ran before.
    had_supervisor = run.addons is not None and container_image(run.addons) is not None
    script = os.path.join(work, "install")
    url = f"{INSTALLER_BASE.rstrip('/')}/v3.{version}/install"
    run.note(f"downloading {url}")
    try:
        _download(url, script)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        run.note(f"the download failed: {exc}")
        run.write(
            "failed",
            f"Could not download the installer of {version}; nothing was changed, "
            f"palaia still runs {current}.",
        )
        return
    run.note(f"running the installer of {version} with {target}")
    status = run.step(["sh", script], _installer_env(run.cfg, target))
    new_info = image_info(target)
    if status == 0 and new_info is not None and run.all_on(new_info.get("Id")):
        run.write("done", f"palaia was updated from {current} to {version}.")
        return
    run.note(f"the installer ended with status {status}")
    if status == 0 and new_info is not None and run.on(new_info.get("Id")):
        run.note(f"{run.addons}, which runs palaia's add-ons, is not running {version} healthy")
    # The installer replaces the hub before the supervisor: a hub still on
    # the old version means it changed nothing.
    if run.on(old_id):
        run.write("failed", f"The update to {version} did not work; palaia still runs {current}.")
        return
    if old_ref is None:
        run.write(
            "failed",
            f"The update to {version} did not work and palaia could not go back to "
            f"{current}; run the installer again.",
        )
        return
    run.note(f"going back to {current} ({old_ref})")
    run.step(["sh", script], _installer_env(run.cfg, old_ref))
    if run.all_on(old_id, supervisor=had_supervisor):
        run.write("failed", f"The update to {version} did not work; palaia went back to {current}.")
    else:
        run.write(
            "failed",
            f"The update to {version} did not work and going back to {current} did not "
            "work either; run the installer again.",
        )


def _healthy(url: str) -> bool:
    try:
        status, data = _get(url, {}, 65536, timeout=5)
    except RegistryError:
        return False
    return status == 200 and b'"status":"ok"' in data.replace(b" ", b"")


def _wait_until_on(run: Run, image_id: str | None) -> bool:
    deadline = time.monotonic() + HEALTH_TIMEOUT
    while time.monotonic() < deadline:
        if run.all_on(image_id) and _healthy(run.cfg["health_url"]):
            return True
        run.reject_newcomer()
        time.sleep(POLL_SECONDS)
    return False


def _read_plain_file(path: str, limit: int) -> tuple[bytes, int] | None:
    """The bytes and mode of the plain file at ``path``, never following a
    link; None when there is nothing there. Raises OSError for a link,
    anything but a plain file, or a file larger than ``limit``."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise OSError(f"{path} is not a plain file")
        if info.st_size > limit:
            raise OSError(f"{path} is larger than it can be")
        chunks: list[bytes] = []
        size = 0
        while size <= limit:
            chunk = os.read(fd, limit + 1 - size)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            raise OSError(f"{path} is larger than it can be")
        return data, stat.S_IMODE(info.st_mode)
    finally:
        os.close(fd)


def _backup_path(path: str) -> str:
    directory, name = os.path.split(path)
    return os.path.join(directory, f".palaia-updater-old-{name}")


class HostFiles:
    """Files on the host that an update replaces and a roll-back puts back:
    ``targets`` maps each file's name (in ``image_dir``, where the new
    image's come from) to where it goes and its mode. Each is written to a
    new file next to its place and renamed over it; the old one stays under
    another name until the update is through, so putting it back is a rename,
    which needs no free space. None is read or written through a link."""

    def __init__(
        self, run: Run, what: str, image_dir: str, targets: dict[str, tuple[str, int]]
    ) -> None:
        self.run = run
        self.what = what
        self.image_dir = image_dir
        self.targets = targets
        self.saved: dict[str, tuple[bytes, int] | None] = {}
        #: The files written so far, which a roll-back puts back.
        self.written: list[str] = []
        #: The names whose content the update changed.
        self.changed: set[str] = set()

    def read(self, folder: str) -> dict[str, bytes] | None:
        """The files as ``docker cp`` put them into ``folder``; None (with
        a note) when one is missing or empty."""
        files: dict[str, bytes] = {}
        for name in self.targets:
            try:
                found = _read_plain_file(os.path.join(folder, name), MAX_TOOLS_FILE_BYTES)
            except OSError:
                found = None
            if found is None or not found[0]:
                self.run.note(f"the new image carries no {self.what}; the one here stays")
                return None
            files[name] = found[0]
        return files

    def install(self, files: dict[str, bytes]) -> bool:
        """Saves the files there are now and writes ``files`` in their place.
        False when one cannot be read (nothing was written) or written
        (:meth:`restore` puts back those that were)."""
        try:
            for name, (path, _mode) in self.targets.items():
                self.saved[name] = _read_plain_file(path, MAX_TOOLS_FILE_BYTES)
        except OSError as exc:
            self.run.note(f"left the {self.what} as it is: {exc}")
            self.saved = {}
            return False
        try:
            for name, (path, mode) in self.targets.items():
                saved = self.saved[name]
                if saved is not None:
                    self._keep(path, saved)
                # Noted first: a stop right after the file was replaced
                # must put it back too.
                self.written.append(name)
                if saved is None or saved[0] != files[name]:
                    self.changed.add(name)
                _write_root_file(path, files[name], mode)
        except OSError as exc:
            self.run.note(f"could not write the {self.what}: {exc}")
            return False
        return True

    @staticmethod
    def _keep(path: str, saved: tuple[bytes, int]) -> None:
        """The file at ``path`` also under its backup name: a second name for
        it, or a copy where that is not possible (no hard links). Raises
        OSError when neither works; the file must not be replaced then."""
        backup = _backup_path(path)
        with contextlib.suppress(FileNotFoundError):
            os.unlink(backup)
        try:
            os.link(path, backup, follow_symlinks=False)
        except OSError:
            _write_root_file(backup, saved[0], saved[1])

    def restore(self) -> bool:
        """Puts back the files :meth:`install` replaced, each one whatever
        happens to the others; False when one could not be put back (its old
        file then stays under its backup name)."""
        left: list[str] = []
        for name in self.written:
            path = self.targets[name][0]
            try:
                if self.saved[name] is not None:
                    os.replace(_backup_path(path), path)
                else:
                    with contextlib.suppress(FileNotFoundError, NotADirectoryError):
                        os.unlink(path)
            except OSError as exc:
                self.run.note(f"could not put back {path}: {exc}")
                left.append(name)
        self.written = left
        self.forget()
        return not left

    def forget(self) -> None:
        """Removes the old files kept for a roll-back, but none that a
        roll-back could not put back."""
        for name, (path, _mode) in self.targets.items():
            if name in self.written:
                continue
            with contextlib.suppress(OSError):
                os.unlink(_backup_path(path))


def _tools_helper_files(run: Run, cfg: dict[str, Any]) -> HostFiles:
    """The helper for the AI tools on a Pi (issue #1237): the image it was
    flashed with wrote it once, so an update brings it, as the installer
    does, to the version of the new image. ``tools_helper`` in the
    configuration says where it lives and as whom it runs."""
    unit_dir: str = cfg["unit_dir"]
    return HostFiles(
        run,
        "AI tools helper",
        TOOLS_IMAGE_DIR,
        {
            TOOLS_HELPER_NAME: (cfg["helper_file"], 0o644),
            TOOLS_SOCKET: (os.path.join(unit_dir, TOOLS_SOCKET), 0o644),
            TOOLS_SERVICE: (os.path.join(unit_dir, TOOLS_SERVICE), 0o644),
        },
    )


def _updater_files(run: Run, cfg: dict[str, Any]) -> HostFiles:
    """This program, its configuration and its units on a Pi (issue #1237):
    replaced with the new image's, they take effect with the next run. The
    run under way keeps the program it started with (Python has read it
    whole), so nothing is swapped under it."""
    unit_dir: str = cfg["unit_dir"]
    return HostFiles(
        run,
        "updater",
        UPDATER_IMAGE_DIR,
        {
            UPDATER_PROGRAM: (cfg["program"], 0o755),
            UPDATER_CONF: (CONFIG, 0o644),
            UPDATER_PATH_UNIT: (os.path.join(unit_dir, UPDATER_PATH_UNIT), 0o644),
            UPDATER_SERVICE: (os.path.join(unit_dir, UPDATER_SERVICE), 0o644),
            UPDATER_SETUP_SERVICE: (os.path.join(unit_dir, UPDATER_SETUP_SERVICE), 0o644),
        },
    )


def _ready_tools_helper(cfg: dict[str, Any], files: dict[str, bytes]) -> dict[str, bytes]:
    """The helper's units rendered for the user it runs as, as get-palaia.sh's
    tools_helper_render does."""
    ready = dict(files)
    for unit in (TOOLS_SOCKET, TOOLS_SERVICE):
        ready[unit] = files[unit].replace(b"@HELPER_USER@", cfg["user"].encode())
    return ready


def _ready_updater(run: Run, files: dict[str, bytes]) -> dict[str, bytes] | None:
    """The new updater's files as they are installed: the program only when
    it is a complete Python program, the configuration only when this kind
    of configuration, and the path unit with the configuration's host_dir
    (as build.sh renders it). None (with a note) otherwise."""
    program = files[UPDATER_PROGRAM]
    try:
        if not program.startswith(b"#!/usr/bin/env python3\n"):
            raise ValueError("it does not start as a Python program")
        compile(program, UPDATER_PROGRAM, "exec")
        cfg = check_config(json.loads(files[UPDATER_CONF].decode("utf-8")), UPDATER_CONF)
        if cfg["kind"] != "pi":
            raise ValueError("its configuration is not a Pi's")
    except (ValueError, SyntaxError, UnicodeDecodeError, RecursionError) as exc:
        run.note(f"the new image's updater cannot be used ({exc}); the one here stays")
        return None
    ready = dict(files)
    ready[UPDATER_PATH_UNIT] = files[UPDATER_PATH_UNIT].replace(
        b"@HOST_DIR@", cfg["host_dir"].encode()
    )
    return ready


def _from_image(
    run: Run, image: str, work: str, sets: list[HostFiles]
) -> list[dict[str, bytes] | None]:
    """Each set's files out of ``image``: one container is created (never
    started), each set's folder copied out of it, and the container removed
    with its anonymous volume, as get-palaia.sh's tools_helper_extract does."""
    found: list[dict[str, bytes] | None] = [None] * len(sets)
    cid = _docker("create", image)
    if not cid or not CONTAINER_RE.fullmatch(cid):
        run.note(f"could not create a container of {image} to copy files out of")
        return found
    try:
        for index, files in enumerate(sets):
            folder = os.path.join(work, f"image-{index}")
            os.mkdir(folder, 0o700)
            if _docker("cp", f"{cid}:{files.image_dir}/.", folder) is None:
                run.note(f"the new image carries no {files.what}; the one here stays")
                continue
            found[index] = files.read(folder)
    finally:
        # -v: the image declares a volume, and `create` made an empty one.
        _docker("rm", "-v", cid)
    return found


def _unit_active(unit: str) -> bool | None:
    """Whether systemd says ``unit`` is active; None when it does not say."""
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", unit],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode == 0:
        return True
    # 3: not active; 4: no such unit. Anything else: systemd did not answer.
    return False if result.returncode in (3, 4) else None


def _still_active(run: Run, units: list[str]) -> bool:
    """Whether each of ``units``, which ran before the update, runs."""
    down = [unit for unit in units if not _unit_active(unit)]
    for unit in down:
        run.note(f"{unit} ran before the update and does not run now")
    return not down


def _reload(run: Run, sets: list[HostFiles], active: list[str]) -> bool:
    """systemd reads the units again, and those whose files changed run with
    them: a helper that runs stops, and its socket starts the one now in
    place on the hub's next request; a changed path unit watches again.

    Each of ``active`` (the units that ran before the update) is started
    whatever state it is in now: a unit that failed is not running, and
    ``try-restart`` would leave it off. A unit that was off stays off. False
    when systemd refused a step, or one of ``active`` does not run
    afterwards."""

    def ask(*argv: str) -> bool:
        status = run.step(["systemctl", *argv])
        # 5: the unit is not known (any more), so it does not run either.
        if status == 0 or (argv[0] == "stop" and status == 5):
            return True
        run.note(f"'systemctl {' '.join(argv)}' ended with status {status}")
        return False

    names = {name for files in sets for name in files.changed}
    worked = ask("daemon-reload")
    again: list[str] = []
    if names & {TOOLS_HELPER_NAME, TOOLS_SOCKET, TOOLS_SERVICE}:
        # Both in one step: a request in between cannot start the helper
        # again, which would keep its socket from starting.
        worked = ask("stop", TOOLS_SOCKET, TOOLS_SERVICE) and worked
        again.append(TOOLS_SOCKET)
    if UPDATER_PATH_UNIT in names:
        again.append(UPDATER_PATH_UNIT)
    for unit in again:
        if unit in active:
            _reset_failed(run, [unit])
            worked = ask("restart", unit) and worked
    return _still_active(run, active) and worked


def _reset_failed(run: Run, units: list[str]) -> None:
    """systemd starts no unit that failed too often in a short time; this
    clears its count. It refuses for a unit without one, which is fine."""
    run.step(["systemctl", "reset-failed", *units])


@contextlib.contextmanager
def _no_stop() -> Iterator[None]:
    """Holds back a stop signal until the block is through; it is delivered
    then."""
    before = signal.pthread_sigmask(signal.SIG_BLOCK, _STOP_SIGNALS)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


class PiChange:
    """What an update has changed on a Pi so far, and the one way back from
    every failure after its first replaced file."""

    def __init__(self, run: Run, services: list[str], old_id: str | None) -> None:
        self.run = run
        self.services = services
        self.old_id = old_id
        #: The file sets whose files were (or were being) replaced.
        self.sets: list[HostFiles] = []
        #: Of the units the new files belong to, those that ran before.
        self.active: list[str] = []
        self.reloaded = False
        self.restarted = False

    def install(self, files: HostFiles, found: dict[str, bytes]) -> bool:
        self.sets.append(files)
        return files.install(found)

    def reload(self) -> bool:
        self.reloaded = True
        return _reload(self.run, self.sets, self.active)

    def restart(self) -> None:
        self.restarted = True
        self.run.step(["systemctl", "restart", *self.services])

    def undo(self) -> bool:
        """Files, units and services as they were before. True when the
        files are back and so are the units that ran; whether palaia itself
        runs again is for the caller to wait for.

        Every part is tried whatever happens to the others, and a stop
        signal waits until all are through."""
        with _no_stop():
            back = [self._try(files.restore) for files in self.sets]
            # Also when systemd was not asked to read the new files yet: a
            # request may have started the new helper in between.
            if self.reloaded or any(files.changed - {ENV_NAME} for files in self.sets):
                back.append(self._try(lambda: _reload(self.run, self.sets, self.active)))
            if self.restarted:
                back.append(self._try(self._restart_again))
        return all(back)

    def _restart_again(self) -> bool:
        _reset_failed(self.run, self.services)
        self.run.step(["systemctl", "restart", *self.services])
        return True

    def _try(self, part: Callable[[], bool]) -> bool:
        try:
            return part()
        except Exception as exc:  # the other parts still have to be undone
            self.run.note(f"undoing the update hit an unexpected error: {exc!r}")
            return False

    def finish(self) -> None:
        """The update is through: the old files are not needed any more."""
        for files in self.sets:
            files.written = []
            files.forget()


def _go_back(run: Run, change: PiChange, problem: str) -> None:
    """Undoes ``change`` and writes the final status: ``problem``, and what
    palaia runs now."""
    current = run.status["from_version"]
    run.note(f"going back to {current}")
    restarted = change.restarted
    undone = change.undo()
    if restarted and not _wait_until_on(run, change.old_id):
        run.write(
            "failed",
            f"{problem} and going back to {current} did not work either; restart the device.",
        )
    elif not undone:
        run.write(
            "failed",
            f"{problem}; palaia runs {current}, but not everything around it could be put "
            "back. Restart the device.",
        )
    elif restarted:
        run.write("failed", f"{problem}; palaia went back to {current}.")
    else:
        run.write("failed", f"{problem}; nothing was changed, palaia still runs {current}.")


def update_pi(run: Run, version: str, work: str) -> None:
    current = run.status["from_version"]
    target = f"{IMAGE_REPO}:{version}"
    services: list[str] = run.cfg["services"]
    old_id = container_image(run.container)
    run.note(f"pulling {target}")
    new_info = image_info(target) if run.step(["docker", "pull", target]) == 0 else None
    if new_info is None:
        run.write(
            "failed",
            f"Could not download version {version}; nothing was changed, "
            f"palaia still runs {current}.",
        )
        return
    change = PiChange(run, services, old_id)
    try:
        problem = _change_pi(run, change, version, target, work, new_info.get("Id"))
    except BaseException as exc:
        # A stop signal or an unexpected error: act() writes the status.
        run.note(f"undoing what was changed so far: {exc!r}")
        change.undo()
        raise
    if problem is not None:
        _go_back(run, change, problem)
        return
    change.finish()
    run.write("done", f"palaia was updated from {current} to {version}.")


def _change_pi(
    run: Run, change: PiChange, version: str, target: str, work: str, new_id: str | None
) -> str | None:
    """Brings the Pi to ``version``; None when all of it runs, else what
    went wrong (the caller then undoes ``change``)."""
    # The AI tools helper and this updater come out of the new image with it.
    sets: list[HostFiles] = []
    if run.cfg.get("tools_helper"):
        sets.append(_tools_helper_files(run, run.cfg["tools_helper"]))
    if run.cfg.get("updater"):
        sets.append(_updater_files(run, run.cfg["updater"]))
    if sets:
        for files, found in zip(sets, _from_image(run, target, work, sets), strict=True):
            unit = UPDATER_PATH_UNIT
            if found is not None and files.image_dir == TOOLS_IMAGE_DIR:
                found = _ready_tools_helper(run.cfg["tools_helper"], found)
                unit = TOOLS_SOCKET
            elif found is not None and files.image_dir == UPDATER_IMAGE_DIR:
                found = _ready_updater(run, found)
            if found is None:
                continue
            run.note(f"bringing the {files.what} to the version of {version}")
            ran = _unit_active(unit)
            if ran is None:
                # Without knowing that, it could not be brought back.
                run.note(f"systemd does not say whether {unit} runs")
                return f"Could not bring the {files.what} to version {version}"
            if ran:
                change.active.append(unit)
            if not change.install(files, found):
                return f"Could not bring the {files.what} to version {version}"
        if change.sets and not change.reload():
            return f"palaia's helper services did not start with version {version}"
    env = HostFiles(run, "version setting", "", {ENV_NAME: (run.cfg["env_file"], 0o644)})
    if not change.install(env, {ENV_NAME: f"PALAIA_IMAGE={target}\n".encode()}):
        return f"Could not store version {version} as the one to run"
    run.note(f"restarting {' and '.join(change.services)} with {target}")
    change.restart()
    if not _wait_until_on(run, new_id):
        return f"Version {version} did not start"
    if not _still_active(run, change.active):
        return f"palaia's helper services did not stay up with version {version}"
    return None


def act(run: Run, raw: bytes | None) -> None:
    request, rid, reason = parse_request(raw)
    run.status["request_id"] = rid
    if raw is not None and request is None:
        with contextlib.suppress(ValueError, UnicodeDecodeError, RecursionError):
            claimed = json.loads(raw.decode("utf-8"))
            if isinstance(claimed, dict) and valid_version(claimed.get("version")):
                run.status["version"] = claimed["version"]
    run.status["from_version"] = running_version(run.container) or ""
    if request is None:
        run.write("rejected", reason)
        return
    version = request["version"]
    run.status["version"] = version
    try:
        _check(run, request)
    except Rejected as exc:
        run.write("rejected", str(exc))
        return
    work = tempfile.mkdtemp(prefix="palaia-updater-", dir=WORK)
    try:
        run.log_path = os.path.join(work, "update.log")
        run.write("running", f"Updating palaia from {run.status['from_version']} to {version}.")
        if run.cfg["kind"] == "installer":
            update_installer(run, version, work)
        else:
            update_pi(run, version, work)
    except BaseException as exc:  # every way out of a run ends in a final status
        if isinstance(exc, Stopped):
            why = f"the update helper was stopped ({exc})"
        else:
            why = "the update helper hit an unexpected error"
        run.note(f"{why}: {exc!r}")
        run.write("failed", stopped_message(version, why))
        if not isinstance(exc, Exception):
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
        # The log is gone now, which may be the space the status needs.
        run.settle()


def cmd_run() -> int:
    try:
        cfg = load_config()
        host = HostDir(cfg["host_dir"])
    except (OSError, ValueError) as exc:
        say(f"cannot start: {exc}")
        return 1
    for signum in _STOP_SIGNALS:
        signal.signal(signum, _on_signal)
    lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    run = Run(host, cfg)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        # Another run holds the lock: this request waits for nobody.
        status = host.read(STATUS, MAX_MANIFEST_BYTES)
        with contextlib.suppress(ValueError, UnicodeDecodeError, TypeError):
            previous = json.loads(status or b"")
            if isinstance(previous, dict):
                run.status["version"] = str(previous.get("version") or "")
                run.status["from_version"] = str(previous.get("from_version") or "")
        run.reject_newcomer()
        return 0
    if not host.rename(REQUEST, TAKEN):
        # Nothing to do; a request an interrupted run took is cleared, and
        # it gets a status that says it stopped.
        _close_interrupted(host, "the server restarted or the update helper was stopped")
        return 0
    try:
        previous = container_image(run.container)
        act(run, host.read(TAKEN))
        # Its result is written: nothing below can change it. The installer
        # does this itself at its end.
        if run.status["state"] == "done" and cfg["kind"] == "pi":
            with contextlib.suppress(Exception):
                remove_old_images(run.container, previous)
    except BaseException as exc:
        # Ended before act() wrote a final state (a stop signal while it
        # checked the request, say): the consumed request still gets one.
        if not run.final:
            why = (
                f"the update helper was stopped ({exc})"
                if isinstance(exc, Stopped)
                else "the update helper hit an unexpected error"
            )
            with contextlib.suppress(Exception):
                run.write("failed", stopped_message(run.status["version"], why))
        if isinstance(exc, Stopped):
            return 1
        raise
    finally:
        # Kept while its result is not written: `finish` or the next run closes it.
        if not run.unwritten:
            host.remove(TAKEN)
    return 0


def _close_interrupted(host: HostDir, why: str) -> None:
    """Clears the request a run that is gone took, and gives it a final
    status, so the hub never waits for it and never shows an older result
    in its place: a status left `running` becomes `failed`, and a run
    stopped before its first status write (while it checked the request)
    gets a `failed` one rebuilt from the request it took."""
    taken = host.read(TAKEN) if host.exists(TAKEN) else None
    host.remove(TAKEN)
    raw = host.read(STATUS, MAX_MANIFEST_BYTES)
    try:
        status = json.loads(raw or b"")
    except (ValueError, UnicodeDecodeError):
        status = None
    if isinstance(status, dict) and status.get("state") == "running":
        version = status.get("version")
        status["state"] = "failed"
        status["message"] = stopped_message(version if valid_version(version) else "", why)
        status["finished_at"] = now()
        host.write_json(STATUS, status)
        say(f"failed: {status['message']}")
        return
    if taken is None:
        return
    _, rid, _ = parse_request(taken)
    if rid is not None and isinstance(status, dict) and status.get("request_id") == rid:
        return  # that request has its final status already
    version = ""
    with contextlib.suppress(ValueError, UnicodeDecodeError, RecursionError):
        claimed = json.loads(taken.decode("utf-8"))
        if isinstance(claimed, dict) and valid_version(claimed.get("version")):
            version = claimed["version"]
    message = stopped_message(version, why)
    host.write_json(
        STATUS,
        {
            "request_id": rid,
            "state": "failed",
            "version": version,
            "from_version": "",
            "message": message,
            "log_tail": [],
            "started_at": now(),
            "finished_at": now(),
        },
    )
    say(f"failed: {message}")


def cmd_finish() -> int:
    """ExecStopPost: runs after every end of palaia-updater.service, also
    when the run was killed or crashed and could not write its own status."""
    try:
        cfg = load_config()
        host = HostDir(cfg["host_dir"])
        lock = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    except (OSError, ValueError) as exc:
        say(f"cannot check the last run: {exc}")
        return 0
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return 0  # a run is still going; it writes its own status
    result = os.environ.get("SERVICE_RESULT", "")
    if result == "success" and not host.exists(TAKEN):
        why = "the update helper ended without a final word"
    else:
        why = f"the update helper ended early: {_SERVICE_RESULTS.get(result, 'it stopped')}"
    _close_interrupted(host, why)
    return 0


# --- setup --------------------------------------------------------------------


def _prepare_host_dir(host_dir: str) -> HostDir:
    """Creates `host/` owned by the hub's user."""
    parent, name = os.path.split(host_dir.rstrip("/"))
    parent_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        with contextlib.suppress(FileExistsError):
            os.mkdir(name, 0o755, dir_fd=parent_fd)
        fd = os.open(
            name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent_fd
        )
        try:
            if os.fstat(fd).st_uid != DATA_UID:
                os.fchown(fd, DATA_UID, DATA_UID)
                os.fchmod(fd, 0o755)
        finally:
            os.close(fd)
    finally:
        os.close(parent_fd)
    return HostDir(host_dir)


def watcher_active() -> bool:
    """palaia-updater.path runs, so a request starts an update."""
    return _unit_active(WATCHER) is True


def _wait_for_container(cfg: dict[str, Any], seconds: int) -> bool:
    parent = os.path.dirname(cfg["host_dir"].rstrip("/"))
    deadline = time.monotonic() + seconds
    while True:
        if container_running(cfg["container"]) and os.path.isdir(parent):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(POLL_SECONDS)


def cmd_setup(args: argparse.Namespace) -> int:
    if args.kind:
        options: dict[str, str] = {}
        for item in args.option:
            key, sep, value = item.partition("=")
            if not sep or key not in INSTALL_OPTIONS:
                say(f"unknown option {key!r}")
                return 2
            options[key] = value
        cfg: dict[str, Any] = {
            "kind": args.kind,
            "host_dir": args.host_dir,
            "container": args.container,
            "install_options": options,
        }
        data = (json.dumps(cfg, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _write_root_file(CONFIG, data, 0o600)
    try:
        cfg = load_config()
    except (OSError, ValueError) as exc:
        say(f"cannot set up: {exc}")
        return 1
    if args.wait and not _wait_for_container(cfg, args.wait):
        say(f"{cfg['container']} did not start; the update button stays off until it runs")
        return 1
    try:
        host = _prepare_host_dir(cfg["host_dir"])
    except OSError as exc:
        say(f"could not prepare {cfg['host_dir']}: {exc}")
        return 1
    # The marker turns the hub's update button on: only while the watcher
    # runs, else the button would write requests nobody acts on.
    if not watcher_active():
        host.remove(MARKER)
        say(f"{WATCHER} is not running, so the update button stays off")
        return 1
    host.write_json(MARKER, {"kind": cfg["kind"], "updater_version": UPDATER_VERSION})
    say(f"ready: {cfg['host_dir']}/{REQUEST} starts an update")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="palaia-updater")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run")
    sub.add_parser("finish")
    setup = sub.add_parser("setup")
    setup.add_argument("--kind", choices=("installer", "pi"))
    setup.add_argument("--host-dir")
    setup.add_argument("--container", default="palaia")
    setup.add_argument("--option", action="append", default=[])
    setup.add_argument("--wait", type=int, default=0)
    old_images = sub.add_parser("remove-old-images")
    old_images.add_argument("--container", required=True)
    old_images.add_argument("--previous", required=True)
    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run()
    if args.command == "finish":
        return cmd_finish()
    if args.command == "remove-old-images":
        remove_old_images(args.container, args.previous)
        return 0
    if args.kind and not (args.host_dir and args.host_dir.startswith("/")):
        parser.error("--kind needs an absolute --host-dir")
    return cmd_setup(args)


if __name__ == "__main__":
    sys.exit(main())
PALAIA_UPDATER
}

# --- What runs on this server (issue #706) -----------------------------------
# The check (PALAIA_CHECK=1) and the install look at the same things and
# change nothing while they look: palaia's own container and data, other
# containers, the programs listening on a port, Tailscale with its Serve and
# Funnel entries, and the firewall. Each function here succeeds, whatever it
# finds, so it can stand in a `$(...)` under `set -e`.

# `docker`, when Docker is here; quiet, and failing, when it is not.
docker_q() {
    command -v docker >/dev/null 2>&1 || return 1
    $SUDO docker "$@" </dev/null 2>/dev/null
}

# Does the text $1 have the line $2?
has_line() {
    case "
$1
" in
        *"
$2
"*) return 0 ;;
    esac
    return 1
}

# Tailscale's settings as setup-page.py's `look` prints them: name=,
# magicdns=, served_port=, other_entry=, then cloud_url= or funnel_port=.
# Empty when Tailscale is missing or not on a tailnet, or python3 is missing.
ts_look() {
    command -v tailscale >/dev/null 2>&1 || return 0
    command -v python3 >/dev/null 2>&1 || return 0
    $SUDO tailscale ip -4 </dev/null >/dev/null 2>&1 || return 0
    setup_page_source | $SUDO python3 - look --target "$CLOUD_TARGET" 2>/dev/null || true
}

# One line per listening TCP socket: "<address:port> <program>[,<program>]".
# A setup page an earlier run left open is palaia's own and left out.
listeners() {
    { $SUDO ss -Hltnp </dev/null 2>/dev/null || true; } | while read -r _state _recv _send local _peer users; do
        ours=0
        for pid in $(printf '%s\n' "$users" | { grep -o 'pid=[0-9]*' || true; } | cut -d= -f2); do
            case "$(ps -o args= -p "$pid" 2>/dev/null || true)" in
                *"/opt/palaia/setup-page.py"*) ours=1 ;;
            esac
        done
        [ "$ours" = "0" ] || continue
        names="$(printf '%s\n' "$users" | { grep -o '"[^"]*"' || true; } | tr -d '"' | sort -u | tr '\n' ',')"
        echo "${local} ${names%,}"
    done
    return 0
}

# One line per container other than palaia's: "<name>|<state>|<image>|<ports>".
other_containers() {
    me=""
    [ "$(hub_owner)" != "ours" ] || me="$CONTAINER_NAME"
    skip=""
    [ "$(addons_owner)" != "ours" ] || skip="$ADDONS_CONTAINER"
    { docker_q ps -a --format '{{.Names}}|{{.State}}|{{.Image}}|{{.Ports}}' || true; } \
        | awk -F'|' -v me="$me" -v skip="$skip" '$1 != me && $1 != skip' | sort
    return 0
}

# Is the container named CONTAINER_NAME palaia's own hub? "ours", "none"
# (there is no such container) or "foreign". palaia's image starts the hub
# through its own entrypoint with palaia's data at /data: this installer,
# install.sh and the compose files alike, since the first image. Anything
# else of that name belongs to something else, which palaia never removes
# (issue #838).
hub_owner() {
    found="$(docker_q inspect --format '{{json .Config.Entrypoint}}|{{range .Mounts}}{{if eq .Destination "/data"}}/data{{end}}{{end}}' "$CONTAINER_NAME")" \
        || { echo none; return 0; }
    if [ "$found" = '["/opt/palaia/entrypoint.sh"]|/data' ]; then
        echo ours
    else
        echo foreign
    fi
}

# Why a container named CONTAINER_NAME keeps palaia from installing, on two
# lines (what, and the one step that solves it); nothing when it is palaia's
# own hub or there is none.
hub_name_clash() {
    [ "$(hub_owner)" = "foreign" ] || return 0
    echo "a container named '${CONTAINER_NAME}' is here that palaia did not start, and palaia needs that name for its own container. palaia leaves that container as it is."
    echo "To install palaia beside it under another name, run: curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=$(free_container_name) sh"
}

# The first of palaia2, palaia3, ... that neither a container nor its add-on
# container uses yet: the count goes on past palaia9, so the name printed is
# always one that is free (review of rc16, #879).
free_container_name() {
    n=2
    while docker_q inspect "palaia$n" >/dev/null || docker_q inspect "palaia$n-addons" >/dev/null; do
        n=$((n + 1))
    done
    echo "palaia$n"
}

# Is the container named ADDONS_CONTAINER palaia's own add-on supervisor?
# "ours", "none" (there is no such container) or "foreign". palaia starts it
# as `palaia supervisor` with its control volume mounted (run_addons; an
# install by install.sh looks the same); anything else of that name belongs
# to something else, which palaia never removes (issue #805).
addons_owner() {
    found="$(docker_q inspect --format '{{json .Config.Entrypoint}}|{{json .Config.Cmd}}|{{range .Mounts}}{{if eq .Destination "/run/palaia-addons"}}{{.Name}}{{end}}{{end}}' "$ADDONS_CONTAINER")" \
        || { echo none; return 0; }
    if [ "$found" = "[\"palaia\"]|[\"supervisor\"]|${CONTROL_VOLUME}" ]; then
        echo ours
    else
        echo foreign
    fi
}

# Why a container named ADDONS_CONTAINER keeps palaia from installing, on
# two lines (what, and the one step that solves it); nothing when it is
# palaia's own or there is none.
addons_name_clash() {
    [ "$(addons_owner)" = "foreign" ] || return 0
    echo "a container named '${ADDONS_CONTAINER}' is here that palaia did not start, and palaia needs that name for the container that runs its add-ons. palaia leaves that container as it is."
    if [ "$(hub_owner)" = "ours" ]; then
        echo "Give that container another name, then run this again: docker rename ${ADDONS_CONTAINER} ${ADDONS_CONTAINER}-other"
        return 0
    fi
    echo "To install palaia beside it under another name, run: curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=$(free_container_name) sh"
}

# What besides palaia uses TCP port $1 here, one line each: a program
# listening on it (any address), another container publishing it, or
# Tailscale Serve or Funnel, which takes it on the tailnet address before any
# program does. Nothing when it is free. Docker's helper (docker-proxy)
# counts as the container it publishes.
port_users() {
    listeners | while read -r local names; do
        [ "${local##*:}" = "$1" ] || continue
        case ",${names}," in *,docker-proxy,*) continue ;; esac
        echo "${names:-a program} on ${local}"
    done
    other_containers | while IFS='|' read -r name _state _image ports; do
        case ", ${ports}" in *":${1}->"*) echo "container '${name}'" ;; esac
    done
    if has_line "${TS_LOOK:-}" "served_port=${1}"; then
        echo "Tailscale Serve or Funnel"
    fi
    return 0
}

# The lines of $1 joined into one: "a; b".
one_line() {
    printf '%s\n' "$1" | sed '/^$/d' | tr '\n' ';' | sed 's/;$//; s/;/; /g'
}

# The first of $1, $1+10, ... $1+90 that nothing uses and that is not $2.
free_port_from() {
    candidate="$1"
    while [ "$candidate" -lt $(($1 + 100)) ]; do
        if [ "$candidate" != "${2:-}" ] && [ -z "$(port_users "$candidate")" ]; then
            echo "$candidate"
            return 0
        fi
        candidate=$((candidate + 10))
    done
    return 0
}

# active, inactive, or none (no ufw here).
ufw_state() {
    command -v ufw >/dev/null 2>&1 || { echo none; return 0; }
    status="$($SUDO ufw status </dev/null 2>/dev/null)" || status=""
    case "$status" in
        "Status: active"*) echo active ;;
        *) echo inactive ;;
    esac
}

# Where palaia's data is: the volume or folder its container uses, else the
# volume VOLUME still here without a container; empty when there is none.
# A container of that name palaia did not start holds none of it.
palaia_data() {
    data=""
    if [ "$(hub_owner)" = "ours" ]; then
        data="$(docker_q inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{if eq .Type "volume"}}{{.Name}}{{else}}{{.Source}}{{end}}{{end}}{{end}}' "$CONTAINER_NAME")" || data=""
    fi
    if [ -z "$data" ] && docker_q volume inspect "$VOLUME" >/dev/null; then
        data="$VOLUME"
    fi
    echo "$data"
}

# The ports palaia's own container publishes, one line each:
# "<container port> <host address, * for every one> <host port>".
palaia_bindings() {
    [ "$(hub_owner)" = "ours" ] || return 0
    # shellcheck disable=SC2016
    docker_q inspect --format '{{range $p, $b := .HostConfig.PortBindings}}{{range $b}}{{$p}} {{if .HostIp}}{{.HostIp}}{{else}}*{{end}} {{.HostPort}}{{"\n"}}{{end}}{{end}}' "$CONTAINER_NAME" || true
}

# Running again, palaia keeps the ports it has — one installed with
# PALAIA_INSTALL_PORT beside another program, say — unless they are given.
adopt_installed_ports() {
    bound="$(palaia_bindings)"
    [ -n "$bound" ] || return 0
    if [ -z "${PALAIA_INSTALL_PORT:-}" ]; then
        hub="$(printf '%s\n' "$bound" | awk '!f && ($1 == "8423/tcp" || $1 == "8420/tcp") && $2 == "127.0.0.1" { print $3; f = 1 }')"
        [ -n "$hub" ] || hub="$(printf '%s\n' "$bound" | awk '!f && $1 == "8420/tcp" && $3 != "80" { print $3; f = 1 }')"
        [ -z "$hub" ] || PORT="$hub"
    fi
    if [ -z "${PALAIA_CLOUD_PORT:-}" ]; then
        cloud="$(printf '%s\n' "$bound" | awk '!f && $1 == "8422/tcp" { print $3; f = 1 }')"
        [ -z "$cloud" ] || CLOUD_PORT="$cloud"
    fi
    CLOUD_TARGET="http://127.0.0.1:${CLOUD_PORT}"
    return 0
}

# palaia's port $1 is used by $2 (one per line), which palaia leaves running:
# stop, and name a free port to run again with.
port_taken() {
    free="$(free_port_from $(($1 + 10)) "$CLOUD_PORT")"
    err "port $1 is used by $(one_line "$2") on this server; palaia leaves that running and stops here, before it starts the hub."
    if [ -n "$free" ]; then
        die "run this command again with PALAIA_INSTALL_PORT=${free} before 'sh': port ${free} is free, and palaia's setup page and address then use it."
    fi
    die "run this command again with PALAIA_INSTALL_PORT set to a free port before 'sh'; palaia's setup page and address then use it."
}

# PALAIA_CHECK=1: what runs here, and what palaia would share or change —
# for the person to hear before anything is installed. Its last line lists
# the options for the installer line ("options: none" when it needs none).
# The check's firewall line, from the rules ufw holds, not only from what
# palaia set up: a setup page's port, also one a stopped run left (#828),
# and on palaia's own firewall whatever it holds beyond palaia's rules
# (#858).
check_firewall() {
    page_ports="$(setup_rules | sort -u | tr '\n' ' ' | sed 's/ $//')"
    page_note=""
    if [ -n "$page_ports" ]; then
        if setup_page_open; then
            page_note=" While the setup page is open it also lets in ${page_ports} for that page; the run that opened the page takes that out."
        else
            page_note=" It also still lets in ${page_ports}, left open by a setup page whose run stopped before its end (a restart); the installer's next run takes that out."
        fi
    fi
    case "$(ufw_state):$(harden_get firewall)" in
        active:palaia)
            mode="$(harden_ufw_mode)"
            echo "palaia check: firewall (ufw): on, palaia's own: it lets in the Tailscale network, Tailscale's port ${TAILSCALE_UDP_PORT}/udp$( [ "$mode" = tailnet ] || echo ' and SSH').$(harden_ufw_others_note "$mode")${page_note}" ;;
        active:*) echo "palaia check: firewall (ufw): on; palaia changes none of its rules (only while its setup page is open it lets that page's port in, and takes that out again).${page_note}" ;;
        inactive:*) echo "palaia check: firewall (ufw): off; the installer leaves it off (securing a new server switches it on, see the server line)." ;;
        none:*) echo "palaia check: firewall: no ufw; the installer adds none (securing a new server does, see the server line)." ;;
    esac
}

check_report() {
    TS_LOOK="$(ts_look)"
    echo "palaia check: what runs on this server (this check changes nothing)."
    options=""
    data="$(palaia_data)"
    state=""
    if [ "$(hub_owner)" = "ours" ]; then
        state="$(docker_q inspect --format '{{.State.Status}} {{.Config.Image}}' "$CONTAINER_NAME")" || state=""
    fi
    if [ -n "$state" ]; then
        echo "palaia check: palaia: installed, ${state%% *} (container '${CONTAINER_NAME}', image ${state#* }), data in '${data:-?}', port ${PORT}. Running the installer again updates it and keeps everything; PALAIA_FRESH=1 starts from scratch instead: a backup first, then its data is deleted."
    elif [ -n "$data" ]; then
        echo "palaia check: palaia: not running, but its data '${data}' is still here; the installer uses it again (PALAIA_FRESH=1 starts from scratch instead: a backup first, then that data is deleted)."
    else
        echo "palaia check: palaia: not installed."
    fi
    if ! command -v docker >/dev/null 2>&1; then
        echo "palaia check: Docker: not installed; the installer adds it."
    else
        others="$(other_containers)"
        if [ -z "$others" ]; then
            echo "palaia check: Docker: installed, no other containers."
        else
            echo "palaia check: Docker: installed; palaia shares it and leaves these containers as they are:"
            printf '%s\n' "$others" | while IFS='|' read -r name cstate image ports; do
                echo "palaia check:   container '${name}': ${cstate}, image ${image}${ports:+, ports ${ports}}"
            done
        fi
        clash="$(hub_name_clash)"
        [ -n "$clash" ] || clash="$(addons_name_clash)"
        if [ -n "$clash" ]; then
            printf '%s\n' "$clash" | sed -n '1s/^/palaia check: the install would stop before changing anything: /p; 2s/^/palaia check:   /p'
        fi
    fi
    ts_name="$(printf '%s\n' "$TS_LOOK" | sed -n 's/^name=//p')"
    short="$HOSTNAME_TS"
    ts_ip=""
    if [ "${PALAIA_NO_TAILSCALE:-0}" = "1" ]; then
        echo "palaia check: Tailscale: not used (PALAIA_NO_TAILSCALE=1)."
    elif ! command -v tailscale >/dev/null 2>&1; then
        echo "palaia check: Tailscale: not installed; the installer adds it and joins this server to your tailnet as '${HOSTNAME_TS}'."
    elif ! ts_ip="$($SUDO tailscale ip -4 </dev/null 2>/dev/null | head -n1)" || [ -z "$ts_ip" ]; then
        ts_ip=""
        echo "palaia check: Tailscale: installed, not on a tailnet; the installer joins this server to yours as '${HOSTNAME_TS}' and changes no setting Tailscale already has."
    elif ! command -v python3 >/dev/null 2>&1; then
        echo "palaia check: Tailscale: on a tailnet (${ts_ip}); palaia shares that connection and keeps the server's name there. python3 is missing, so Tailscale's Serve and Funnel entries were not read."
    elif [ -z "$ts_name" ]; then
        echo "palaia check: Tailscale: on a tailnet (${ts_ip}); palaia shares that connection and keeps the server's name there. Tailscale's settings could not be read, so its name and its Serve and Funnel entries are not known; the installer reads them again."
    else
        short="${ts_name%%.*}"
        echo "palaia check: Tailscale: on a tailnet as ${ts_name}; palaia shares that connection and keeps the name '${short}' (it adds only Serve and Funnel entries of its own)."
        if [ -n "${PALAIA_TS_HOSTNAME:-}" ] && [ "$PALAIA_TS_HOSTNAME" != "$short" ]; then
            echo "palaia check:   PALAIA_TS_HOSTNAME=${PALAIA_TS_HOSTNAME} is not used: this server is already '${short}' on the tailnet, and renaming it would change that address for everything else on it."
        fi
        printf '%s\n' "$TS_LOOK" | sed -n 's/^other_entry=/palaia check:   Serve or Funnel entry of another service, left as it is: /p'
    fi
    hub_port="$PORT"
    taken="$(port_users "$PORT")"
    if [ -z "$taken" ]; then
        echo "palaia check: port ${PORT} (palaia's setup page and dashboard): free."
    else
        hub_port="$(free_port_from $((PORT + 10)) "$CLOUD_PORT")"
        if [ -n "$hub_port" ]; then
            options="PALAIA_INSTALL_PORT=${hub_port}"
            echo "palaia check: port ${PORT} (palaia's setup page and dashboard): used by $(one_line "$taken"), which palaia leaves running; it moves to port ${hub_port} (${options})."
        else
            hub_port="<port>"
            echo "palaia check: port ${PORT} (palaia's setup page and dashboard): used by $(one_line "$taken"), which palaia leaves running; no port from $((PORT + 10)) to $((PORT + 90)) is free: choose one with PALAIA_INSTALL_PORT."
        fi
    fi
    taken="$(port_users "$CLOUD_PORT")"
    if [ -z "$taken" ]; then
        echo "palaia check: port ${CLOUD_PORT} on 127.0.0.1 (palaia's cloud entry): free."
    else
        cloud_free="$(free_port_from $((CLOUD_PORT + 10)) "$hub_port")"
        options="${options:+$options }PALAIA_CLOUD_PORT=${cloud_free:-<port>}"
        echo "palaia check: port ${CLOUD_PORT} on 127.0.0.1 (palaia's cloud entry): used by $(one_line "$taken"), which palaia leaves running; it moves to ${cloud_free:-another free port} (PALAIA_CLOUD_PORT=${cloud_free:-<port>})."
    fi
    if [ "${PALAIA_NO_TAILSCALE:-0}" != "1" ]; then
        # On an update palaia's own container holds port 80 there; the
        # install replaces it, so that is no conflict.
        OWN_PORT80="$(palaia_bindings | awk '$3 == "80" { printf "%s:80 ", ($2 == "*" ? "0.0.0.0" : $2) }')"
        if [ -n "$ts_ip" ] && { [ -z "$ts_name" ] || has_line "$TS_LOOK" "magicdns=0"; }; then
            # Without MagicDNS (or its answer) palaia opens at the tailnet
            # address with its port, as setup-page.py's `address` says.
            echo "palaia check: palaia's address: http://${ts_ip}:${hub_port}/ (MagicDNS is off or not known here, so the address is a number; the installer says how to turn MagicDNS on)."
        elif port80_free "$ts_ip"; then
            echo "palaia check: port 80 on the tailnet address: free, so palaia opens as http://${short}/."
        else
            users="$(port_users 80)"
            echo "palaia check: port 80 on the tailnet address: used by $(one_line "${users:-another program}"), so palaia's address keeps its port number: http://${short}:${hub_port}/."
        fi
        cloud_url="$(printf '%s\n' "$TS_LOOK" | sed -n 's/^cloud_url=//p')"
        funnel_port="$(printf '%s\n' "$TS_LOOK" | sed -n 's/^funnel_port=//p')"
        if [ -n "$cloud_url" ]; then
            echo "palaia check: cloud access: on, at ${cloud_url} (palaia's own)."
        elif [ -n "$ts_ip" ] && [ -z "$ts_name" ]; then
            echo "palaia check: cloud access: not known here (Tailscale's settings could not be read); the installer checks it again."
        elif [ -z "$ts_name" ]; then
            echo "palaia check: cloud access: once the server is on your tailnet, at https://${short}.<your tailnet>.ts.net"
        elif [ "$funnel_port" = "443" ]; then
            echo "palaia check: cloud access: possible, at https://${ts_name}"
        elif [ -n "$funnel_port" ]; then
            echo "palaia check: cloud access: possible, at https://${ts_name}:${funnel_port} — port 443 is used by another Serve or Funnel entry here, which palaia leaves as it is."
        else
            echo "palaia check: cloud access: not possible here — all three ports Funnel offers (443, 8443 and 10000) are used by other Serve or Funnel entries, which palaia leaves as they are. palaia works on the private network."
        fi
    fi
    check_firewall
    programs="$(listeners | while read -r local names; do
        case ",${names}," in *,docker-proxy,*|*,tailscaled,*) continue ;; esac
        echo "${names} on ${local}"
    done | sort -u)"
    if [ -z "$programs" ]; then
        echo "palaia check: other programs listening: none."
    else
        echo "palaia check: other programs listening: $(one_line "$programs"); palaia leaves them running."
    fi
    resolve_image
    if [ -n "$IMAGE_MISSING" ]; then
        echo "palaia check: image: ${IMAGE_NOTE}"
    else
        echo "palaia check: image: ${IMAGE}${IMAGE_NOTE:+ — ${IMAGE_NOTE}}"
    fi
    if [ -d "$UPDATER_UNITS" ] && command -v systemctl >/dev/null 2>&1; then
        echo "palaia check: update button: the installer adds a small update helper (palaia-updater.path and palaia-updater.service, run by systemd, no open port), so palaia's dashboard can install updates."
    else
        echo "palaia check: update button: off here (no systemd); running the installer again updates palaia."
    fi
    echo "palaia check: server: $(server_line)"
    echo "palaia check: options: ${options:-none}"
}

# What the install must leave as it is, one line each: other containers and
# their state, the programs listening (by name and address), this server's
# Tailscale name and the Serve and Funnel entries of other services, and an
# active firewall's rules. Docker's helper and Tailscale's own sockets are
# left out: their containers and Tailscale's settings stand for them.
others_snapshot() {
    TS_LOOK="$(ts_look)"
    other_containers | sed 's/^/container /'
    listeners | while read -r local names; do
        case ",${names}," in *,docker-proxy,*|*,tailscaled,*) continue ;; esac
        echo "listening ${names} on ${local}"
    done | sort -u
    printf '%s\n' "$TS_LOOK" | sed -n 's/^name=\(..*\)$/tailscale name \1/p; s/^other_entry=/tailscale serve /p'
    if [ "$(ufw_state)" = "active" ]; then
        # The setup page's rule is palaia's own, there only while a page is
        # open (#828).
        { $SUDO ufw status </dev/null 2>/dev/null || true; } | sed -n '/^--/,$p' \
            | sed "1d; /^\$/d; /# ${SETUP_RULE_NOTE}\$/d; s/^/firewall rule /"
    fi
    return 0
}

# The end of the install: is everything others_snapshot saw at its start
# still there? Additions are palaia's own (its container, its Tailscale and
# firewall entries) and do not count.
report_others() {
    after="$(others_snapshot)"
    gone="$(printf '%s\n' "$OTHERS_BEFORE" | while IFS= read -r line; do
        [ -n "$line" ] || continue
        has_line "$after" "$line" || printf '%s\n' "$line"
    done)"
    if [ -z "$OTHERS_BEFORE" ]; then
        log "other services: none were found before the install."
    elif [ -z "$gone" ]; then
        log "other services: as before ✓ — every container, listening program, Tailscale entry and firewall rule found before the install is unchanged."
    else
        log "WARNING: other services: these were here before the install and are not the same now:"
        printf '%s\n' "$gone" | sed 's/^/palaia:     /'
        log "  palaia changes none of them; find out what happened before changing anything."
    fi
}

# What the setup page's exit status ($1, setup-page.py's header lists them)
# means for the install; sets CLOUD_ASKED=1 when the page asked about cloud
# access, and keeps "Keep it private" as this server's choice. Before a page that closed counts as a failure, the tailnet is
# checked the way a rerun checks it: a login finished at Tailscale just as the
# page closed joins the server all the same, and that is no failure (#732).
setup_page_ended() {
    case "$1" in
        0) CLOUD_ASKED=1 ;;
        7)
            CLOUD_ASKED=1
            CLOUD=0
            remember_choice PALAIA_CLOUD 0
            log "cloud access stays off, as chosen on the setup page; later runs and updates keep it so. PALAIA_CLOUD=1 turns it on." ;;
        4) port_taken "$PORT" "another program" ;;
        5) die "Tailscale could not join this server (what it said and the likely cause are above)." ;;
        *)
            if $SUDO tailscale ip -4 </dev/null >/dev/null 2>&1; then
                log "the setup page has closed, and this server is on the tailnet: going on."
            else
                die "the setup page closed without joining the tailnet. Run this command again for a new page and code."
            fi ;;
    esac
}

# A server already on a tailnet keeps its name there: palaia shares the
# connection, and renaming the machine would change another service's
# address. Says so when PALAIA_TS_HOSTNAME asked for another name.
note_kept_name() {
    ts_name="$(printf '%s\n' "${TS_LOOK:-}" | sed -n 's/^name=//p')"
    ts_name="${ts_name%%.*}"
    if [ -n "${PALAIA_TS_HOSTNAME:-}" ] && [ -n "$ts_name" ] && [ "$ts_name" != "$PALAIA_TS_HOSTNAME" ]; then
        log "  it is on it as '${ts_name}': palaia shares that connection and leaves the name as it is (PALAIA_TS_HOSTNAME=${PALAIA_TS_HOSTNAME} is not used)."
    fi
    return 0
}

# --- New or already set up; securing a new server (issue #823) ---------------
# palaia is a good citizen: on a server that was set up before, it leaves SSH,
# the firewall, the accounts and the updates exactly as they are. A server set
# up for palaia alone relies on palaia for its security, so there, after the
# person agreed (the install guide asks once; the setup file has a line for
# it), PALAIA_HARDEN secures it, one step per run, each safe to run again. No
# provider web console is assumed: the way in afterwards is only what these
# steps checked.
#   prepare  automatic security updates; fail2ban against password guessing;
#            ufw on, letting in tailscale0, 41641/udp and SSH. With the
#            person's own account (PALAIA_HARDEN_USER, sudo group, its
#            password set by the person afterwards through the install
#            guide's password window or `sudo passwd <account>`) and a key
#            from their computer (PALAIA_HARDEN_KEY), the two together: that
#            account with that key, and the same key on the provider's
#            account, which is never deleted, locked or changed otherwise.
#            Without them (no terminal on the person's computer) SSH keeps
#            password login for now.
#   keyonly  once that account has a password and logged in with its key:
#            SSH by key only for every account, through a drop-in that sorts
#            before the cloud image's 50-cloud-init.conf, and no root login
#            with a password, checked as SSH really applies it. SSH stays
#            open to the internet: the person's key is the way in even when
#            Tailscale fails.
#   close    only when the person chooses it, after keyonly, once that
#            account logged in by key over tailscale0 (sshd's log shows it):
#            SSH no longer let in from the internet, checked against the
#            exact rules ufw then holds. An undo is armed first and runs after
#            HARDEN_UNDO_SECONDS, also after a reboot; only a login after all
#            that counts for it.
#   confirm  ends the undo, but only after a key login of that account over
#            tailscale0 since `close`, with SSH and ufw still as it left them.
#   undo     what the timer runs: without such a login it puts the firewall
#            back as `close` found it (SSH open, key only), and ends only
#            once that is checked (a failed run is retried every minute).
# HARDEN_STATE records what palaia did here (no secret: readable by all):
# stage prepared, secured or closing; once secured, ssh internet or tailnet.
HARDEN_STATE="/etc/palaia/hardening"
HARDEN_SAVED="/var/lib/palaia/hardening"
HARDEN_DROPIN="/etc/ssh/sshd_config.d/00-palaia-hardening.conf"
HARDEN_UNITS="/etc/systemd/system"
HARDEN_UNDO_SECONDS=600
HARDEN_SCRIPT="/opt/palaia/harden.sh"
HARDEN_F2B="/etc/fail2ban/jail.d/palaia-sshd.local"
HARDEN_UPGRADES="/etc/apt/apt.conf.d/20auto-upgrades"
SSHD_CONFIG="/etc/ssh/sshd_config"
SSHD_DROPINS="/etc/ssh/sshd_config.d"
SSHD_SHIPPED="/usr/share/openssh/sshd_config"
LOGIN_DEFS="/etc/login.defs"
UFW_DIR="/etc/ufw"
# Where the ufw package keeps the files it installs into UFW_DIR, and its
# settings file dpkg tracks by checksum.
UFW_SHIPPED="/usr/share/ufw"
UFW_DEFAULTS="/etc/default/ufw"
# nftables' kernel module (loaded once any nftables or iptables-nft rule
# was) and where the kernel lists the tables of the older iptables.
NFT_MODULE="/sys/module/nf_tables"
IPT_PROC="/proc/net"
# Tailscale's port for direct connections between devices.
TAILSCALE_UDP_PORT=41641

# The value HARDEN_STATE holds for $1, or nothing; only from a plain file root
# owns, so a planted one changes nothing.
harden_get() {
    if [ ! -f "$HARDEN_STATE" ] || [ -L "$HARDEN_STATE" ] || [ ! -O "$HARDEN_STATE" ]; then
        return 0
    fi
    sed -n "s/^$1=//p" "$HARDEN_STATE" 2>/dev/null | tail -n1
    return 0
}

# Keeps $2 as the value of $1 in HARDEN_STATE.
harden_set() {
    # A value it holds already leaves the file as it is (a rerun changes nothing).
    [ "$(harden_get "$1")" != "$2" ] || return 0
    # shellcheck disable=SC2016
    { grep -v "^$1=" "$HARDEN_STATE" 2>/dev/null || true; printf '%s=%s\n' "$1" "$2"; } \
        | $SUDO sh -c 'umask 022; mkdir -p "$(dirname "$1")" && cat > "$1.new" && mv -f "$1.new" "$1"' palaia "$HARDEN_STATE"
}

# The provider's account: the one PALAIA_HARDEN_PROVIDER names (the setup
# file names the image's initial account, since it runs as root), else the
# one that ran this command, else root. Once securing started, the one
# recorded then (later runs may come from the person's own account).
harden_provider() {
    kept="$(harden_get provider)"
    if [ -n "$kept" ]; then
        echo "$kept"
    elif { [ "${PALAIA_HARDEN_PROVIDER:-}" = root ] || plain_user_name "${PALAIA_HARDEN_PROVIDER:-}"; } \
        && getent passwd "$PALAIA_HARDEN_PROVIDER" >/dev/null 2>&1; then
        echo "$PALAIA_HARDEN_PROVIDER"
    elif plain_user_name "${PALAIA_INSTALLED_BY:-}" && getent passwd "$PALAIA_INSTALLED_BY" >/dev/null 2>&1; then
        echo "$PALAIA_INSTALLED_BY"
    else
        echo root
    fi
}

# A name for the person's own account: lowercase, starting with a letter or
# _, at most 32 characters; never root.
harden_user_name() {
    case "${1:-}" in
        ''|root|[!a-z_]*|*[!a-z0-9_-]*) return 1 ;;
    esac
    [ "${#1}" -le 32 ]
}

# The public key in $1 as "<type> <key>" (its comment dropped), or a failure:
# 2 for a private key, 1 for anything else that is not a public key.
harden_key() {
    case "$1" in *PRIVATE*) return 2 ;; esac
    set -f
    # shellcheck disable=SC2086
    set -- $1
    set +f
    case "${1:-}" in
        ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|sk-ssh-ed25519@openssh.com|sk-ecdsa-sha2-nistp256@openssh.com) ;;
        *) return 1 ;;
    esac
    case "${2:-}" in
        ''|*[!A-Za-z0-9+/=]*) return 1 ;;
    esac
    key_check="$(mktemp)"
    printf '%s %s\n' "$1" "$2" > "$key_check"
    if ! ssh-keygen -l -f "$key_check" >/dev/null 2>&1; then
        rm -f "$key_check"
        return 1
    fi
    rm -f "$key_check"
    printf '%s %s\n' "$1" "$2"
}

# Adds the key $2 to the account $1's authorized_keys, once; changes nothing
# else of that account. A last line without its line break (valid for sshd)
# gets one first, so the key starts a line of its own and the key before it
# stays whole (issue #827).
harden_add_key() {
    home="$(getent passwd "$1" | cut -d: -f6)"
    group="$(id -gn "$1" 2>/dev/null)" || group=""
    if [ -z "$home" ] || [ ! -d "$home" ] || [ -z "$group" ]; then
        die "the account '$1' has no home folder for its key; nothing more was changed."
    fi
    if [ -L "$home/.ssh" ] || [ -L "$home/.ssh/authorized_keys" ]; then
        die "$home/.ssh of '$1' is a link; palaia does not write through it. Nothing more was changed."
    fi
    if [ ! -d "$home/.ssh" ]; then
        $SUDO install -d -m 0700 -o "$1" -g "$group" "$home/.ssh"
    fi
    if [ ! -f "$home/.ssh/authorized_keys" ]; then
        $SUDO install -m 0600 -o "$1" -g "$group" /dev/null "$home/.ssh/authorized_keys"
    fi
    body="${2#* }"
    if ! $SUDO grep -qF " ${body}" "$home/.ssh/authorized_keys"; then
        line="$2"
        # The last byte is a line of its own for grep: it matches unless
        # that byte is a line break (or the file is empty).
        if $SUDO tail -c 1 "$home/.ssh/authorized_keys" | grep -q .; then
            line="
$2"
        fi
        printf '%s\n' "$line" | $SUDO tee -a "$home/.ssh/authorized_keys" >/dev/null
    fi
}

# The ports sshd listens on (22 when it cannot be asked).
ssh_ports() {
    # sshd -T needs its runtime folder, which a server that never started
    # sshd lacks; the check makes nothing, so it reads the Port lines instead.
    if [ "${PALAIA_CHECK:-0}" != "1" ] && [ ! -d /run/sshd ]; then
        $SUDO mkdir -p -m 0755 /run/sshd 2>/dev/null || true
    fi
    ports="$($SUDO sshd -T </dev/null 2>/dev/null | awk '$1 == "port" { print $2 }' | sort -u)" || ports=""
    if [ -z "$ports" ]; then
        ports="$($SUDO cat "$SSHD_CONFIG" "$SSHD_DROPINS"/*.conf </dev/null 2>/dev/null \
            | awk 'tolower($1) == "port" { print $2 }' | sort -u)" || ports=""
    fi
    echo "${ports:-22}"
}

# Is the program $1 on port $2 one of the system's own, SSH included?
# systemd itself holds SSH's port where sshd starts on demand (Ubuntu).
system_listener() {
    case "$1" in
        sshd|sshd-session) return 0 ;;
        systemd) case " $(ssh_ports | tr '\n' ' ') " in *" $2 "*) return 0 ;; esac; return 1 ;;
        systemd-resolve|systemd-network|systemd-timesyn|chronyd|ntpd|dhclient|dhcpcd) return 0 ;;
    esac
    return 1
}

# Is the address $1 (from ss) only on this server or only on the tailnet?
local_address() {
    case "$1" in
        127.*|"[::1]"|"[::1]"%*|"[::ffff:127."*) return 0 ;;
    esac
    for own in $($SUDO tailscale ip 2>/dev/null </dev/null); do
        case "$1" in "$own"|"[$own]") return 0 ;; esac
    done
    return 1
}

# The programs (TCP and UDP) that listen here besides SSH, the system's own
# services and palaia's own (Docker's helper for its ports, Tailscale, its
# setup page): "public <program> on <address>" or "local <program> on
# <address>", one line each.
other_listeners() {
    for proto in t u; do
        { $SUDO ss -Hl${proto}np </dev/null 2>/dev/null || true; } | while read -r _state _recv _send local _peer users; do
            names="$(printf '%s\n' "$users" | { grep -o '"[^"]*"' || true; } | tr -d '"' | sort -u)"
            pids="$(printf '%s\n' "$users" | { grep -o 'pid=[0-9]*' || true; } | cut -d= -f2)"
            ours=0
            for pid in $pids; do
                case "$(ps -o args= -p "$pid" 2>/dev/null || true)" in
                    *"/opt/palaia/setup-page.py"*) ours=1 ;;
                esac
            done
            [ "$ours" = "0" ] || continue
            address="${local%:*}"
            port="${local##*:}"
            for name in ${names:-}; do
                case "$name" in tailscaled|docker-proxy) continue ;; esac
                system_listener "$name" "$port" && continue
                if local_address "$address"; then
                    echo "local ${name} on ${local}"
                else
                    echo "public ${name} on ${local}"
                fi
            done
            # A socket with no program behind it (one the kernel holds, such
            # as WireGuard's) is a service too.
            [ -n "$names" ] || echo "public a service of the kernel on ${local}"
        done
    done | sort -u
    return 0
}

# Accounts of people: uid from UID_MIN to UID_MAX (/etc/login.defs), one name
# a line.
person_accounts() {
    min="$(awk '$1 == "UID_MIN" { print $2 }' "$LOGIN_DEFS" 2>/dev/null)"
    max="$(awk '$1 == "UID_MAX" { print $2 }' "$LOGIN_DEFS" 2>/dev/null)"
    { getent passwd 2>/dev/null || true; } | awk -F: -v min="${min:-1000}" -v max="${max:-60000}" \
        '$3 >= min && $3 <= max && $1 != "nobody" { print $1 }'
    return 0
}

# Why this server is not new, one reason a line: "in use: <why>" when it
# clearly runs or was set up for something else, "unsure: <why>" when it may
# have been. Nothing when it is new. palaia's own traces never count: its
# containers, its port helpers, its setup page, and the account, firewall and
# SSH settings its securing made.
server_reasons() {
    provider="$(harden_provider)"
    own="$(harden_get user)"
    for port in $(ssh_ports); do
        [ "$port" = 22 ] || echo "in use: SSH listens on port ${port}, not 22"
    done
    other_listeners | while read -r where name; do
        if [ "$where" = public ]; then
            echo "in use: ${name} is reachable from outside"
        else
            echo "unsure: ${name}"
        fi
    done
    for server in nginx apache2 httpd caddy lighttpd; do
        if command -v "$server" >/dev/null 2>&1; then
            echo "in use: a web server (${server}) is installed"
        fi
    done
    # A container named CONTAINER_NAME or ADDONS_CONTAINER that palaia did
    # not start is another service (issues #838 and #805).
    own_hub=""
    [ "$(hub_owner)" != "ours" ] || own_hub="$CONTAINER_NAME"
    own_addons=""
    [ "$(addons_owner)" != "ours" ] || own_addons="$ADDONS_CONTAINER"
    { docker_q ps -a --format '{{.Names}}' || true; } | while read -r name; do
        case "$name" in
            ""|"$own_hub"|"$own_addons"|palaia-addon-*) continue ;;
        esac
        echo "in use: container '${name}'"
    done
    if command -v docker >/dev/null 2>&1 && [ -z "$(palaia_data)" ]; then
        echo "unsure: Docker is installed, without palaia"
    fi
    if [ "$(harden_get firewall)" != palaia ]; then
        case "$(ufw_state)" in
            active) echo "in use: a firewall is on (ufw)" ;;
            inactive)
                ufw_as_shipped \
                    || echo "in use: ufw is off but set up (its rules or settings differ from what it ships, and switching it on would apply them)" ;;
            none)
                ufw_as_shipped \
                    || echo "unsure: ufw is not installed, but files of it are left in ${UFW_DIR}" ;;
        esac
    fi
    if systemctl is-active --quiet firewalld 2>/dev/null; then
        echo "in use: a firewall is on (firewalld)"
    fi
    if systemctl is-enabled --quiet nftables 2>/dev/null; then
        echo "in use: firewall rules load at every start (nftables)"
    elif systemctl is-active --quiet nftables 2>/dev/null; then
        echo "in use: firewall rules are loaded (nftables)"
    else
        foreign_firewall_rules
    fi
    if systemctl is-enabled --quiet netfilter-persistent 2>/dev/null; then
        echo "in use: firewall rules load at every start (netfilter-persistent)"
    fi
    person_accounts | while read -r name; do
        [ "$name" != "$provider" ] && [ "$name" != "$own" ] || continue
        echo "unsure: an account '${name}' besides ${provider}"
    done
    if [ ! -f "$SSHD_SHIPPED" ]; then
        echo "unsure: SSH's settings cannot be compared with what the system ships"
    elif ! cmp -s "$SSHD_CONFIG" "$SSHD_SHIPPED"; then
        echo "unsure: SSH's settings (${SSHD_CONFIG}) differ from what the system ships"
    fi
    for dropin in "$SSHD_DROPINS"/*; do
        [ -e "$dropin" ] || continue
        case "${dropin##*/}" in
            "${HARDEN_DROPIN##*/}") continue ;;
            50-cloud-init.conf|60-cloudimg-settings.conf)
                shipped_dropin "$dropin" \
                    || echo "unsure: SSH has its own settings in ${dropin} (not what the cloud image or cloud-init write there)"
                continue ;;
        esac
        echo "unsure: SSH has extra settings in ${dropin}"
    done
    return 0
}

# The `server:` reason for the first firewall rule in effect now that none of
# ufw, Docker or Tailscale set ("in use: ... (nftables: table inet filter,
# chain input)"), nothing when there is none (#932): rules loaded by hand, or
# by a service that does not start at boot, hold until the next restart and
# are someone's firewall all the same. A rule is theirs when it sits in one of
# their chains (DOCKER*, ts-*, ufw-*, ufw6-*) or Docker's own table, jumps to
# one, or names one of Docker's bridges; the policy drop Docker gives
# forwarding and the one ufw gives incoming traffic are theirs too. Reads
# only: nftables is asked only when its module is loaded (no rules can exist
# otherwise, and asking would load it), the older iptables only for tables
# the kernel lists. Tables the kernel lists whose rules cannot be read, or a
# list that exists but cannot be read, are "unsure" (#1044): a read error is
# not an empty firewall.
foreign_firewall_rules() {
    ufw_on=0
    [ "$(ufw_state)" != active ] || ufw_on=1
    if [ -d "$NFT_MODULE" ] && command -v nft >/dev/null 2>&1; then
        # A listing that fails is not an empty ruleset (#1091), as for the
        # older iptables below.
        if ! nft_rules="$($SUDO nft list ruleset </dev/null 2>/dev/null)"; then
            echo "unsure: nftables is loaded, but nft list ruleset cannot read its rules"
            return 0
        fi
        found="$(printf '%s\n' "$nft_rules" | awk -v ufw="$ufw_on" '
            function own(name) { return name ~ /^(DOCKER|ts-|ufw6?-)/ }
            { line = $0; sub(/^[ \t]+/, "", line); sub(/[ \t]+$/, "", line) }
            line == "" || line ~ /^#/ { next }
            depth == 0 && line ~ /^table / { fam = $2; tbl = $3; depth = 1; next }
            line ~ /\{$/ {
                depth++
                if (depth == 2) { inchain = (line ~ /^chain /); chain = $2 }
                next
            }
            line ~ /^}/ { depth--; if (depth < 2) inchain = 0; next }
            depth != 2 || !inchain || tbl == "docker-bridges" || own(chain) { next }
            line ~ /^type .* hook / {
                if (line ~ /policy drop/ && line !~ /hook forward/ \
                    && !(ufw && (fam == "ip" || fam == "ip6") && tbl == "filter")) {
                    print "nftables: table " fam " " tbl ", chain " chain; exit
                }
                next
            }
            line ~ /^(comment|devices) / { next }
            line ~ /(jump|goto) (DOCKER|ts-|ufw6?-)/ || line ~ /"(docker0|br-[0-9a-f]+)"/ { next }
            { print "nftables: table " fam " " tbl ", chain " chain; exit }
        ')"
        if [ -n "$found" ]; then
            echo "in use: firewall rules are in effect that neither ufw, Docker nor Tailscale set (${found})"
            return 0
        fi
    fi
    for family in ip ip6; do
        names="$IPT_PROC/${family}_tables_names"
        # No list: the kernel has no table of the older iptables.
        [ -e "$names" ] || continue
        # Read, not `-s`: a procfs file reports size 0 whatever it holds.
        # Root may read it only, hence $SUDO.
        if ! ipt_tables="$($SUDO cat "$names" </dev/null 2>/dev/null)"; then
            echo "unsure: the kernel's list of ${family}tables tables (${names}) cannot be read"
            return 0
        fi
        [ -n "$ipt_tables" ] || continue
        if ! command -v "${family}tables-legacy-save" >/dev/null 2>&1; then
            echo "unsure: the kernel has ${family}tables tables, but ${family}tables-legacy-save is missing to read their rules"
            return 0
        fi
        if ! ipt_rules="$($SUDO "${family}tables-legacy-save" </dev/null 2>/dev/null)"; then
            echo "unsure: the kernel has ${family}tables tables, but ${family}tables-legacy-save cannot read their rules"
            return 0
        fi
        found="$(printf '%s\n' "$ipt_rules" | awk -v ufw="$ufw_on" -v cmd="${family}tables" '
            /^\*/ { tbl = substr($0, 2); next }
            /^:/ {
                chain = substr($1, 2)
                if ((chain == "INPUT" || chain == "OUTPUT") && $2 == "DROP" && !(ufw && tbl == "filter")) {
                    print cmd ": table " tbl ", chain " chain; exit
                }
                next
            }
            /^-A / {
                chain = $2
                if (chain ~ /^(DOCKER|ts-|ufw6?-)/) next
                if ($0 ~ /-j (DOCKER|ts-|ufw6?-)/ || $0 ~ /(docker0|br-[0-9a-f]+)/) next
                print cmd ": table " tbl ", chain " chain; exit
            }
        ')"
        if [ -n "$found" ]; then
            echo "in use: firewall rules are in effect that neither ufw, Docker nor Tailscale set (${found})"
            return 0
        fi
    done
    return 0
}

# Is the cloud image's SSH drop-in $1 exactly what the image or cloud-init
# wrote there? Ubuntu's cloud images ship 60-cloudimg-settings.conf as
# "PasswordAuthentication no" (livecd-rootfs). cloud-init writes
# 50-cloud-init.conf as "PasswordAuthentication yes" or "no" from its
# ssh_pwauth setting, and without that setting writes none. Anything else,
# or a setting that cannot be read, is not known to be the image's.
shipped_dropin() {
    case "${1##*/}" in
        60-cloudimg-settings.conf) value=no ;;
        50-cloud-init.conf)
            pwauth="$($SUDO cloud-init query combined_cloud_config.ssh_pwauth </dev/null 2>/dev/null)" || return 1
            case "$pwauth" in
                true) value=yes ;;
                false) value=no ;;
                *) return 1 ;;
            esac ;;
        *) return 1 ;;
    esac
    printf 'PasswordAuthentication %s\n' "$value" | $SUDO cmp -s - "$1"
}

# Are the file $1 and the file $2 the same (both missing included)?
same_file() {
    if [ ! -e "$1" ] && [ ! -e "$2" ]; then
        return 0
    fi
    $SUDO cmp -s "$1" "$2" </dev/null
}

# Is ufw as its package leaves it, also while it is off: its rule files and
# init files as the templates in UFW_SHIPPED, ufw.conf too (but for its
# ENABLED= line, which ufw switches itself), and the package's settings files
# (UFW_DEFAULTS, sysctl.conf) as dpkg's checksums say? Not installed: no
# file of it left in UFW_DIR but the SSH profile openssh-server puts there.
# A file it cannot read is not known to be as shipped.
ufw_as_shipped() {
    if ! command -v ufw >/dev/null 2>&1; then
        for file in "$UFW_DIR"/* "$UFW_DEFAULTS"; do
            [ -e "$file" ] || continue
            [ "$file" = "$UFW_DIR/applications.d" ] || return 1
        done
        return 0
    fi
    for file in before.rules before6.rules after.rules after6.rules user.rules user6.rules; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/iptables/$file" || return 1
    done
    for file in before.init after.init; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/$file" || return 1
    done
    live="$($SUDO sed '/^ENABLED=/d' "$UFW_DIR/ufw.conf" </dev/null 2>/dev/null)" || return 1
    shipped="$(sed '/^ENABLED=/d' "$UFW_SHIPPED/ufw.conf" 2>/dev/null)" || return 1
    [ "$live" = "$shipped" ] || return 1
    sums="$(dpkg-query -W -f='${Conffiles}\n' ufw </dev/null 2>/dev/null)" || return 1
    for file in "$UFW_DEFAULTS" "$UFW_DIR/sysctl.conf"; do
        want="$(printf '%s\n' "$sums" | awk -v file="$file" '$1 == file { print $2 }')"
        have="$($SUDO md5sum "$file" </dev/null 2>/dev/null | cut -d' ' -f1)" || have=""
        [ -n "$want" ] && [ "$have" = "$want" ] || return 1
    done
    return 0
}

# What the check says about this server, in one line after "server: ".
server_line() {
    stage="$(harden_get stage)"
    user="$(harden_get user)"
    case "$stage" in
        secured)
            if [ "$(harden_get ssh)" = tailnet ]; then
                echo "secured by palaia: ${user} logs in by key over Tailscale only; nothing more to do."
            else
                echo "secured by palaia: SSH takes keys only, and ${user} logs in by key, also from the internet; nothing more to do (PALAIA_HARDEN=close would close SSH to all but Tailscale, only when the person asks)."
            fi
            return 0 ;;
        closing)
            echo "securing started and not finished: SSH is closed to the internet, opened again (key only) at $(harden_undo_time) unless ${user} logs in over Tailscale and PALAIA_HARDEN=confirm runs."
            return 0 ;;
        prepared)
            if [ -z "$(harden_get prepared_at)" ]; then
                echo "securing started and not finished: PALAIA_HARDEN=prepare stopped before its end, so automatic updates, fail2ban or the firewall may be missing; next PALAIA_HARDEN=prepare again (it goes on where it stopped)."
            elif [ -n "$user" ]; then
                echo "securing started and not finished (account ${user}); next PALAIA_HARDEN=keyonly, once that account has a password and logged in with its key."
            else
                echo "securing started and not finished: firewall, automatic updates and fail2ban are on, but SSH still takes passwords (no key yet), so anyone can keep guessing; next, from a computer with a terminal, PALAIA_HARDEN=prepare with PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY, then keyonly."
            fi
            return 0 ;;
    esac
    reasons="$(server_reasons)"
    if [ -z "$reasons" ]; then
        echo "new — only SSH and the system's own services run here, no firewall is on, no account besides $(harden_provider), SSH as the system ships it. Securing it is recommended; ask the person first (PALAIA_HARDEN)."
    elif printf '%s\n' "$reasons" | grep -q '^in use: '; then
        echo "already set up — $(one_line "$(printf '%s\n' "$reasons" | sed 's/^[a-z ]*: //')"). palaia leaves its SSH, firewall, accounts and updates as they are."
    else
        echo "not sure — $(one_line "$(printf '%s\n' "$reasons" | sed 's/^[a-z ]*: //')"). That counts as already set up unless the person says the server is new and only for palaia."
    fi
}

# The first of the addresses on stdin that Tailscale routes (through
# tailscale0), or nothing.
tailnet_address() {
    while read -r address; do
        route="$($SUDO ip route get "$address" </dev/null 2>/dev/null)" || route=""
        case "$route " in
            *" dev tailscale0 "*) echo "$address"; return 0 ;;
        esac
    done
    return 0
}

# The addresses $1 logged in from by key since the time $2 (seconds since
# 1970), as sshd's log names them, one a line.
key_logins_since() {
    { $SUDO journalctl -q --no-pager -o cat --since "@$2" _COMM=sshd _COMM=sshd-session </dev/null 2>/dev/null || true; } \
        | sed -n "s/^Accepted publickey for $1 from \([0-9A-Fa-f.:]*\) port .*/\1/p" | sort -u
}

# Did $1 log in by key over Tailscale since the time $2? LOGIN_ADDRESS is
# then that address.
tailnet_login_since() {
    LOGIN_ADDRESS="$(key_logins_since "$1" "$2" | tailnet_address)" || LOGIN_ADDRESS=""
    [ -n "$LOGIN_ADDRESS" ]
}

# Did $1 log in by key over Tailscale after the place $2 in sshd's log (a
# journal cursor), in a connection none of the SSH processes $3 (running
# when $2 was taken) made? A login only counts when it began after the
# change it is to prove. LOGIN_ADDRESS is then its address.
tailnet_login_after() {
    LOGIN_ADDRESS=""
    [ -n "$2" ] || return 1
    LOGIN_ADDRESS="$({ $SUDO journalctl -q --no-pager -o short --after-cursor "$2" _COMM=sshd _COMM=sshd-session </dev/null 2>/dev/null || true; } \
        | sed -n "s/^.*\[\([0-9][0-9]*\)\]: Accepted publickey for $1 from \([0-9A-Fa-f.:]*\) port .*/\1 \2/p" \
        | while read -r pid address; do
            case " $3 " in *" ${pid} "*) continue ;; esac
            echo "$address"
        done | tailnet_address)" || LOGIN_ADDRESS=""
    [ -n "$LOGIN_ADDRESS" ]
}

# The place sshd's log has reached (a journal cursor), and the SSH processes
# running now: what `close` marks once its changes are in place.
journal_mark() {
    $SUDO journalctl -q --no-pager -n 0 --show-cursor </dev/null 2>/dev/null | sed -n 's/^-- cursor: //p' | tail -n 1
}
sshd_pids() {
    { ps -eo pid=,comm= 2>/dev/null || true; } | awk '$2 == "sshd" || $2 == "sshd-session" { printf "%s ", $1 }'
}

# Installs Debian packages $@ when one is missing.
harden_packages() {
    missing=""
    for package in "$@"; do
        dpkg -s "$package" >/dev/null 2>&1 || missing="${missing} ${package}"
    done
    [ -n "$missing" ] || return 0
    command -v apt-get >/dev/null 2>&1 || die "this server has no apt-get to install${missing}; securing it here is not supported."
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get update -q >/dev/null 2>&1 || true
    # shellcheck disable=SC2086
    $SUDO env DEBIAN_FRONTEND=noninteractive apt-get install -y -q $missing >/dev/null 2>&1 \
        || die "could not install${missing} (apt-get failed); run this again."
}

# Security updates install themselves (unattended-upgrades), and fail2ban
# blocks an address that keeps guessing SSH passwords while SSH is open.
harden_basics() {
    harden_packages unattended-upgrades fail2ban python3-systemd
    printf '%s\n' 'APT::Periodic::Update-Package-Lists "1";' 'APT::Periodic::Unattended-Upgrade "1";' \
        | $SUDO tee "$HARDEN_UPGRADES" >/dev/null
    $SUDO mkdir -p "$(dirname "$HARDEN_F2B")"
    printf '%s\n' '# palaia (issue #823): block addresses that keep guessing SSH passwords.' \
        '[sshd]' 'enabled = true' 'backend = systemd' | $SUDO tee "$HARDEN_F2B" >/dev/null
    $SUDO systemctl enable fail2ban >/dev/null 2>&1 || true
    $SUDO systemctl restart fail2ban >/dev/null 2>&1 \
        || log "WARNING: fail2ban did not start ('journalctl -u fail2ban' shows why)."
}

# Which of palaia's firewalls this server keeps: tailnet once the person
# chose to close SSH to the internet (and while `close` runs), else internet.
harden_ufw_mode() {
    if [ "$(harden_get stage)" = closing ] || [ "$(harden_get ssh)" = tailnet ]; then
        echo tailnet
    else
        echo internet
    fi
}

# palaia's ufw rules for the mode $1, one command a line, written exactly as
# `ufw show added` lists them: Tailscale's network, its port and, unless $1
# is tailnet, SSH on each port it listens on.
harden_ufw_rules() {
    echo "ufw allow in on tailscale0 comment 'palaia: your Tailscale network'"
    echo "ufw allow ${TAILSCALE_UDP_PORT}/udp comment 'palaia: Tailscale direct connections'"
    if [ "$1" != tailnet ]; then
        for port in $(ssh_ports); do
            echo "ufw allow ${port}/tcp comment 'palaia: SSH'"
        done
    fi
    return 0
}

# ufw on, as palaia's own: nothing comes in but what harden_ufw_rules lets
# in. An ufw that is on and not palaia's stays as it is; palaia never resets
# one.
harden_firewall() {
    case "$(ufw_state)" in
        active)
            if [ "$(harden_get firewall)" != palaia ]; then
                log "firewall: ufw was on already, set up by someone else; its rules stay as they are."
                return 0
            fi ;;
        none) harden_packages ufw ;;
    esac
    # Recorded before the first change, so a run that stops halfway goes on
    # where it stopped next time instead of taking its own rules for someone
    # else's.
    harden_set firewall palaia
    $SUDO ufw default deny incoming </dev/null >/dev/null \
        && $SUDO ufw default allow outgoing </dev/null >/dev/null \
        || die "ufw did not take its defaults (deny what comes in, allow what goes out); run this again, it goes on where it stopped."
    harden_ufw_rules "$(harden_ufw_mode)" | while read -r rule; do
        eval "\$SUDO $rule" </dev/null >/dev/null || exit 1
    done || die "ufw did not take palaia's rules; run this again, it goes on where it stopped."
    $SUDO ufw --force enable </dev/null >/dev/null \
        || die "ufw did not switch on; run this again, it goes on where it stopped."
}

# What palaia's own ufw holds beyond palaia's rules for the mode $1, one item
# a line, for the check and prepare to name (issue #858): a rule someone
# added, a default that lets in what no rule turns away, rule files changed
# from how ufw ships them; the same harden_ufw_exact refuses. A setup page's
# rule is not among them: the check names it on its own (#828). palaia
# leaves all of it as it is.
harden_ufw_others() {
    own="$(harden_ufw_rules "$1")"
    if added="$($SUDO ufw show added </dev/null 2>/dev/null)"; then
        printf '%s\n' "$added" | sed '1d' | while IFS= read -r rule; do
            case "$rule" in "" | "(None)") continue ;; esac
            printf '%s\n' "$rule" | grep -qx "ufw allow [0-9][0-9]*/tcp comment '${SETUP_RULE_NOTE}'" && continue
            printf '%s\n' "$own" | grep -qxF -- "$rule" && continue
            echo "the rule \"${rule#ufw }\""
        done
    else
        echo "rules ufw did not list"
    fi
    incoming="$($SUDO ufw status verbose </dev/null 2>/dev/null | sed -n 's/^Default: \([a-z]*\) (incoming).*/\1/p')" || incoming=""
    [ "$incoming" != allow ] || echo "a default that lets in what no rule turns away"
    changed=""
    for file in before.rules before6.rules after.rules after6.rules; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/iptables/$file" || changed="${changed:+$changed, }$file"
    done
    for file in before.init after.init; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/$file" || changed="${changed:+$changed, }$file"
    done
    [ -z "$changed" ] || echo "rule files changed from how ufw ships them (${changed})"
    return 0
}

# The sentence the check and prepare add for harden_ufw_others $1; empty
# when palaia's own ufw holds nothing beyond palaia's rules.
harden_ufw_others_note() {
    others="$(harden_ufw_others "$1" | awk 'NR > 1 { printf "; " } { printf "%s", $0 }')"
    [ -z "$others" ] || echo " Beyond that it holds what palaia did not set up and leaves as it is: ${others}."
}

# Is ufw on, turning away what comes in unless a rule lets it, with exactly
# palaia's rules for the mode $1 and its other rule files as shipped? A rule
# palaia did not make, or a question ufw does not answer, is never a yes.
harden_ufw_exact() {
    verbose="$($SUDO ufw status verbose </dev/null 2>/dev/null)" || return 1
    printf '%s\n' "$verbose" | grep -qx 'Status: active' || return 1
    printf '%s\n' "$verbose" | grep -q '^Default: deny (incoming)' || return 1
    added="$($SUDO ufw show added </dev/null 2>/dev/null)" || return 1
    [ "$(printf '%s\n' "$added" | sed '1d' | sort)" = "$(harden_ufw_rules "$1" | sort)" ] || return 1
    for file in before.rules before6.rules after.rules after6.rules; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/iptables/$file" || return 1
    done
    for file in before.init after.init; do
        same_file "$UFW_DIR/$file" "$UFW_SHIPPED/$file" || return 1
    done
    return 0
}

harden_prepare() {
    user="${PALAIA_HARDEN_USER:-}"
    key=""
    provider="$(harden_provider)"
    if [ "$(harden_get firewall)" != palaia ] && [ "$(ufw_state)" != active ] && ! ufw_as_shipped; then
        die "ufw is off but not as it ships (rules or settings someone made); palaia leaves this firewall as it is, so this server counts as set up before. Nothing was changed."
    fi
    if [ -n "$user" ] || [ -n "${PALAIA_HARDEN_KEY:-}" ]; then
        [ -n "$user" ] && [ -n "${PALAIA_HARDEN_KEY:-}" ] \
            || die "PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY go together: the person's own account and a public key from their computer for it (without a key, leave out both). Nothing was changed."
        harden_user_name "$user" \
            || die "'${user}' cannot be an account name: lowercase letters, digits, - and _, starting with a letter. Nothing was changed."
        status=0
        key="$(harden_key "$PALAIA_HARDEN_KEY")" || status=$?
        [ "$status" != 2 ] || die "that is a private key, which never leaves the person's computer. Use the .pub file next to it. Nothing was changed."
        [ "$status" = 0 ] || die "PALAIA_HARDEN_KEY is not a public key (it starts like 'ssh-ed25519 AAAA'). Nothing was changed."
        kept="$(harden_get user)"
        [ -z "$kept" ] || [ "$kept" = "$user" ] \
            || die "this server's own account is '${kept}' already; run this again with PALAIA_HARDEN_USER=${kept}. Nothing was changed."
        [ "$user" != "$provider" ] \
            || die "'${user}' is the provider's account; the person's own account needs another name. Nothing was changed."
        if [ -z "$kept" ] && getent passwd "$user" >/dev/null 2>&1; then
            die "an account '${user}' exists already and palaia did not make it; choose another name. Nothing was changed."
        fi
    fi
    [ -n "$(harden_get stage)" ] || harden_set stage prepared
    if [ -n "$user" ]; then
        # The provider's account counts from here on: the key goes on it.
        harden_set provider "$provider"
        harden_set user "$user"
        if ! getent passwd "$user" >/dev/null 2>&1; then
            group="sudo"
            getent group sudo >/dev/null 2>&1 || group="wheel"
            $SUDO useradd --create-home --shell /bin/bash --groups "$group" "$user" \
                || die "could not make the account '${user}'."
            log "account ${user}: made, in the ${group} group; its password comes next (the person sets it)."
        else
            log "account ${user}: there already (made by palaia)."
        fi
        harden_add_key "$user" "$key"
        harden_add_key "$provider" "$key"
        log "key: on ${user} and on ${provider}; ${provider} keeps its password and its keys."
    elif [ -z "$(harden_get user)" ]; then
        log "no own account and key (no terminal on the person's computer): SSH keeps password login for now. From a computer with a terminal, PALAIA_HARDEN=prepare with PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY, then keyonly, switch it to keys only."
    fi
    harden_basics
    log "updates: security updates install themselves (unattended-upgrades)."
    log "fail2ban: an address that keeps guessing SSH passwords is blocked."
    harden_firewall
    if [ "$(harden_get firewall)" = palaia ]; then
        # Rules someone added stay; the line names them (#858).
        mode="$(harden_ufw_mode)"
        others="$(harden_ufw_others_note "$mode")"
        if [ "$mode" = tailnet ]; then
            log "firewall: on; it lets in your Tailscale network and Tailscale's port ${TAILSCALE_UDP_PORT}/udp.${others}"
        else
            log "firewall: on; it lets in your Tailscale network, Tailscale's port ${TAILSCALE_UDP_PORT}/udp and SSH.${others}"
        fi
    fi
    # Set only once every part above is done: a prepare that stopped halfway
    # is not finished, and keyonly waits for it.
    [ -n "$(harden_get prepared_at)" ] || harden_set prepared_at "$(date +%s)"
}

# Reloads a running SSH server; fails when the reload does. Not running:
# sshd reads its settings when it next starts.
harden_reload_ssh() {
    for unit in ssh.service sshd.service; do
        if $SUDO systemctl is-active --quiet "$unit" </dev/null 2>/dev/null; then
            $SUDO systemctl reload "$unit" </dev/null >/dev/null 2>&1
            return
        fi
    done
    return 0
}

# palaia's SSH drop-in, with the root rule $1.
harden_dropin_text() {
    printf '%s\n' '# palaia (issue #823): SSH by key only. Written by get-palaia.sh'"'"'s' \
        '# PALAIA_HARDEN=keyonly; it sorts before the cloud image'"'"'s 50-cloud-init.conf,' \
        '# so these values win (sshd keeps the first one it reads).' \
        'PasswordAuthentication no' \
        'KbdInteractiveAuthentication no' \
        "PermitRootLogin $1"
}

# Every setting SSH reads, one a line: "match <keyword> <value>" for one in
# a Match block or in a file included from one, "global <keyword> <value>"
# otherwise (the keyword in lowercase), and "unreadable <file>" for a file
# it names but that cannot be read. Include lines are followed as sshd
# follows them (globs; a relative path from SSHD_CONFIG's folder), at most
# 16 deep; a Match block runs to the end of its file.
sshd_settings() {
    todo="global ${SSHD_CONFIG}"
    depth=0
    while [ -n "$todo" ]; do
        depth=$((depth + 1))
        if [ "$depth" -gt 16 ]; then
            echo "unreadable (Include lines nested more than 16 deep)"
            return 0
        fi
        found="$(printf '%s\n' "$todo" | while read -r where file; do
            [ -n "$file" ] || continue
            if ! text="$($SUDO cat "$file" </dev/null 2>/dev/null)"; then
                echo "unreadable ${file}"
                continue
            fi
            printf '%s\n' "$text" | awk -v where="$where" '
                {
                    sub(/^[ \t]+/, "")
                    if ($0 ~ /^#/ || NF == 0) next
                    if (match($0, /^[A-Za-z]+[ \t]*=[ \t]*/)) {
                        key = $0
                        sub(/[ \t]*=.*/, "", key)
                        $0 = key " " substr($0, RLENGTH + 1)
                    }
                    key = tolower($1)
                    if (key == "match") { where = "match"; next }
                    if (key == "include") {
                        for (i = 2; i <= NF; i++) print "include", where, $i
                        next
                    }
                    print where, key, $2
                }'
        done)"
        printf '%s\n' "$found" | grep -v -e '^include ' -e '^$' || true
        todo="$(printf '%s\n' "$found" | sed -n 's/^include //p' | while read -r where pattern; do
            case "$pattern" in
                /*) ;;
                *) pattern="${SSHD_CONFIG%/*}/${pattern}" ;;
            esac
            # shellcheck disable=SC2086 # a glob, as sshd expands it
            for file in $pattern; do
                [ ! -e "$file" ] || echo "${where} ${file}"
            done
        done)"
    done
    return 0
}

# Can a Match block in SSH's settings turn a password back on: password,
# keyboard-interactive or empty-password login set to anything but no, or
# a root login that takes a password? A settings file that cannot be read
# counts as one. Says which.
ssh_match_reopens() {
    sshd_settings | awk '
        $1 == "unreadable" { $1 = ""; print "a settings file that cannot be read:" $0; found = 1; exit }
        $1 != "match" { next }
        { value = tolower($3) }
        $2 ~ /^(passwordauthentication|kbdinteractiveauthentication|challengeresponseauthentication|permitemptypasswords)$/ && value != "no" {
            print "a Match block setting " $2 " " $3; found = 1; exit
        }
        $2 == "permitrootlogin" && value !~ /^(no|prohibit-password|without-password|forced-commands-only)$/ {
            print "a Match block setting " $2 " " $3; found = 1; exit
        }
        END { exit !found }'
}

# Do the settings SSH really uses (sshd -T -C) say key only and the root
# rule $1 for the person's account, the provider's account and root, from a
# tailnet address ($2, else one of Tailscale's) and from a public address,
# on every port SSH listens on, with no Match block that could turn a
# password back on?
harden_ssh_keyonly() {
    if ssh_match_reopens >/dev/null; then
        return 1
    fi
    root_rule="$1"
    peer="${2:-100.100.100.100}"
    shown="$root_rule"
    [ "$root_rule" = no ] || shown='\(prohibit\|without\)-password'
    [ -d /run/sshd ] || $SUDO mkdir -p -m 0755 /run/sshd 2>/dev/null || true
    tailnet_here="$($SUDO tailscale ip -4 </dev/null 2>/dev/null | head -n 1)" || tailnet_here=""
    public_peer=198.51.100.7
    public_here="$($SUDO ip route get "$public_peer" </dev/null 2>/dev/null | sed -n 's/.* src \([^ ]*\).*/\1/p' | head -n 1)" || public_here=""
    for account in "$(harden_get user)" "$(harden_provider)" root; do
        [ -n "$account" ] || continue
        for from in "${peer}|${tailnet_here:-100.64.0.1}" "${public_peer}|${public_here:-0.0.0.0}"; do
            for port in $(ssh_ports); do
                spec="user=${account},host=${from%%|*},addr=${from%%|*},laddr=${from##*|},lport=${port}"
                effective="$($SUDO sshd -T -C "$spec" </dev/null 2>/dev/null)" || return 1
                printf '%s\n' "$effective" | grep -qx 'passwordauthentication no' || return 1
                printf '%s\n' "$effective" | grep -qx '\(kbdinteractive\|challengeresponse\)authentication no' || return 1
                printf '%s\n' "$effective" | grep -qx "permitrootlogin ${shown}" || return 1
            done
        done
    done
    return 0
}

# Is SSH as `keyonly` left it: palaia's drop-in in place and in force? $1:
# the person's tailnet address, if known.
harden_still_keyonly() {
    root_rule=no
    [ "$(harden_provider)" != root ] || root_rule=prohibit-password
    [ "$($SUDO cat "$HARDEN_DROPIN" </dev/null 2>/dev/null)" = "$(harden_dropin_text "$root_rule")" ] \
        && harden_ssh_keyonly "$root_rule" "${1:-}"
}

# Is everything as `close` left it: SSH by key only, and ufw with exactly
# palaia's rules without SSH? $1: the person's tailnet address.
harden_still_closed() {
    harden_still_keyonly "${1:-}" && harden_ufw_exact tailnet
}

harden_keyonly() {
    stage="$(harden_get stage)"
    user="$(harden_get user)"
    provider="$(harden_provider)"
    case "$stage" in
        secured|closing)
            log "SSH takes keys only here already; nothing changed."
            return 0 ;;
    esac
    [ -n "$user" ] && getent passwd "$user" >/dev/null 2>&1 \
        || die "there is no own account yet: PALAIA_HARDEN=prepare with PALAIA_HARDEN_USER and PALAIA_HARDEN_KEY comes first (it needs a key from the person's computer). Nothing was changed."
    [ -n "$(harden_get prepared_at)" ] \
        || die "PALAIA_HARDEN=prepare stopped before its end, so automatic updates, fail2ban or the firewall may be missing; run it again first (it goes on where it stopped). Nothing was changed."
    if [ "$($SUDO passwd -S "$user" 2>/dev/null | awk '{ print $2 }')" != P ]; then
        die "${user} has no password yet, and its sudo needs one. Set it first (the install guide's password window, or 'sudo passwd ${user}'). Nothing was changed."
    fi
    if reason="$(ssh_match_reopens)"; then
        die "SSH's settings have ${reason}, which can let passwords back in; palaia leaves SSH as it is. Nothing was changed."
    fi
    key_logins="$(key_logins_since "$user" "$(harden_get prepared_at)")"
    [ -n "$key_logins" ] \
        || die "first log in as ${user} with the person's key (ssh ${user}@<this server> true), then run this again: that shows the key works before passwords go. Nothing was changed."
    root_login=no
    [ "$provider" != root ] || root_login=prohibit-password
    { harden_dropin_text "$root_login" | $SUDO tee "$HARDEN_DROPIN" >/dev/null && $SUDO chmod 644 "$HARDEN_DROPIN"; } \
        || harden_keyonly_back "could not write SSH's settings"
    harden_ssh_keyonly "$root_login" \
        || harden_keyonly_back "SSH did not take palaia's settings for every login (does ${SSHD_CONFIG} include ${SSHD_DROPINS}?)"
    harden_reload_ssh || harden_keyonly_back "SSH did not reload its settings"
    harden_set ssh internet
    harden_set secured_at "$(date +%s)"
    harden_set stage secured
    log "SSH: keys only now (no password login for any account), root login ${root_login}. It stays open to the internet, so ${user}'s key is the way in even when Tailscale fails."
}

# Takes palaia's SSH drop-in out again after `keyonly` failed with the
# reason $1.
harden_keyonly_back() {
    if $SUDO rm -f "$HARDEN_DROPIN" && harden_reload_ssh; then
        die "$1; SSH is as it was."
    fi
    die "$1, and SSH did not reload once palaia's settings were out again; they are gone from ${SSHD_DROPINS}, so SSH starts without them, and the key login checked before works either way."
}

# Saves what `close` changes (the firewall) to HARDEN_SAVED, so the undo can
# put it back.
harden_save() {
    $SUDO rm -rf "$HARDEN_SAVED" && $SUDO install -d -m 0700 "$HARDEN_SAVED" || return 1
    for file in user.rules user6.rules ufw.conf; do
        [ ! -f "$UFW_DIR/$file" ] || $SUDO cp -p "$UFW_DIR/$file" "$HARDEN_SAVED/$file" || return 1
    done
    ufw_state | $SUDO tee "$HARDEN_SAVED/ufw-state" >/dev/null
}

# Puts back what harden_save saved and reloads the firewall; fails unless
# every step worked and ufw's files and state are then as saved.
harden_restore() {
    failed=0
    if [ ! -f "$HARDEN_SAVED/ufw-state" ]; then
        err "what close saved (${HARDEN_SAVED}) is missing; nothing to put back."
        return 1
    fi
    for file in user.rules user6.rules ufw.conf; do
        [ ! -f "$HARDEN_SAVED/$file" ] || $SUDO cp -p "$HARDEN_SAVED/$file" "$UFW_DIR/$file" || failed=1
    done
    saved_state="$($SUDO cat "$HARDEN_SAVED/ufw-state" </dev/null 2>/dev/null)"
    if [ "$saved_state" = active ]; then
        $SUDO ufw --force enable </dev/null >/dev/null 2>&1 || failed=1
        $SUDO ufw reload </dev/null >/dev/null 2>&1 || failed=1
    else
        $SUDO ufw --force disable </dev/null >/dev/null 2>&1 || failed=1
    fi
    for file in user.rules user6.rules ufw.conf; do
        [ ! -f "$HARDEN_SAVED/$file" ] || $SUDO cmp -s "$HARDEN_SAVED/$file" "$UFW_DIR/$file" || failed=1
    done
    [ "$(ufw_state)" = "$saved_state" ] || failed=1
    return "$failed"
}

# The undo `close` arms: a timer that runs `PALAIA_HARDEN=undo` on the
# install text in HARDEN_SCRIPT after HARDEN_UNDO_SECONDS, and as long as
# it is armed, that long after every start of the server.
harden_arm() {
    # A run that fails (its restore not proven) or hangs (stopped after two
    # minutes) is run again a minute later, as often as it takes.
    printf '%s\n' '[Unit]' \
        'Description=palaia: open SSH to the internet again unless closing it was confirmed' \
        'Documentation=https://github.com/byte5ai/palaia/issues/823' \
        'StartLimitIntervalSec=0' \
        '' '[Service]' \
        'Type=oneshot' \
        'Environment=PALAIA_HARDEN=undo' \
        "ExecStart=/bin/sh ${HARDEN_SCRIPT}" \
        'TimeoutStartSec=120' \
        'Restart=on-failure' \
        'RestartSec=60' \
        | $SUDO tee "${HARDEN_UNITS}/palaia-harden-undo.service" >/dev/null
    printf '%s\n' '[Unit]' \
        'Description=palaia: undo of closing SSH, unless confirmed in time' \
        '' '[Timer]' \
        "OnActiveSec=${HARDEN_UNDO_SECONDS}" \
        'AccuracySec=1s' \
        '' '[Install]' \
        'WantedBy=timers.target' \
        | $SUDO tee "${HARDEN_UNITS}/palaia-harden-undo.timer" >/dev/null
    $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
    $SUDO systemctl reset-failed palaia-harden-undo.service >/dev/null 2>&1 || true
    $SUDO systemctl enable palaia-harden-undo.timer >/dev/null 2>&1 \
        && $SUDO systemctl restart palaia-harden-undo.timer >/dev/null 2>&1 \
        || die "could not arm the undo (systemd); nothing was closed."
}

harden_disarm() {
    $SUDO systemctl disable --now palaia-harden-undo.timer >/dev/null 2>&1 || true
    $SUDO rm -f "${HARDEN_UNITS}/palaia-harden-undo.timer" "${HARDEN_UNITS}/palaia-harden-undo.service"
    $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
}

# HH:MM of the undo, from the time `close` closed SSH.
harden_undo_time() {
    date -d "@$(( $(harden_get closed_at) + HARDEN_UNDO_SECONDS ))" +%H:%M 2>/dev/null || echo "10 minutes after closing"
}

harden_close() {
    stage="$(harden_get stage)"
    user="$(harden_get user)"
    case "${stage}:$(harden_get ssh)" in
        secured:tailnet)
            log "SSH is closed to the internet already; nothing changed."
            return 0 ;;
        secured:*|closing:*) ;;
        *) die "SSH still takes passwords here: PALAIA_HARDEN=keyonly comes first. Nothing was changed." ;;
    esac
    [ "$(harden_get firewall)" = palaia ] \
        || die "the firewall here was not set up by palaia, so palaia does not close it. Nothing was changed."
    publics="$(other_listeners | sed -n 's/^public //p')"
    [ -z "$publics" ] \
        || die "closing the firewall would cut off $(one_line "$publics"), which palaia leaves running. Nothing was changed."
    harden_still_keyonly \
        || die "SSH's settings are no longer as PALAIA_HARDEN=keyonly left them (or a Match block can let passwords back in); palaia does not close SSH then. Nothing was changed."
    $SUDO ip link show tailscale0 >/dev/null 2>&1 && $SUDO tailscale ip -4 >/dev/null 2>&1 </dev/null \
        || die "this server is not on Tailscale yet, so closing SSH to the internet would shut everyone out. Nothing was changed."
    tailnet_login_since "$user" "$(harden_get prepared_at)" \
        || die "first log in as ${user} over Tailscale with the person's key (ssh ${user}@$($SUDO tailscale ip -4 2>/dev/null </dev/null | head -n1) true), then run this again: that shows SSH works there before it closes here. Nothing was changed."
    if [ "$stage" != closing ]; then
        harden_ufw_exact internet \
            || die "the firewall holds rules palaia did not make, lets in more by default, or did not answer ('sudo ufw show added' and 'sudo ufw status verbose' show it); palaia closes only its own firewall. Nothing was changed."
        harden_save || die "could not save the firewall's state in ${HARDEN_SAVED}; nothing was closed."
        harden_set closed_at "$(date +%s)"
        harden_arm
        harden_set stage closing
    fi
    for port in $(ssh_ports); do
        $SUDO ufw delete allow "${port}/tcp" </dev/null >/dev/null 2>&1 || true
    done
    $SUDO ufw reload </dev/null >/dev/null 2>&1 || harden_back "the firewall did not reload"
    harden_ufw_exact tailnet || harden_back "the firewall still lets SSH in from the internet, or holds rules palaia did not make"
    # Only a login after this point, in a connection made after it, shows the
    # changes above work.
    mark="$(journal_mark)"
    [ -n "$mark" ] || harden_back "sshd's log cannot be read, so no login could confirm this"
    harden_set closed_pids "$(sshd_pids)"
    harden_set closed_mark "$mark"
    log "firewall: it lets in only your Tailscale network and Tailscale's port ${TAILSCALE_UDP_PORT}/udp; SSH from the internet is closed."
    log "check now: log in as ${user} over Tailscale, then run PALAIA_HARDEN=confirm. Without that, SSH opens to the internet again (key only) at $(harden_undo_time)."
}

# Puts the firewall back after `close` failed with the reason $1, and ends
# the undo once that is proven; if it is not, the undo stays armed and tries
# again.
harden_back() {
    if harden_restore; then
        harden_disarm
        harden_set stage secured
        die "$1; the firewall is as it was, SSH open to the internet (key only)."
    fi
    die "$1, and putting the firewall back did not work either; the undo stays armed and tries again every minute."
}

# Keeps SSH closed to the internet: the undo goes.
harden_keep() {
    harden_disarm
    $SUDO rm -rf "$HARDEN_SAVED"
    harden_set ssh tailnet
    harden_set stage secured
}

harden_confirm() {
    stage="$(harden_get stage)"
    user="$(harden_get user)"
    case "${stage}:$(harden_get ssh)" in
        secured:tailnet) log "SSH is closed to the internet already; nothing changed."; return 0 ;;
        closing:*) ;;
        *) die "SSH was not closed to the internet (PALAIA_HARDEN=close comes first); nothing changed." ;;
    esac
    tailnet_login_after "$user" "$(harden_get closed_mark)" "$(harden_get closed_pids)" \
        || die "no login of ${user} over Tailscale since SSH was closed, so the undo at $(harden_undo_time) stays armed. Log in as ${user} over Tailscale, then run this again."
    harden_still_closed "$LOGIN_ADDRESS" \
        || die "SSH or the firewall is no longer as close left it, so the undo at $(harden_undo_time) stays armed. Run PALAIA_HARDEN=close again, then log in and confirm."
    harden_keep
    log "secured: ${user} logs in by key over Tailscale only; SSH from the internet and password login stay off."
}

harden_undo() {
    stage="$(harden_get stage)"
    user="$(harden_get user)"
    if [ "$stage" != closing ]; then
        harden_disarm
        log "nothing to undo (securing is ${stage:-not started})."
        return 0
    fi
    if [ -n "$user" ] && tailnet_login_after "$user" "$(harden_get closed_mark)" "$(harden_get closed_pids)" \
        && harden_still_closed "$LOGIN_ADDRESS"; then
        harden_keep
        log "kept: ${user} logged in over Tailscale after SSH was closed; SSH stays closed to the internet."
        return 0
    fi
    if ! harden_restore; then
        err "putting the firewall back did not work; the undo stays armed and tries again in a minute."
        exit 1
    fi
    harden_disarm
    harden_set stage secured
    harden_set undone_at "$(date +%s)"
    log "undone: the firewall is back as it was before SSH was closed (SSH open to the internet, key only), because ${user} did not log in over Tailscale in time."
}

harden_step() {
    # A firewall rule a setup page left open goes first (#828): no step
    # reports or checks a firewall that lets in more than it says.
    drop_setup_rules
    case "$1" in
        prepare) harden_prepare ;;
        keyonly) harden_keyonly ;;
        close) harden_close ;;
        confirm) harden_confirm ;;
        undo) harden_undo ;;
        *) die "PALAIA_HARDEN=$1 is not a step; the steps are prepare, keyonly, close, confirm and undo." ;;
    esac
}

# Securing comes before anything that asks Docker: the undo must run even
# when Docker hangs.
if [ -n "${PALAIA_HARDEN:-}" ] && [ "${PALAIA_CHECK:-0}" != "1" ]; then
    harden_step "$PALAIA_HARDEN" </dev/null
    exit 0
fi
adopt_installed_ports
if [ "${PALAIA_CHECK:-0}" = "1" ]; then
    check_report </dev/null
    exit 0
fi
# Every run, whatever path it takes below (a key, a server on its tailnet
# already, an update): a setup page rule a stopped run left goes (#828).
drop_setup_rules </dev/null
keep_cloud_choice
# The key, if any, goes into a file only root can read; Tailscale reads it
# from there (`--auth-key=file:`), so it is never a command-line argument.
if [ -n "${PALAIA_TSKEY_FILE:-}" ]; then
    $SUDO test -s "$PALAIA_TSKEY_FILE" || die "PALAIA_TSKEY_FILE=${PALAIA_TSKEY_FILE} does not exist or is empty."
    KEYFILE="$PALAIA_TSKEY_FILE"
elif [ -n "${PALAIA_TSKEY:-}" ]; then
    KEYFILE="$($SUDO mktemp /root/.palaia-tskey.XXXXXX 2>/dev/null || mktemp)"
    printf '%s' "$PALAIA_TSKEY" | $SUDO tee "$KEYFILE" >/dev/null
    $SUDO chmod 600 "$KEYFILE"
fi
unset PALAIA_TSKEY 2>/dev/null || true
# Tailscale's own keys start with tskey-; a self-hosted control server
# (PALAIA_TS_LOGIN_SERVER, e.g. Headscale) has its own format.
if [ -n "$KEYFILE" ] && [ -z "$LOGIN_SERVER" ]; then
    case "$($SUDO head -c 6 "$KEYFILE")" in
        tskey-) : ;;
        *) die "that is not a Tailscale auth key (it should start with 'tskey-auth-'). You may have copied an access token — use 'Generate auth key'." ;;
    esac
fi

# Note what else runs here, to compare at the end, and stop before any
# change when palaia's port is taken (after the key file is known, so that a
# stop here deletes it too).
OTHERS_BEFORE="$(others_snapshot </dev/null)"
TS_LOOK="$(ts_look </dev/null)"
# Someone else's container under palaia's name first: its way out, another
# name, is then also the command the port stop below asks to run again.
clash="$(hub_name_clash </dev/null)"
[ -z "$clash" ] || die "$(printf '%s\n' "$clash" | head -n1) Nothing was changed. $(printf '%s\n' "$clash" | tail -n1)"
taken="$(port_users "$PORT" </dev/null)"
[ -z "$taken" ] || port_taken "$PORT" "$taken"
clash="$(addons_name_clash </dev/null)"
[ -z "$clash" ] || die "$(printf '%s\n' "$clash" | head -n1) Nothing was changed. $(printf '%s\n' "$clash" | tail -n1)"
if [ "$PORT" != "8420" ] || [ "$CLOUD_PORT" != "8422" ]; then
    log "palaia's ports: ${PORT}, and ${CLOUD_PORT} on 127.0.0.1 for its cloud entry."
fi
# A fresh start deletes palaia's data volume later; a folder of the person's
# own (PALAIA_VOLUME=/path) is never deleted, so that stops before any change.
if [ "${PALAIA_FRESH:-0}" = "1" ]; then
    fresh_data="$(palaia_data </dev/null)"
    case "$fresh_data" in
        /*) die "PALAIA_FRESH=1: palaia keeps its data in the folder ${fresh_data}, not in a Docker volume, and this installer never deletes a folder. Nothing was changed. Back that folder up and empty it yourself, then run this again without PALAIA_FRESH." ;;
    esac
fi

# --- Docker -----------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
    log "installing Docker ..."
    curl -fsSL https://get.docker.com | $SUDO sh
fi
$SUDO systemctl enable --now docker >/dev/null 2>&1 || true
DOCKER="docker"
docker info >/dev/null 2>&1 || DOCKER="$SUDO docker"

# Is 127.0.0.1:CLOUD_PORT free, or held by this palaia's own container?
cloud_port_is_ours() {
    if $DOCKER inspect --format '{{range .HostConfig.PortBindings}}{{range .}}{{.HostIp}}:{{.HostPort}} {{end}}{{end}}' \
        "${CONTAINER_NAME}" 2>/dev/null | grep -q "127.0.0.1:${CLOUD_PORT} "; then
        return 0
    fi
    ! $SUDO ss -Htln "sport = :${CLOUD_PORT}" 2>/dev/null | grep -q .
}
$DOCKER info >/dev/null 2>&1 || die "Docker is installed but not reachable (daemon down, or no permission)."

# --- Tailscale (unless explicitly disabled) ---------------------------------
BIND_ADDR="0.0.0.0"
CLOUD_URL=""
if [ "${PALAIA_NO_TAILSCALE:-0}" = "1" ]; then
    log "PALAIA_NO_TAILSCALE=1 — skipping Tailscale; the hub will bind to ${BIND_ADDR} (LAN only if you firewall it)."
    CLOUD=0
else
    if ! command -v tailscale >/dev/null 2>&1; then
        log "installing Tailscale ..."
        install_tailscale
    fi
    $SUDO systemctl enable --now tailscaled >/dev/null 2>&1 || true
    # After a reboot, start Docker only once tailscaled is up, so the container
    # usually finds its tailnet address to bind to (issue #400). tailscaled
    # being up does not mean the address is there, though: it needs the
    # control server first. When it is late, Docker's start fails ("cannot
    # assign requested address") and Docker never tries again — its restart
    # policy covers a container that exits, not one that never started, and
    # the failed start can leave it detached from its network. A small boot
    # unit waits for the address, attaches the container again and repeats
    # that one failed start (issue #614), without holding Docker up for other
    # containers.
    if [ -d /etc/systemd/system ]; then
        $SUDO mkdir -p /etc/systemd/system/docker.service.d /opt/palaia
        printf '[Unit]\nAfter=tailscaled.service\nWants=tailscaled.service\n' \
            | $SUDO tee /etc/systemd/system/docker.service.d/palaia-after-tailscale.conf >/dev/null
        $SUDO tee /opt/palaia/start-on-tailnet.sh >/dev/null <<'PALAIA_START_ON_TAILNET'
#!/bin/sh
# palaia v3 — start the hub once its tailnet address is up (issue #614).
#
# Written by get-palaia.sh and run at boot by
# palaia-start-on-tailnet@<container>.service. The container publishes its
# port on this server's tailnet address only. If Docker starts it before
# Tailscale has that address, the start fails with "cannot assign requested
# address" and Docker does not retry. This waits until every address the
# container binds to exists, then repeats exactly that failed start. A running
# container, one stopped on purpose, and one that failed for another reason
# are left alone.
set -u
NAME="${1:-palaia}"
INTERVAL="${PALAIA_START_INTERVAL:-5}"

addresses_up() {
    for addr in $(docker inspect --format '{{range $p, $b := .HostConfig.PortBindings}}{{range $b}}{{.HostIp}} {{end}}{{end}}' "$NAME" 2>/dev/null); do
        case "$addr" in 0.0.0.0|127.*|*:*) continue ;; esac
        ip -4 -o addr show 2>/dev/null | grep -q " inet ${addr}/" || return 1
    done
    return 0
}

# The failed start can leave the container detached from its network (seen
# with Docker 29); a plain start would then run it without its published
# ports. Attach it again first.
reattach() {
    mode="$(docker inspect --format '{{.HostConfig.NetworkMode}}' "$NAME" 2>/dev/null)" || return 0
    case "$mode" in default) mode=bridge ;; ""|host|none|container:*) return 0 ;; esac
    docker inspect --format '{{json .NetworkSettings.Networks}}' "$NAME" 2>/dev/null | grep -q "\"${mode}\"" && return 0
    docker network connect "$mode" "$NAME" >/dev/null 2>&1 || true
}

while :; do
    state="$(docker inspect --format '{{.State.Running}}|{{.State.Error}}' "$NAME" 2>/dev/null)" || exit 0
    case "$state" in "true|"*) exit 0 ;; esac
    if addresses_up; then
        case "$state" in
            *"cannot assign requested address"*)
                reattach
                if docker start "$NAME" >/dev/null 2>&1; then
                    echo "started ${NAME}: its tailnet address is up"
                    exit 0
                fi
                ;;
            *) exit 0 ;;
        esac
    fi
    sleep "$INTERVAL"
done
PALAIA_START_ON_TAILNET
        $SUDO chmod 755 /opt/palaia/start-on-tailnet.sh
        printf '%s\n' '[Unit]' \
            'Description=Start palaia (%i) once its tailnet address is up' \
            'After=docker.service tailscaled.service' \
            'Wants=docker.service' \
            '' '[Service]' \
            'Type=simple' \
            'ExecStart=/bin/sh /opt/palaia/start-on-tailnet.sh %i' \
            '' '[Install]' \
            'WantedBy=multi-user.target' \
            | $SUDO tee /etc/systemd/system/palaia-start-on-tailnet@.service >/dev/null
        $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
        $SUDO systemctl enable "palaia-start-on-tailnet@${CONTAINER_NAME}.service" >/dev/null 2>&1 || true
    fi

    # The setup page is needed for a fresh join, and for cloud access too.
    if ! command -v python3 >/dev/null 2>&1; then
        log "installing python3 for the setup page ..."
        $SUDO apt-get install -y python3 >/dev/null 2>&1 || die "python3 is needed for the setup page. Install it, or pass PALAIA_TSKEY_FILE=... instead."
    fi
    $SUDO mkdir -p /opt/palaia
    setup_page_source | $SUDO tee /opt/palaia/setup-page.py >/dev/null
    $SUDO chmod 700 /opt/palaia/setup-page.py
    # python3 is here now: read Tailscale's Serve and Funnel entries, and stop
    # before any join or start when one of them holds palaia's port.
    TS_LOOK="$(ts_look </dev/null)"
    taken="$(port_users "$PORT" </dev/null)"
    [ -z "$taken" ] || port_taken "$PORT" "$taken"

    LOGIN_ARG=""
    [ -z "$LOGIN_SERVER" ] || LOGIN_ARG="--login-server=${LOGIN_SERVER}"
    # Cloud access points Tailscale Funnel at 127.0.0.1:CLOUD_PORT before the
    # hub runs. If another program already listens there (and it is not this
    # palaia's own container, on a re-install), Funnel would publish that
    # program instead — so cloud access is skipped.
    if [ "$CLOUD" != "0" ] && ! cloud_port_is_ours; then
        cloud_free="$(free_port_from $((CLOUD_PORT + 10)) "$PORT")"
        log "cloud access skipped: 127.0.0.1:${CLOUD_PORT} is used by another program, which palaia leaves running."
        log "  Run this again with PALAIA_CLOUD_PORT=${cloud_free:-<a free port>} before 'sh' to use another port."
        CLOUD=0
    fi
    CLOUD_ARG=""
    [ "$CLOUD" = "0" ] || CLOUD_ARG="--cloud-target=${CLOUD_TARGET}"

    if $SUDO tailscale ip -4 >/dev/null 2>&1; then
        log "already on a tailnet, skipping the join."
        note_kept_name
    elif [ -n "$KEYFILE" ]; then
        log "joining the tailnet with your auth key ..."
        ts_out="$(mktemp)"
        # shellcheck disable=SC2086
        if ! $SUDO tailscale up --auth-key="file:${KEYFILE}" --hostname="$HOSTNAME_TS" $LOGIN_ARG >"$ts_out" 2>&1; then
            explain_tailscale_failure "$ts_out"
            rm -f "$ts_out"
            exit 1
        fi
        rm -f "$ts_out"
    else
        # SPEC-605: no key — a one-time setup page in the browser joins the
        # tailnet (code-protected, closes itself afterwards).
        free_setup_port
        open_setup_rule
        log "starting the setup page (it closes itself once nothing has happened on it for 30 minutes) ..."
        # The code travels in the environment, never as a command argument.
        # stdin is detached: when this script arrives through `| sh`, its own
        # text is what stdin carries.
        export PALAIA_SETUP_CODE="${PALAIA_SETUP_CODE:-}"
        # Its "Done" screen names palaia's address, without a port when the
        # hub will be on port 80 too. The tailnet address does not exist yet,
        # so only a listener on every address can take port 80 now; the
        # installer checks again before it starts the hub.
        PAGE_PORT80=0
        if [ "$PORT" = "80" ] || port80_free ""; then
            PAGE_PORT80=1
        fi
        # The install runs as root (get-palaia.sh starts it so), so the page
        # gets the code from this environment directly.
        PAGE_STATUS=0
        # shellcheck disable=SC2086
        $SUDO python3 /opt/palaia/setup-page.py \
            --port "$PORT" --hub-port "$PORT" --port-80 "$PAGE_PORT80" --hostname "$HOSTNAME_TS" $LOGIN_ARG $CLOUD_ARG </dev/null || PAGE_STATUS=$?
        cleanup
        setup_page_ended "$PAGE_STATUS"
    fi
    cleanup
    BIND_ADDR="$($SUDO tailscale ip -4 2>/dev/null | head -n1)"
    [ -n "$BIND_ADDR" ] || die "joined Tailscale but no IPv4 tailnet address yet — not starting the hub on an empty address. Run this again in a moment."
    log "tailnet address: ${BIND_ADDR}"
    TS_LOOK="$(ts_look </dev/null)"

    # Cloud access: the setup page already asked, or a rerun keeps it as it
    # is; otherwise turn it on here (Tailscale may print a link to allow it
    # for your tailnet first).
    adopt_cloud_state
    note_cloud_left_on
    if [ "$CLOUD" != "0" ]; then
        if [ "${CLOUD_ASKED:-0}" != "1" ]; then
            log "setting up cloud access (only palaia's AI connection, over HTTPS) ..."
            log "  if a link appears below, open it and allow Funnel for your tailnet;"
            log "  waiting up to $(( ${PALAIA_CLOUD_WAIT:-600} / 60 )) minutes. PALAIA_CLOUD=0 skips this step."
        fi
        CHECK_ONLY=""
        [ "${CLOUD_ASKED:-0}" != "1" ] || CHECK_ONLY="--check-only"
        # shellcheck disable=SC2086
        cloud_out="$($SUDO python3 /opt/palaia/setup-page.py cloud --target "$CLOUD_TARGET" \
            --wait "${PALAIA_CLOUD_WAIT:-600}" $CHECK_ONLY </dev/null)" || cloud_out=""
        CLOUD_URL="$(printf '%s\n' "$cloud_out" | sed -n 's/^cloud_url=//p' | tail -n1)"
        cloud_note="$(printf '%s\n' "$cloud_out" | sed -n 's/^cloud_note=//p' | tail -n1)"
        if [ -n "$CLOUD_URL" ]; then
            log "cloud access: ${CLOUD_URL} (AI connection only; the dashboard stays private)"
            [ -z "$cloud_note" ] || log "  ${cloud_note}"
        else
            log "cloud access is off — palaia works on your private network. Run this again to retry."
        fi
    fi

    firewall_rules
fi

# --- Image ------------------------------------------------------------------
resolve_image </dev/null
[ -z "$IMAGE_MISSING" ] || die "$IMAGE_NOTE"
[ -z "$IMAGE_NOTE" ] || log "$IMAGE_NOTE"
log "pulling ${IMAGE} ..."
if ! $DOCKER pull "${IMAGE}"; then
    die "could not pull ${IMAGE}. Check the channel (PALAIA_CHANNEL) and your network."
fi
DIGEST="$($DOCKER image inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "${IMAGE}" 2>/dev/null | head -n1)"

# --- Start fresh (PALAIA_FRESH=1, issue #706) -------------------------------
# Only on the person's explicit yes, and only once the new image is here.
# palaia's data is backed up into a file only root can read and the file is
# checked; only then are palaia's own container and data volume deleted.
# Nothing else is touched: the server's Tailscale connection, palaia's
# address and its cloud address stay. The file restores the way palaia's
# backup guide describes under "Restore".
#
# The backup is palaia's own (`palaia backup`, run from the image just
# pulled), never one put together here, and nothing is deleted until it is
# known to hold all of palaia's data, undamaged:
#
# - palaia's container is stopped, or gone, before the first check, and is
#   still the same stopped one (or none) right before the deletion: what a
#   running palaia writes after the backup would be deleted with the data.
#   A `docker stop` that did not stop it ends the fresh start.
# - Whether it must be encrypted is decided before anything is written:
#   with a backup password set (SPEC-705), and also on a server whose palaia
#   stores credentials while its key file is gone, a plain copy would hand
#   anyone who gets the file every credential. Then the image must be one
#   whose backup encrypts, and reads what it encrypts with restore's reader
#   first (the inside of an encrypted file cannot be checked here without
#   the password); one that does not (an older version) never runs, so no
#   plain file is ever written, not even for a moment.
# - Every folder and file of the data must be readable for palaia's user: a
#   backup leaves out what it cannot read, and older images do so without
#   a word.
# - The finished file is read back to its very end by the reader
#   `palaia restore` unpacks with, before it changes anything: every gzip
#   and TAR checksum, every member as tarfile reads it held against the
#   TAR's layout, what restore would refuse to unpack, and the TAR's end;
#   or the encrypted zip's checksums.
#
# The checks are FRESH_CHECK_PY, run with the image's own Python as
# `python3 -I -c "$FRESH_CHECK_PY" <command> <path>`. It is the hub's
# palaia_hub/backup_check.py, copied here word for word (a test keeps them
# equal), because the image just pulled may be older than this installer.
FRESH_BACKUP_DIR="/var/backups/palaia"
FRESH_CHECK_PY='"""Checks of a palaia backup archive, and of the data one is made from, with
nothing but the Python standard library.

Two places use these checks and must agree on them:

* ``palaia restore`` (:mod:`palaia_hub.restore`) passes every byte it
  unpacks through :class:`TarCheck`, and moves nothing into the target
  folder unless the whole archive passed.
* The installer (``v3/deploy/get-palaia.sh``, ``PALAIA_FRESH=1``) runs this
  very file with the Python of the image it pulled, before it deletes any of
  the data of palaia::

      python3 -I -c "$FRESH_CHECK_PY" COMMAND [PATH]

  That image may be older than the installer, so the installer carries this
  file as text and a test keeps the two identical. Therefore this file holds
  no single quote character (the installer keeps it in single quotes) and
  imports nothing outside the standard library.

The commands, each exiting 0 only when all is well:

``duty HOME``
    Prints ``sealed`` when every archive of HOME must be encrypted and the
    backup key is there, ``no-key`` when one must be encrypted but the key
    file is missing (no archive may be written then), else ``plain``.
``writer``
    Whether the palaia in this Python writes encrypted archives (SPEC-705)
    and reads each one with :func:`read_archive` before encrypting it.
``readable HOME``
    Whether every folder and file under HOME can be read by whoever runs
    this; a backup would otherwise leave out what it cannot read.
``plain FILE`` / ``sealed FILE``
    Whether FILE is a complete, undamaged archive of that kind.

**One reader.** :func:`read_archive` is the only code that reads the
``tar.gz`` of a backup: ``palaia restore`` runs it to unpack, the installer
runs it (through ``plain``) before it releases the data for deletion, and
the backup itself runs it on every archive it writes, before the archive is
encrypted (:mod:`palaia_hub.backup`). An archive one of them accepts, the
others accept too.

Why a check of its own: Python ``tarfile`` ends an archive, without an
error, at the first header after the first member that is damaged, cut off
or empty (a wrong checksum, but also a number field such as the owner that
is not a number), and it stops reading at the end marker, so the gzip
checksum behind it is never read. GNU tar reports all of these.
:class:`TarCheck` reads the archive block by block to its required end:
every header checksum, every size, the two zero blocks that end an archive
and only zeros after them; the gzip layer is read to its very end, which
checks its CRC and length. :func:`read_archive` then holds what tarfile
read against what :class:`TarCheck` read, member by member: where each one
starts and how much data it has. A member tarfile stopped before, or read
differently, refuses the archive.
"""

from __future__ import annotations

import gzip
import os
import sqlite3
import sys
import tarfile
import weakref
import zipfile
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import IO, Protocol

#: Kept equal to :mod:`palaia_hub.backup_crypto` and the stores by a test.
KEY_FILE_NAME = "backup-key.json"
KEY_MEMBER = "key.age"
PAYLOAD_MEMBER = "backup.tar.gz.age"
CREDENTIALS_DB_NAME = "credentials.sqlite3"
CREDENTIALS_TABLE = "credentials"
SECRETS_DB_NAME = "secrets.sqlite3"
SECRETS_KEY_NAME = "secrets.key"
CREDENTIAL_VALUES_TABLE = "credential_values"
UPSTREAM_OAUTH_TABLE = "upstream_oauth"

#: The start of the name of every private folder ``palaia restore`` makes in
#: the folder it restores into (:mod:`palaia_hub.restore` uses this one).
#: One that an earlier restore left there can hold the hub files from before
#: that restore, credential stores and their key included.
RESTORE_FOLDER_PREFIX = ".palaia-restore-"
#: The lock file earlier builds of a restore held in that folder: no backup
#: holds it.
RESTORE_LOCK_NAME = ".palaia-restore.lock"
#: The files that, in a folder an earlier restore kept, oblige every archive
#: to be encrypted whatever they hold: the secret store (any secret, a
#: Telegram bot token too), the key that opens it, and the backup key of a
#: hub that had a backup password. The hub home itself is held to its
#: credential rows only (:func:`credential_holders`).
KEPT_SECRET_FILES = (SECRETS_DB_NAME, SECRETS_KEY_NAME, KEY_FILE_NAME)

AGE_HEADER = b"age-encryption.org/v1\n"

BLOCK = 512
_CHUNK = 1 << 16

#: The member types whose data follows their header, as tarfile and GNU tar
#: read them: regular files (and the contiguous ones, read as regular).
_DATA_TYPES = frozenset(b"0\x007")
#: Headers that describe the member after them: a pax header, a pax global
#: header, a GNU long name and a GNU long link name. Their data is read.
_META_TYPES = frozenset(b"xgLK")
#: Members without data: hard link, symlink, character and block device,
#: folder, FIFO.
_PLAIN_TYPES = frozenset(b"123456")
#: The most a header for the next member may carry; palaia writes a few
#: hundred bytes. A bound, so a damaged size cannot exhaust memory.
_META_LIMIT = 16 << 20


class ArchiveDamaged(Exception):  # noqa: N818 - reads as a sentence in a message
    """The archive is not complete or not undamaged. A plain sentence."""


def _number(field: bytes, what: str, offset: int) -> int:
    """A header number field, read the way tarfile and GNU tar read it:
    octal digits ended by NUL or space, or base-256 when the first byte has
    its top bit set."""
    if field[0] in (0o200, 0o377):
        value = 0
        for byte in field[1:]:
            value = value * 256 + byte
        if field[0] == 0o377:
            value = -(256 ** (len(field) - 1) - value)
        return value
    text = field.split(b"\x00", 1)[0].strip()
    if not text:
        return 0
    if any(byte not in b"01234567" for byte in text):
        raise ArchiveDamaged(f"the tar header at byte {offset} has a damaged {what} field")
    return int(text, 8)


def _checksum_ok(header: bytes, offset: int) -> bool:
    stored = _number(header[148:156], "checksum", offset)
    rest = header[:148] + b" " * 8 + header[156:]
    unsigned = sum(rest)
    signed = sum(byte - 256 if byte > 127 else byte for byte in rest)
    return stored in (unsigned, signed)


def _pax_size(data: bytes, offset: int) -> int | None:
    """The ``size`` a pax header sets for the next member, if any; every
    record must be whole and well formed."""
    size = None
    position = 0
    while position < len(data):
        space = data.find(b" ", position)
        if space < 0 or not data[position:space].isdigit():
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        length = int(data[position:space])
        record = data[position : position + length]
        if length <= space - position or len(record) != length or not record.endswith(b"\n"):
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        keyword, equals, value = record[space - position + 1 : -1].partition(b"=")
        if not equals or not keyword:
            raise ArchiveDamaged(f"the pax header at byte {offset} is damaged")
        if keyword == b"size":
            if not value.isdigit():
                raise ArchiveDamaged(f"the pax header at byte {offset} has a damaged size")
            size = int(value)
        position += length
    return size


class TarCheck:
    """Reads a tar stream block by block and raises :class:`ArchiveDamaged`
    at the first thing that is not right. Feed it every byte of the
    uncompressed archive, in order, then call :meth:`finish`."""

    def __init__(self) -> None:
        self._pending = bytearray()
        self._offset = 0
        self._skip = 0
        self._meta: bytearray | None = None
        self._meta_type = 0
        self._meta_size = 0
        self._meta_at = 0
        self._next_size: int | None = None
        self._describes_next = False
        self._ended_at: int | None = None
        self._zeros_after = 0
        self._starts_at: int | None = None
        self.members = 0
        #: Every member as (where its first header starts, its data size),
        #: the way tarfile reports them as ``offset`` and ``size``.
        self.layout: list[tuple[int, int]] = []

    def feed(self, data: bytes) -> None:
        if self._ended_at is not None:
            self._after_end(data)
            return
        self._pending.extend(data)
        while True:
            if self._skip:
                take = min(self._skip, len(self._pending))
                if not take:
                    return
                if self._meta is not None and len(self._meta) < self._meta_size:
                    want = self._meta_size - len(self._meta)
                    self._meta.extend(self._pending[: min(take, want)])
                del self._pending[:take]
                self._offset += take
                self._skip -= take
                if not self._skip and self._meta is not None:
                    self._end_meta()
                continue
            if len(self._pending) < BLOCK:
                return
            header = bytes(self._pending[:BLOCK])
            del self._pending[:BLOCK]
            at = self._offset
            self._offset += BLOCK
            if not any(header):
                if self._describes_next:
                    raise ArchiveDamaged(
                        f"the archive ends at byte {at} right after a header for a next member"
                    )
                self._ended_at = at
                rest = bytes(self._pending)
                self._pending.clear()
                self._after_end(rest)
                return
            self._header(header, at)

    def _header(self, header: bytes, at: int) -> None:
        if not _checksum_ok(header, at):
            raise ArchiveDamaged(f"the tar header at byte {at} is damaged (its checksum is wrong)")
        size = _number(header[124:136], "size", at)
        if size < 0:
            raise ArchiveDamaged(f"the tar header at byte {at} has a damaged size field")
        kind = header[156]
        if kind in _META_TYPES:
            if size > _META_LIMIT:
                raise ArchiveDamaged(f"the tar header at byte {at} is damaged (a header too long)")
            if kind != ord("g") and self._starts_at is None:
                self._starts_at = at
            self._meta = bytearray()
            self._meta_type = kind
            self._meta_size = size
            self._meta_at = at
            self._describes_next = kind != ord("g")
            self._skip = -(-size // BLOCK) * BLOCK
            if not self._skip:
                self._end_meta()
            return
        if kind in _DATA_TYPES:
            if self._next_size is not None:
                size = self._next_size
            self._skip = -(-size // BLOCK) * BLOCK
        elif kind in _PLAIN_TYPES:
            if size or self._next_size:
                raise ArchiveDamaged(
                    f"the tar header at byte {at} gives data to a member that has none"
                )
        else:
            raise ArchiveDamaged(
                f"the tar header at byte {at} is damaged (an unknown member type {chr(kind)!r})"
            )
        self.layout.append((at if self._starts_at is None else self._starts_at, size))
        self._starts_at = None
        self._next_size = None
        self._describes_next = False
        self.members += 1

    def _end_meta(self) -> None:
        data = bytes(self._meta or b"")
        self._meta = None
        if self._meta_type == ord("x"):
            size = _pax_size(data, self._meta_at)
            if size is not None:
                self._next_size = size
        elif self._meta_type == ord("g"):
            _pax_size(data, self._meta_at)

    def _after_end(self, data: bytes) -> None:
        if any(data):
            raise ArchiveDamaged(
                f"the archive holds data after its end marker at byte {self._ended_at}"
            )
        self._zeros_after += len(data)

    def finish(self) -> int:
        """How many members the archive holds; raises unless it reached its
        required end: a zero block, a second one, and only zeros after."""
        if self._ended_at is None:
            raise ArchiveDamaged(
                f"the archive is cut off: it ends at byte {self._offset + len(self._pending)} "
                "without its end marker"
            )
        if self._zeros_after < BLOCK:
            raise ArchiveDamaged("the archive is cut off: its end marker is not complete")
        return self.members


class Readable(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...


class CheckedReader:
    """A file object that hands every byte it reads to a :class:`TarCheck`,
    for a reader (tarfile) that would not look at every byte itself."""

    def __init__(self, source: Readable, check: TarCheck) -> None:
        self._source = source
        self._check = check

    def read(self, size: int = -1) -> bytes:
        data = self._source.read(size)
        self._check.feed(data)
        return data


#: Every error the gzip layer raises for a damaged or cut off stream.
GZIP_ERRORS = (OSError, EOFError, zlib.error)

#: What :func:`read_archive` does with each member tarfile read: unpack it
#: (``palaia restore``) or only check it (:func:`check_member`).
Extract = Callable[[tarfile.TarFile, tarfile.TarInfo], None]

#: Where :func:`check_member` pretends to unpack: never created or written.
_NOWHERE = "/nonexistent/palaia-restore-check"


#: The kind of each path the members read so far unpack, per archive
#: (``True`` for a folder), for the check below.
_KINDS: weakref.WeakKeyDictionary[tarfile.TarFile, dict[str, bool]] = weakref.WeakKeyDictionary()


def check_member(tar: tarfile.TarFile, member: tarfile.TarInfo) -> None:
    """Refuse a member ``palaia restore`` would refuse to unpack, without
    unpacking it: what the ``data`` filter refuses (an absolute path, a path
    or a link out of the folder, a device file), a hard link to a member
    that is not before it, and a member that cannot be unpacked where the
    members before it put something else: below a file, or a file where a
    folder is or the other way round (#982)."""
    data_filter = getattr(tarfile, "data_filter", None)
    if data_filter is None:
        raise ArchiveDamaged("this Python cannot check what an archive would unpack")
    try:
        data_filter(member, _NOWHERE)
    except tarfile.FilterError as exc:
        raise ArchiveDamaged(f"the archive holds a member that is not restored ({exc})") from exc
    kinds = _KINDS.setdefault(tar, {})
    name = os.path.normpath(member.name)
    parts = name.split("/")
    for depth in range(1, len(parts)):
        above = "/".join(parts[:depth])
        if kinds.get(above) is False:
            raise ArchiveDamaged(
                f"the archive holds {member.name} below {above}, which it holds as a file"
            )
        # Unpacking the member makes every folder above it (#1049): a file
        # of that name after it can no longer be unpacked.
        kinds.setdefault(above, True)
    earlier = kinds.get(name)
    if earlier is not None and earlier != member.isdir():
        raise ArchiveDamaged(f"the archive holds {member.name} as a file and as a folder")
    kinds[name] = member.isdir()
    if member.islnk():
        target = os.path.normpath(member.linkname)
        members = tar.members  # type: ignore[attr-defined]  # every member read so far
        earlier = members[: members.index(member)]
        if not any(os.path.normpath(m.name) == target and m.isreg() for m in earlier):
            raise ArchiveDamaged(
                f"the archive links {member.name} to {member.linkname}, which is not before it"
            )


def read_archive(raw: Readable, extract: Extract = check_member) -> int:
    """Read the ``tar.gz`` stream ``raw`` to its very end, with tarfile, and
    hand every member to ``extract``; how many members it holds.

    Every byte tarfile reads passes through :class:`TarCheck`; the gzip
    layer is read to its end (CRC, length), and what tarfile read is held
    against what :class:`TarCheck` read, member by member. Raises
    :class:`ArchiveDamaged` for any damage; what ``extract`` raises (a full
    disk while unpacking, say) comes out as it is.
    """
    check = TarCheck()
    read: list[tuple[int, int]] = []
    try:
        with gzip.GzipFile(fileobj=raw, mode="rb") as unzipped:  # type: ignore[call-overload]
            checked = CheckedReader(unzipped, check)
            tar = tarfile.open(  # type: ignore[call-overload]  # noqa: SIM115 - closed below
                fileobj=checked, mode="r|", encoding="utf-8", errors="surrogateescape"
            )
            try:
                while (member := tar.next()) is not None:
                    read.append((member.offset, member.size))
                    extract(tar, member)
            finally:
                tar.close()
            while checked.read(_CHUNK):
                pass
    except tarfile.TarError as exc:
        raise ArchiveDamaged(f"the archive is damaged ({exc})") from exc
    except ArchiveDamaged:
        raise
    except GZIP_ERRORS as exc:
        if isinstance(exc, OSError) and exc.errno is not None:
            raise
        raise ArchiveDamaged(f"the compressed archive is damaged or cut off ({exc})") from exc
    held = check.finish()
    if read != check.layout:
        raise ArchiveDamaged(
            f"the archive holds {held} members, but only {len(read)} could be read"
            if len(read) != held
            else "the archive reads differently than it is laid out"
        )
    return held


def check_plain_stream(raw: IO[bytes]) -> int:
    """Whether the ``tar.gz`` stream ``raw`` restores: :func:`read_archive`,
    every member checked and none unpacked. How many members it holds."""
    return read_archive(raw)


def check_plain_archive(path: Path) -> int:
    with path.open("rb") as raw:
        return check_plain_stream(raw)


def check_sealed_archive(path: Path) -> None:
    """The encrypted archive (SPEC-705): a zip holding the encrypted key and
    the encrypted payload, every member read back against its CRC. The
    payload itself opens only with the password; age checks it then."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if not {KEY_MEMBER, PAYLOAD_MEMBER} <= names:
                raise ArchiveDamaged("this is not an encrypted palaia backup")
            bad = archive.testzip()
            if bad is not None:
                raise ArchiveDamaged(f"the member {bad} of the archive is damaged")
            for member in (KEY_MEMBER, PAYLOAD_MEMBER):
                with archive.open(member) as handle:
                    if handle.read(len(AGE_HEADER)) != AGE_HEADER:
                        raise ArchiveDamaged(f"the member {member} is not encrypted")
    except (zipfile.BadZipFile, *GZIP_ERRORS) as exc:
        raise ArchiveDamaged(f"the archive is damaged or cut off ({exc})") from exc


def _holds_rows(path: Path, table: str) -> bool:
    """Whether ``table`` in the database ``path`` holds a row. A table that
    does not exist holds none; anything else that cannot be read counts as
    holding one, so a damaged file never lets a plain archive through."""
    if not path.exists():
        return False
    try:
        # Not read only: a WAL database whose -shm is gone cannot be opened
        # read only, and would then count as holding a row on every hub.
        conn = sqlite3.connect(path)
        try:
            return conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None  # noqa: S608 - fixed names
        finally:
            conn.close()
    except sqlite3.OperationalError as exc:
        return "no such table" not in str(exc)
    except sqlite3.Error:
        return True


def _stores_credentials(folder: Path) -> bool:
    return (
        _holds_rows(folder / SECRETS_DB_NAME, CREDENTIAL_VALUES_TABLE)
        or _holds_rows(folder / SECRETS_DB_NAME, UPSTREAM_OAUTH_TABLE)
        or _holds_rows(folder / CREDENTIALS_DB_NAME, CREDENTIALS_TABLE)
    )


def _keeps_secrets(folder: Path) -> bool:
    """Whether a folder an earlier restore kept holds a secret store, its
    key or a backup key (:data:`KEPT_SECRET_FILES`), or a credential."""
    return any(os.path.lexists(folder / name) for name in KEPT_SECRET_FILES) or _stores_credentials(
        folder
    )


def credential_holders(home: Path) -> list[Path]:
    """The folders that put a credential into an archive of ``home``:
    ``home`` itself when it stores one, and every folder an earlier restore
    left in it (:data:`RESTORE_FOLDER_PREFIX`) that holds a secret store, its
    key, a backup key or a credential (:func:`_keeps_secrets`): such a
    folder is a whole hub home from before that restore, maybe one that had
    a backup password. A restore moves aside everything in its target, the
    folders an earlier one left included, so these are looked for inside
    each other too. A folder that cannot be listed counts as holding one."""
    holders = [home] if _stores_credentials(home) else []
    pending = [home]
    while pending:
        parent = pending.pop(0)
        try:
            children = sorted(parent.iterdir()) if parent.is_dir() else []
        except OSError:
            if parent not in holders:
                holders.append(parent)
            continue
        for child in children:
            if (
                child.name.startswith(RESTORE_FOLDER_PREFIX)
                and not child.is_symlink()
                and child.is_dir()
            ):
                if _keeps_secrets(child):
                    holders.append(child)
                pending.append(child)
    return holders


def credentials_stored(home: Path) -> bool:
    """Whether an archive of the hub at ``home`` would carry a credential:
    its shape in the credential store or its value in the secret store
    (SPEC-705), or a sign-in to an outside server with its tokens or client
    secret (SPEC-706), in the hub itself or in a folder an earlier restore
    left in it (:func:`credential_holders`). Once one exists every archive
    must be encrypted, key file or not."""
    return bool(credential_holders(home))


def encryption_duty(home: Path) -> str:
    """``sealed``, ``no-key`` or ``plain``: see the module docstring."""
    if (home / KEY_FILE_NAME).exists():
        return "sealed"
    if credentials_stored(home):
        return "no-key"
    return "plain"


def writer_encrypts() -> bool:
    """Whether the palaia installed next to this Python writes an encrypted
    archive whenever a backup password is set (SPEC-705), and reads the
    inside of each with :func:`read_archive` before it encrypts it: nobody
    can check that inside later without the password."""
    try:
        from palaia_hub import backup, backup_crypto  # noqa: PLC0415 - only in the image
    except ImportError:
        return False
    return (
        hasattr(backup, "ArchivePlan")
        and hasattr(backup_crypto, "write_sealed_archive")
        and getattr(backup, "ARCHIVE_READ_BACK", False) is True
    )


#: What a backup leaves out, relative to the home: the downloaded models
#: and the search index of each memory (``palaia_hub.backup`` holds the same, a
#: test keeps them equal). A folder of them is never looked into (#963).
LEFT_OUT_FOLDERS = ("models/fastembed", "models/huggingface")
LEFT_OUT_INDEX = ".palaia/index.sqlite3"


def _left_out(rel: str) -> bool:
    if any(rel == f or rel.startswith(f + "/") for f in LEFT_OUT_FOLDERS):
        return True
    for suffix in ("", "-wal", "-shm", "-journal"):
        if rel.endswith(LEFT_OUT_INDEX + suffix):
            return True
    return False


def unreadable(home: Path) -> Iterator[str]:
    """Every folder under ``home`` that cannot be listed and every file that
    cannot be opened for reading, but for what a backup leaves out anyway.
    Symlinks are not followed, as the backup never follows or stores them."""
    errors: list[OSError] = []
    for dirpath, dirnames, filenames in os.walk(home, onerror=errors.append, followlinks=False):
        dirnames[:] = [
            d for d in dirnames if not _left_out(os.path.relpath(os.path.join(dirpath, d), home))
        ]
        while errors:
            error = errors.pop(0)
            yield f"{error.filename}: {error.strerror}"
        for name in filenames:
            path = os.path.join(dirpath, name)
            if _left_out(os.path.relpath(path, home)):
                continue
            try:
                if os.path.islink(path):
                    continue
                flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0)
                os.close(os.open(path, flags))
            except OSError as exc:
                yield f"{path}: {exc.strerror}"
    while errors:
        error = errors.pop(0)
        yield f"{error.filename}: {error.strerror}"


def main(argv: list[str]) -> int:
    os.umask(0o077)
    command, args = (argv[0], argv[1:]) if argv else ("", [])
    try:
        if command == "duty" and len(args) == 1:
            print(encryption_duty(Path(args[0])))
        elif command == "writer" and not args:
            if not writer_encrypts():
                print("this palaia cannot write an encrypted backup", file=sys.stderr)
                return 1
        elif command == "readable" and len(args) == 1:
            problems = list(unreadable(Path(args[0])))
            if problems:
                print("\n".join(problems), file=sys.stderr)
                return 1
        elif command == "plain" and len(args) == 1:
            check_plain_archive(Path(args[0]))
        elif command == "sealed" and len(args) == 1:
            check_sealed_archive(Path(args[0]))
        else:
            print("usage: duty HOME | writer | readable HOME | plain FILE | sealed FILE")
            return 2
    except ArchiveDamaged as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"{exc.filename}: {exc.strerror}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'
# FRESH_CHECK_PY with the image's Python as the owner of palaia's data, with
# no network and no privileges. $1 is the `-v` mount, the rest its command.
fresh_check() {
    mount="$1"
    shift
    $DOCKER run --rm --network none --cap-drop ALL \
        --security-opt no-new-privileges:true --user "$owner" \
        --entrypoint python3 -v "$mount" \
        "${IMAGE}" -I -c "$FRESH_CHECK_PY" "$@"
}
# What palaia's own container is doing: its status and when it last
# started, or "absent" when there is none (its data volume can outlive it).
# Fails when Docker cannot say.
fresh_hub_state() {
    if state="$($DOCKER inspect --format '{{.State.Status}} {{.State.StartedAt}}' "${CONTAINER_NAME}" 2>/dev/null)"; then
        echo "$state"
        return 0
    fi
    names="$($DOCKER ps -a --format '{{.Names}}' 2>/dev/null)" || return 1
    if printf '%s\n' "$names" | grep -Fqx "${CONTAINER_NAME}"; then
        return 1
    fi
    echo absent
}
# Puts palaia back as it was and stops: nothing was deleted.
fresh_stop() {
    fresh_unstage
    fresh_restart
    die "$1"
}
# Puts the checked backup $1 into FRESH_BACKUP_DIR under its name $2, or the
# first free name with -2, -3, ... before its suffix, and prints where it
# went. A hard link: it never replaces a file that is there, such as an
# earlier backup from the same second (#984).
fresh_publish() {
    suffix=""
    case "$2" in
        *.tar.gz) suffix=".tar.gz" ;;
        *.zip) suffix=".zip" ;;
    esac
    stem="${2%"$suffix"}"
    n=1
    while [ "$n" -le 100 ]; do
        candidate="${FRESH_BACKUP_DIR}/${stem}${suffix}"
        [ "$n" = 1 ] || candidate="${FRESH_BACKUP_DIR}/${stem}-${n}${suffix}"
        if $SUDO ln "$1" "$candidate" 2>/dev/null; then
            echo "$candidate"
            return 0
        fi
        $SUDO test -e "$candidate" || return 1
        n=$((n + 1))
    done
    return 1
}
# Removes the `.writing-*` folders an earlier fresh start left in
# FRESH_BACKUP_DIR when its process ended midway (killed, a power cut): one
# never holds a finished backup, those are published under their own name.
fresh_sweep() {
    $SUDO test -d "${FRESH_BACKUP_DIR:-/nonexistent}" || return 0
    $SUDO find "$FRESH_BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '.writing-*' \
        -exec rm -rf {} + 2>/dev/null || true
}
start_fresh() {
    fresh_sweep
    data="$(palaia_data)"
    if [ -z "$data" ]; then
        log "PALAIA_FRESH=1: there is no palaia data on this server; installing as new."
        return 0
    fi
    source_dir="$($DOCKER volume inspect --format '{{.Mountpoint}}' "$data" 2>/dev/null)" || source_dir=""
    [ -n "$source_dir" ] || die "could not find where the volume '${data}' keeps its files; nothing was changed."
    # palaia's backup runs as the owner of the data, as the hub does.
    owner="$($SUDO stat -c '%u:%g' "$source_dir" 2>/dev/null)" || owner=""
    [ -n "$owner" ] || die "could not read who owns palaia's data '${data}'; nothing was changed."
    log "PALAIA_FRESH=1: stopping palaia and backing up its data '${data}' into ${FRESH_BACKUP_DIR} ..."
    # A palaia that runs now runs again on every way out before the handover
    # (#985): set before the stop, so a signal during it is covered too. One
    # known to be stopped, or absent, stays so.
    before_state="$(fresh_hub_state)" || before_state=""
    case "$before_state" in
        absent|exited\ *|created\ *|dead\ *) ;;
        *) FRESH_RESTART=1 ;;
    esac
    # palaia must not run while its data is checked and backed up: what it
    # writes after the backup would be deleted with the data. So the
    # container must be stopped, or not be there at all, before the first
    # check, whatever `docker stop` said.
    stop_error="$($DOCKER stop "${CONTAINER_NAME}" 2>&1 >/dev/null)" || true
    hub_state="$(fresh_hub_state)" || hub_state=""
    case "$hub_state" in
        absent|exited\ *|created\ *|dead\ *) ;;
        *)
            stop_error="$(printf '%s\n' "$stop_error" | head -n 1)"
            fresh_stop "palaia's container '${CONTAINER_NAME}' did not stop (${stop_error:-Docker says: ${hub_state:-nothing}}), so its data could still change while it is backed up; nothing was backed up or deleted, palaia runs on. Run this again; if it happens again, see why with: docker ps -a; docker logs ${CONTAINER_NAME}" ;;
    esac
    # The very container that was checked is the one deleted at the end, by
    # its id (#983).
    hub_id=""
    if [ "$hub_state" != absent ]; then
        hub_id="$($DOCKER inspect --format '{{.Id}}' "${CONTAINER_NAME}" 2>/dev/null)" || hub_id=""
        [ -n "$hub_id" ] || fresh_stop "could not read which container palaia's is; nothing was backed up or deleted, palaia runs on. Run this again."
    fi
    duty="$(fresh_check "${data}:/data" duty /data)" || duty=""
    case "$duty" in
        plain|sealed) ;;
        no-key) fresh_stop "palaia stores credentials or sign-ins to outside servers on this server, but its backup key file is missing, so a backup would carry them unencrypted; nothing was deleted, palaia runs on. Set a backup password in palaia's dashboard (Settings › Backups), then run this again." ;;
        *) fresh_stop "could not read whether palaia's backups must be encrypted; nothing was deleted, palaia runs on. Run this again; if it happens again, start without PALAIA_FRESH." ;;
    esac
    if [ "$duty" = "sealed" ] && ! fresh_check "${data}:/data" writer >/dev/null 2>&1; then
        fresh_stop "a backup password is set, so the backup must be encrypted, and the palaia version in ${IMAGE} cannot write an encrypted backup it has checked; nothing was written or deleted, palaia runs on. Install a newer version (PALAIA_CHANNEL=beta), then run this again."
    fi
    if ! problem="$(fresh_check "${data}:/data" readable /data 2>&1 >/dev/null)"; then
        problem="$(printf '%s\n' "$problem" | head -n 1)"
        fresh_stop "palaia's own user cannot read part of its data (${problem}), so a backup would leave it out; nothing was deleted, palaia runs on. Fix: sudo chown -R ${owner} ${source_dir} && sudo chmod -R u+rwX ${source_dir} — then run this again."
    fi
    $SUDO mkdir -p "$FRESH_BACKUP_DIR" && $SUDO chmod 700 "$FRESH_BACKUP_DIR" \
        || fresh_stop "could not make the backup folder ${FRESH_BACKUP_DIR}; nothing was backed up or deleted, palaia runs on. The disk may be full: make room on it, then run this again."
    # palaia writes into a folder of its own inside the root-only one; the
    # finished file is then made root's and moved next to it.
    FRESH_STAGING="$($SUDO mktemp -d "${FRESH_BACKUP_DIR}/.writing-XXXXXX")" || FRESH_STAGING=""
    backup=""
    if [ -n "$FRESH_STAGING" ] && $SUDO chown "$owner" "$FRESH_STAGING" \
        && $DOCKER run --rm --network none --cap-drop ALL \
            --security-opt no-new-privileges:true --user "$owner" \
            --entrypoint palaia -v "${data}:/data" -v "${FRESH_STAGING}:/backup" \
            "${IMAGE}" backup --out /backup >/dev/null; then
        name="$($SUDO ls "$FRESH_STAGING")" || name=""
        kind=""
        case "$name" in
            palaia-backup-*.zip) kind="sealed" ;;
            palaia-backup-*.tar.gz) [ "$duty" = "sealed" ] || kind="plain" ;;
        esac
        # The backup, its folder and the folder above are on the disk
        # before anything is deleted (issue #861): a check that reads it
        # back passes while none of it may have reached the disk yet, and a
        # power cut right after the deletion could then bring it back
        # empty. A sync that fails stops here like a failed backup.
        # Published under a free name, never over an earlier backup; on any
        # failure only what this run published is removed (#984).
        published=""
        if [ -n "$kind" ] \
            && fresh_check "${FRESH_STAGING}:/backup:ro" "$kind" "/backup/${name}" >/dev/null \
            && $SUDO chown 0:0 "${FRESH_STAGING}/${name}" \
            && $SUDO chmod 600 "${FRESH_STAGING}/${name}" \
            && published="$(fresh_publish "${FRESH_STAGING}/${name}" "$name")" \
            && $SUDO sync "$published" "$FRESH_BACKUP_DIR" "$(dirname "$FRESH_BACKUP_DIR")"; then
            backup="$published"
        elif [ -n "$published" ]; then
            $SUDO rm -f "$published"
        fi
    fi
    if [ -z "$backup" ]; then
        if [ "$duty" = "sealed" ]; then
            fresh_stop "the backup did not work, so nothing was deleted; palaia runs on with its data. A backup password is set, so the backup must be encrypted, and this palaia could not write an encrypted one. The disk may also be full: make room on it, then run this again."
        fi
        fresh_stop "the backup did not work, so nothing was deleted; palaia runs on with its data. The disk may be full: make room on it, then run this again."
    fi
    # Still the same stopped container (or none) as before the first check:
    # one started meanwhile may have changed the data after the backup.
    now_state="$(fresh_hub_state)" || now_state=""
    if [ "$now_state" != "$hub_state" ]; then
        $SUDO rm -f "$backup"
        fresh_stop "palaia's container '${CONTAINER_NAME}' was started again while its data was backed up, so the backup may lack what it wrote since; nothing was deleted, palaia runs on with its data. Run this again."
    fi
    fresh_unstage
    # By the id checked above and without force: a container started again
    # since the last look is refused, and then nothing is deleted (#983).
    if [ -n "$hub_id" ] && ! rm_error="$($DOCKER rm "$hub_id" 2>&1 >/dev/null)"; then
        $SUDO rm -f "$backup"
        rm_error="$(printf '%s\n' "$rm_error" | head -n 1)"
        fresh_stop "palaia's container '${CONTAINER_NAME}' was started again before its data could be deleted (${rm_error:-Docker refused}), so the backup may lack what it wrote since; nothing was deleted, palaia runs on with its data. Run this again."
    fi
    # Handed over: the container is gone, only its data is left to delete.
    FRESH_RESTART=0
    $DOCKER volume rm "$data" >/dev/null || die "palaia's data '${data}' could not be deleted (does another container use it?). The backup is ${backup}; run this again without PALAIA_FRESH to start palaia with its data."
    VOLUME="$data"
    if [ "$kind" = "sealed" ]; then
        log "  backed up to ${backup}, encrypted with your backup password; then deleted palaia's container and its data '${data}'; palaia starts new."
    else
        log "  backed up to ${backup}, then deleted palaia's container and its data '${data}'; palaia starts new."
    fi
}
[ "${PALAIA_FRESH:-0}" != "1" ] || start_fresh

# --- The helper for the AI tools on this server (SPEC-701) --------------------
# palaia can use an AI command-line tool the person has on this server (Claude
# Code, Codex, Antigravity, Grok), signed in with their own subscription. The
# hub's container cannot see or start programs on the server, so a small helper
# does that for it: a systemd service started by a Unix socket in TOOLS_DIR,
# which the container gets mounted read-only. No TCP port; only the hub's uid
# may connect. The helper and its units come out of the image just pulled, so
# they always match the hub. PALAIA_NO_AI_TOOLS=1 skips it (and removes one an
# earlier run installed); palaia then uses an API key, as compose and app-store
# installs do.
#
# The helper runs as the person who ran the install command (when that is not
# root: PALAIA_INSTALLED_BY, set by get-palaia.sh), because their tools and
# sign-ins live in their home; otherwise as the system user palaia-tools, with
# its own home TOOLS_HOME. Never as root.
TOOLS_DIR="/var/lib/palaia-tools"
TOOLS_HOME="${TOOLS_DIR}/home"
TOOLS_SYSTEM_USER="palaia-tools"
TOOLS_HELPER_FILE="/usr/local/lib/palaia/palaia-tools-helper.py"
TOOLS_UNIT_DIR="/etc/systemd/system"
TOOLS_IMAGE_DIR="/usr/share/palaia/tools-helper"
TOOLS_PYTHON="/usr/bin/python3"
TOOLS_SYSTEMD_RUN="/run/systemd/system"
# Where the helper finds a tool besides its user's ~/.local/bin and
# ~/.grok/bin (helper.py, search_dirs).
TOOLS_SYSTEM_DIRS="/usr/local/bin /usr/bin /bin"
# The note a move of the helper to palaia-tools leaves for the dashboard
# (issue #826): which account it ran as, and which tools that account had.
TOOLS_MOVED_NOTE="${TOOLS_DIR}/moved"
# Seconds each tool's installer may take when a move installs it again.
TOOLS_MOVE_LIMIT=300
# Set by a move on this run, for its end (report_tools_move).
TOOLS_MOVED_FROM=""
TOOLS_MOVED=""
TOOLS_MOVED_MISSING=""
# The container's part (run_hub): the socket folder, and the hub's address
# from this server, which every bind case publishes (LOOPBACK_PUBLISH on the
# tailnet, the 0.0.0.0 publish without it). Empty while no helper runs.
TOOLS_HELPER_ARGS=""

# The user the helper runs as. $1 is who ran the install command.
tools_helper_user() {
    name="${1:-}"
    if ! plain_user_name "$name"; then
        echo "$TOOLS_SYSTEM_USER"
        return 0
    fi
    entry="$(getent passwd "$name" 2>/dev/null)" || entry=""
    found="$(printf '%s\n' "$entry" | cut -d: -f1)"
    uid="$(printf '%s\n' "$entry" | cut -d: -f3)"
    home="$(printf '%s\n' "$entry" | cut -d: -f6)"
    case "$uid" in
        ''|0|*[!0-9]*) found="" ;;
    esac
    if [ "$found" != "$name" ] || [ -z "$home" ] || [ ! -d "$home" ]; then
        echo "$TOOLS_SYSTEM_USER"
        return 0
    fi
    echo "$name"
}

# $1 names a person's account that tools_helper_user turned down, because the
# account or its home folder is not here (any more). Not root under another
# name, and not the system user, which never count as that person.
tools_user_gone() {
    plain_user_name "${1:-}" || return 1
    [ "$1" != "$TOOLS_SYSTEM_USER" ] || return 1
    [ "$(getent passwd "$1" 2>/dev/null | cut -d: -f3)" != "0" ]
}

# python3 3.9 or newer where the helper's unit runs it; installed with apt
# when it is missing.
tools_helper_python() {
    if [ ! -x "$TOOLS_PYTHON" ] && command -v apt-get >/dev/null 2>&1; then
        log "  installing python3 for it ..."
        $SUDO apt-get install -y python3 >/dev/null 2>&1 \
            || { $SUDO apt-get update >/dev/null 2>&1 && $SUDO apt-get install -y python3 >/dev/null 2>&1; } \
            || true
    fi
    [ -x "$TOOLS_PYTHON" ] \
        && "$TOOLS_PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1
}

# Copies the helper and its two unit templates out of IMAGE into $1.
tools_helper_extract() {
    cid="$($DOCKER create "${IMAGE}" 2>/dev/null)" || return 1
    copied=0
    $DOCKER cp "${cid}:${TOOLS_IMAGE_DIR}/." "$1/" >/dev/null 2>&1 && copied=1
    # -v: the image declares a volume, and `create` made an empty one for it.
    $DOCKER rm -v "$cid" >/dev/null 2>&1 || true
    [ "$copied" = "1" ] || return 1
    for file in palaia-tools-helper.py palaia-tools.socket palaia-tools.service; do
        [ -s "$1/${file}" ] || return 1
    done
}

# The system user palaia-tools and its home, only it may enter.
tools_helper_system_user() {
    if ! getent passwd "$TOOLS_SYSTEM_USER" >/dev/null 2>&1; then
        $SUDO useradd --system --user-group --no-create-home --home-dir "$TOOLS_HOME" \
            --shell /usr/sbin/nologin "$TOOLS_SYSTEM_USER" >/dev/null || return 1
    fi
    $SUDO install -d -m 0755 "$TOOLS_DIR" || return 1
    $SUDO install -d -m 0700 "$TOOLS_HOME" || return 1
    $SUDO chown "${TOOLS_SYSTEM_USER}:" "$TOOLS_HOME"
}

# A unit template ($1) for the helper's user ($2).
tools_helper_render() {
    sed "s/@HELPER_USER@/$2/g" "$1"
}

# The user the installed helper runs as (its unit's User= line); empty when
# no helper is installed.
tools_helper_previous_user() {
    [ -f "${TOOLS_UNIT_DIR}/palaia-tools.service" ] || return 0
    sed -n '/^User=/{s///p;q;}' "${TOOLS_UNIT_DIR}/palaia-tools.service"
}

# How the dashboard and this installer name tool $1.
tools_helper_label() {
    case "$1" in
        claude) echo "Claude Code" ;;
        codex) echo "Codex" ;;
        agy) echo "Antigravity" ;;
        grok) echo "Grok" ;;
        *) echo "$1" ;;
    esac
}

# The labels of the tools $1 (names, space-separated), as "A, B and C".
tools_helper_labels() {
    rest=""
    last=""
    for tool in $1; do
        [ -z "$last" ] || rest="${rest:+${rest}, }${last}"
        last="$(tools_helper_label "$tool")"
    done
    if [ -n "$rest" ]; then
        echo "${rest} and ${last}"
    else
        echo "$last"
    fi
}

# Where a helper running as the user with home $2 finds tool $1: "home"
# (that home's ~/.local/bin or ~/.grok/bin, as helper.py looks first),
# "system" (TOOLS_SYSTEM_DIRS), or nothing.
tools_helper_where() {
    if [ -n "$2" ]; then
        for dir in "$2/.local/bin" "$2/.grok/bin"; do
            if $SUDO test -f "${dir}/$1" && $SUDO test -x "${dir}/$1"; then
                echo home
                return 0
            fi
        done
    fi
    for dir in $TOOLS_SYSTEM_DIRS; do
        if [ -f "${dir}/$1" ] && [ -x "${dir}/$1" ]; then
            echo system
            return 0
        fi
    done
}

# Installs tool $1 for palaia-tools with the helper just installed, the same
# official installer as the dashboard's Install, at most TOOLS_MOVE_LIMIT
# seconds. Its output stays out of this log: the dashboard shows it when the
# person installs from there.
tools_helper_install_tool() {
    command -v runuser >/dev/null 2>&1 || return 1
    (
        umask 077
        cd "$TOOLS_HOME" || exit 1
        $SUDO runuser -u "$TOOLS_SYSTEM_USER" -- env -i HOME="$TOOLS_HOME" \
            PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LANG=C.UTF-8 \
            "$TOOLS_PYTHON" "$TOOLS_HELPER_FILE" install --limit "$TOOLS_MOVE_LIMIT" "$1"
    ) </dev/null >/dev/null 2>&1
}

# The helper moves from the account $1 to palaia-tools (a server palaia
# secures, issue #826). That account's tools keep their sign-ins in its
# home, which palaia never reads or copies (SPEC-701), so each needs signing
# in again under palaia-tools. A tool installed in that home is installed
# again for palaia-tools first; one in a system folder is found by both. A
# note in TOOLS_DIR names the tools for the dashboard, which asks to sign in
# to them (and to install the ones that could not be installed here).
tools_helper_move() {
    from="$1"
    home="$(getent passwd "$from" 2>/dev/null | cut -d: -f6)" || home=""
    [ -z "$home" ] || [ -d "$home" ] || home=""
    had=""
    missing=""
    for tool in claude codex agy grok; do
        where="$(tools_helper_where "$tool" "$home")"
        [ -n "$where" ] || continue
        had="${had:+${had} }${tool}"
        [ "$where" = home ] || continue
        log "  installing $(tools_helper_label "$tool") again for ${TOOLS_SYSTEM_USER}; ${from} had it in its home ..."
        if tools_helper_install_tool "$tool" \
            && [ "$(tools_helper_where "$tool" "$TOOLS_HOME")" = home ]; then
            continue
        fi
        missing="${missing:+${missing} }${tool}"
        log "  could not install $(tools_helper_label "$tool") again here; palaia's dashboard installs it under Settings > AI tools."
    done
    if [ -z "$had" ]; then
        $SUDO rm -f "$TOOLS_MOVED_NOTE"
        return 0
    fi
    printf 'from=%s\ntools=%s\n' "$from" "$had" | $SUDO tee "$TOOLS_MOVED_NOTE" >/dev/null
    $SUDO chmod 644 "$TOOLS_MOVED_NOTE"
    TOOLS_MOVED_FROM="$from"
    TOOLS_MOVED="$had"
    TOOLS_MOVED_MISSING="$missing"
}

# The end of a run that moved the helper says which tools to sign in to
# again (issue #826), where the person reads it, not only mid-log.
report_tools_move() {
    [ -n "$TOOLS_MOVED" ] || return 0
    log "AI tools: palaia now runs them as its own user ${TOOLS_SYSTEM_USER}, no longer as ${TOOLS_MOVED_FROM}. Sign in to $(tools_helper_labels "$TOOLS_MOVED") again in palaia's dashboard, under Settings > AI tools."
    if [ -n "$TOOLS_MOVED_MISSING" ]; then
        log "  Install $(tools_helper_labels "$TOOLS_MOVED_MISSING") there first; it could not be installed again during this run."
    fi
    log "  ${TOOLS_MOVED_FROM}'s own sign-ins stay as they are; palaia no longer uses them."
}

# PALAIA_NO_AI_TOOLS=1 on a server where an earlier run installed the helper:
# its units and program go. The tools, their sign-ins and the user they
# belong to stay.
remove_tools_helper() {
    if [ ! -f "${TOOLS_UNIT_DIR}/palaia-tools.socket" ] && [ ! -f "$TOOLS_HELPER_FILE" ]; then
        log "PALAIA_NO_AI_TOOLS=1: no helper for the AI tools; palaia can use an AI provider's API key."
        return 0
    fi
    $SUDO systemctl disable --now palaia-tools.socket palaia-tools.service >/dev/null 2>&1 || true
    $SUDO rm -f "${TOOLS_UNIT_DIR}/palaia-tools.socket" "${TOOLS_UNIT_DIR}/palaia-tools.service" "$TOOLS_HELPER_FILE"
    $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
    log "PALAIA_NO_AI_TOOLS=1: removed the helper for the AI tools an earlier install set up;"
    log "  the tools and their sign-ins stay where they are."
}

# Installs (or replaces) the helper and sets TOOLS_HELPER_ARGS. Whatever it
# cannot do, it says in one line and leaves out: palaia runs without it.
install_tools_helper() {
    TOOLS_HELPER_ARGS=""
    # PALAIA_NO_AI_TOOLS set for this run is this server's choice from now
    # on; without it, the earlier choice holds.
    no_tools="${PALAIA_NO_AI_TOOLS:-}"
    if [ -n "$no_tools" ]; then
        [ "$no_tools" = "1" ] || no_tools=0
        remember_choice PALAIA_NO_AI_TOOLS "$no_tools"
    else
        no_tools="$(recall_choice PALAIA_NO_AI_TOOLS)"
    fi
    if [ "$no_tools" = "1" ]; then
        remove_tools_helper
        return 0
    fi
    log "installing a small helper so palaia can use the AI tools on this server (Claude Code, Codex, Antigravity, Grok) that you sign in to. Skip it with PALAIA_NO_AI_TOOLS=1."
    if [ ! -d "$TOOLS_SYSTEMD_RUN" ] || ! command -v systemctl >/dev/null 2>&1; then
        log "  skipped: the helper needs systemd, which this server does not run. palaia can use an AI provider's API key instead."
        return 0
    fi
    if ! tools_helper_python; then
        log "  skipped: the helper needs python3 3.9 or newer (${TOOLS_PYTHON}), which this server does not have. palaia can use an AI provider's API key instead."
        return 0
    fi
    tools_src="$(mktemp -d)"
    if ! tools_helper_extract "$tools_src"; then
        rm -rf "$tools_src"
        log "  skipped: the image ${IMAGE} carries no helper."
        return 0
    fi
    # A run as root alone (the update button's, a root shell) cannot tell who
    # installed palaia: the user an earlier run chose for the helper stays.
    # On a server palaia secures (issue #823) it runs as its own system user,
    # never as the provider's account or the person's: whoever runs this.
    installed_by="${PALAIA_INSTALLED_BY:-}"
    [ -n "$installed_by" ] || installed_by="$(recall_choice PALAIA_INSTALLED_BY)"
    if [ -n "$(harden_get stage)" ]; then
        tools_user="$TOOLS_SYSTEM_USER"
        remember_choice PALAIA_INSTALLED_BY "$tools_user"
    else
        tools_user="$(tools_helper_user "$installed_by")"
        if [ -z "${PALAIA_INSTALLED_BY:-}" ] && [ "$tools_user" = "$TOOLS_SYSTEM_USER" ] \
            && tools_user_gone "$installed_by"; then
            # The account an earlier run chose is gone, or its home folder is
            # (renamed, say): the helper runs as the system user for now, and
            # that choice stays until a run names the account again (#805).
            log "  ${installed_by}, who installed palaia, no longer has an account with a home folder on this server, so the helper runs as the system user ${TOOLS_SYSTEM_USER} for now."
            log "  If that account has a new name, run the install command again as that user: curl -fsSL https://get.palaia.ai | sh"
        else
            remember_choice PALAIA_INSTALLED_BY "$tools_user"
        fi
    fi
    if [ "$tools_user" = "$TOOLS_SYSTEM_USER" ] && ! tools_helper_system_user; then
        rm -rf "$tools_src"
        log "  skipped: could not set up the system user ${TOOLS_SYSTEM_USER} for it."
        return 0
    fi
    previous_user="$(tools_helper_previous_user)"
    $SUDO install -d -m 0755 "$TOOLS_DIR" "$(dirname "$TOOLS_HELPER_FILE")"
    $SUDO install -m 0644 "${tools_src}/palaia-tools-helper.py" "$TOOLS_HELPER_FILE"
    if [ "$tools_user" != "$TOOLS_SYSTEM_USER" ]; then
        # The note is about a helper running as palaia-tools; this one does not.
        $SUDO rm -f "$TOOLS_MOVED_NOTE"
    elif [ -n "$previous_user" ] && [ "$previous_user" != "$TOOLS_SYSTEM_USER" ]; then
        tools_helper_move "$previous_user"
    fi
    for unit in palaia-tools.socket palaia-tools.service; do
        tools_helper_render "${tools_src}/${unit}" "$tools_user" | $SUDO tee "${TOOLS_UNIT_DIR}/${unit}" >/dev/null
        $SUDO chmod 644 "${TOOLS_UNIT_DIR}/${unit}"
    done
    rm -rf "$tools_src"
    $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
    # A re-run replaces a running helper: stopped here, the socket starts the
    # new one on the hub's next request.
    $SUDO systemctl stop palaia-tools.service palaia-tools.socket >/dev/null 2>&1 || true
    if ! $SUDO systemctl enable --now palaia-tools.socket >/dev/null 2>&1; then
        log "  WARNING: its socket did not start ('journalctl -u palaia-tools.socket' shows why); palaia runs without it."
        return 0
    fi
    TOOLS_HELPER_ARGS="-v ${TOOLS_DIR}:/palaia-tools:ro -e PALAIA_TOOLS_SOCKET=/palaia-tools/helper.sock -e PALAIA_TOOLS_HUB_URL=http://127.0.0.1:${PORT}"
    if [ "$tools_user" = "$TOOLS_SYSTEM_USER" ]; then
        log "  it runs as the system user ${TOOLS_SYSTEM_USER} (home ${TOOLS_HOME}), never as root."
    else
        log "  it runs as ${tools_user}, who installed palaia, so the tools ${tools_user} signed in to are found; never as root."
    fi
}
install_tools_helper

# --- Container --------------------------------------------------------------
# Only palaia's own hub is replaced: the install stopped before any change
# on a container of that name palaia did not start (issue #838), and one
# that turned up since is left as it is too.
clash="$(hub_name_clash </dev/null)"
[ -z "$clash" ] || die "$(printf '%s\n' "$clash" | head -n1) $(printf '%s\n' "$clash" | tail -n1)"
# The image that ran before, which stays for going back (remove_old_images).
PREVIOUS_IMAGE=""
if $DOCKER inspect "${CONTAINER_NAME}" >/dev/null 2>&1; then
    # Keep the data the existing container uses: a volume or folder chosen
    # with PALAIA_VOLUME on the first run must not be swapped for an empty
    # default one on a re-run without it.
    CURRENT_DATA="$($DOCKER inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{if eq .Type "volume"}}{{.Name}}{{else}}{{.Source}}{{end}}{{end}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)"
    if [ -n "$CURRENT_DATA" ] && [ "$CURRENT_DATA" != "$VOLUME" ]; then
        if [ -n "${PALAIA_VOLUME:-}" ]; then
            die "'${CONTAINER_NAME}' keeps its data in '${CURRENT_DATA}', not in '${VOLUME}' (PALAIA_VOLUME). Run this again without PALAIA_VOLUME to keep that data, or remove the container first if you really want a different one."
        fi
        VOLUME="$CURRENT_DATA"
    fi
    log "a container named '${CONTAINER_NAME}' exists — replacing it (your data in '${VOLUME}' is untouched)."
    PREVIOUS_IMAGE="$($DOCKER inspect --format '{{.Image}}' "${CONTAINER_NAME}" 2>/dev/null)" || PREVIOUS_IMAGE=""
    $DOCKER rm -f "${CONTAINER_NAME}" >/dev/null
fi

# A folder on this server for the backups palaia writes by itself (issue
# #1057): a `backup.targets` entry in config.yaml with `path: /backups`. The
# hub gets it as /backups on every run of this installer, and so on every
# update, which runs it again. One folder per hub (PALAIA_CONTAINER_NAME):
# `keep_last` deletes every palaia backup file in its folder beyond that
# number, so two hubs must never share one. It is created only when it is
# missing, for the hub's user (uid 1000, pinned in the image) alone; one that
# is there already stays as it is, owner included, since it may be a drive or
# a network share mounted there. This only makes the folder available:
# palaia sets up no backup target by itself (config.yaml has none).
BACKUP_DIR="/var/lib/palaia/backups/${CONTAINER_NAME}"
BACKUP_MOUNT=""
prepare_backup_dir() {
    # Docker's own rule for a container name: a path part, never `..`.
    case "$CONTAINER_NAME" in
        [A-Za-z0-9]*) ;;
        *) return 1 ;;
    esac
    case "$CONTAINER_NAME" in
        *[!A-Za-z0-9_.-]*) return 1 ;;
    esac
    if ! $SUDO test -d "$BACKUP_DIR"; then
        $SUDO mkdir -p "${BACKUP_DIR%/*}" || return 1
        $SUDO install -d -m 0700 -o 1000 -g 1000 "$BACKUP_DIR" || return 1
    fi
    BACKUP_MOUNT="-v ${BACKUP_DIR}:/backups"
}
if prepare_backup_dir </dev/null; then
    log "backup folder: ${BACKUP_DIR} on this server, /backups for palaia."
else
    log "WARNING: could not create the backup folder ${BACKUP_DIR}, so palaia starts without it and cannot write backups to /backups. Run this again to retry."
fi

# Two loopback ports for a tunnel on this server (they are not reachable from
# outside it): the cloud entry, which answers only the AI-connection routes,
# and the whole hub, for the explicit "open" mode.
# The second one leads to the tunnel door (8423 in the container), which takes
# the caller's address from the tunnel. Without a loopback publish of its own
# (0.0.0.0 covers loopback too) there is no port only a tunnel can use. An
# image from before that door has the whole hub on 8420 alone.
choose_loopback_publish() {
    LOOPBACK_PUBLISH=""
    # Tells the hub whether a tunnel on this server has a door of its own.
    # Without one it comes in where everybody does (deploy/entrypoint.sh).
    TUNNEL_DOOR=0
    [ "$BIND_ADDR" != "0.0.0.0" ] || return 0
    TUNNEL_DOOR=1
    case "$($DOCKER image inspect --format '{{json .Config.ExposedPorts}}' "${IMAGE}" 2>/dev/null)" in
        *'"8423/tcp"'*) LOOPBACK_PUBLISH="-p 127.0.0.1:${PORT}:8423" ;;
        *) LOOPBACK_PUBLISH="-p 127.0.0.1:${PORT}:8420" ;;
    esac
}
choose_loopback_publish
# Port 80 of the tailnet address as well, when it is free (#620). Checked only
# now: a previous palaia container held it, and that one is gone above.
choose_port80

# PALAIA_INSTALL tells the hub it came from this installer, and
# PALAIA_INSTALL_OPTIONS which options running it again needs: where the
# update button is missing, the dashboard shows that exact line (#822).
# PALAIA_INSTALL, not PALAIA_DEPLOYMENT: this script also starts palaia
# 3.0.0-rc15 and older, which refuse to start on a deployment value they
# don't know and ignore PALAIA_INSTALL. The data folder is left out of the
# options: a re-run finds it by itself, and a path may hold a space.
run_hub() {
    # shellcheck disable=SC2086
    $DOCKER run -d \
        --name "${CONTAINER_NAME}" \
        -p "${BIND_ADDR}:${PORT}:8420" \
        $HTTP_PUBLISH \
        $LOOPBACK_PUBLISH \
        -p "127.0.0.1:${CLOUD_PORT}:8422" \
        -e PALAIA_CLOUD_URL_HINT="${CLOUD_URL}" \
        -e PALAIA_CLOUD_HOST_PORT="${CLOUD_PORT}" \
        -e PALAIA_HUB_HOST_PORT="${PORT}" \
        -e PALAIA_TUNNEL_DOOR="${TUNNEL_DOOR}" \
        -e PALAIA_SELF_RESTART=1 \
        -e PALAIA_INSTALL=installer \
        -e PALAIA_INSTALL_OPTIONS="$(rerun_options | grep -v '^PALAIA_VOLUME=' | tr '\n' ' ')" \
        $TOOLS_HELPER_ARGS \
        -v "${VOLUME}:/data" \
        -v "${CONTROL_VOLUME}:/run/palaia-addons" \
        $BACKUP_MOUNT \
        --restart unless-stopped \
        --security-opt no-new-privileges:true \
        --cap-drop ALL \
        --read-only \
        --tmpfs /tmp \
        --tmpfs /run \
        "${IMAGE}" >/dev/null
}

# The add-on supervisor (ADR-008): the only palaia container with the docker
# socket. It starts add-on containers under fixed rules (never privileged, no
# host folders, no host network, no published ports) and talks to the hub
# only through a socket in the shared volume. Root opens the socket without
# knowing the host's docker group; every capability but CHOWN is dropped and
# it has no network. Without it add-ons cannot run, so every install has it.
# Its health check is its own, as in docker-compose.yml: the image's checks
# the hub over HTTP, which a container without a network never passes. Only
# palaia's own supervisor is replaced; a container of that name that palaia
# did not start stays (issue #805).
run_addons() {
    case "$(addons_owner)" in
        foreign)
            err "$(addons_name_clash | head -n1)"
            return 1 ;;
        ours) $DOCKER rm -f "${ADDONS_CONTAINER}" >/dev/null 2>&1 || true ;;
    esac
    $DOCKER run -d \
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
        "${IMAGE}" supervisor >/dev/null
}

# Starts the hub. When port 80 turns out to be taken after all (something
# grabbed it since the check), once more without it rather than failing the
# install: palaia then keeps its port number. Any other failure stops here,
# with Docker's own message.
start_hub() {
    start_err="$(mktemp)"
    if run_hub 2>"$start_err"; then
        rm -f "$start_err"
        return 0
    fi
    if [ -n "$HTTP_PUBLISH" ] \
        && grep -Eq "$(printf '%s' "$BIND_ADDR" | sed 's/[.]/[.]/g'):80([^0-9]|\$)" "$start_err"; then
        log "port 80 on ${BIND_ADDR} is taken after all — starting palaia with its port number only."
        $DOCKER rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
        HTTP_PUBLISH=""
        PORT80=0
        if run_hub 2>"$start_err"; then
            rm -f "$start_err"
            return 0
        fi
    fi
    cat "$start_err" >&2
    rm -f "$start_err"
    return 1
}

log "starting ${CONTAINER_NAME} on ${BIND_ADDR}:${PORT}${HTTP_PUBLISH:+ and ${BIND_ADDR}:80} ..."
start_hub || die "could not start ${CONTAINER_NAME} (Docker's message is above). Run this again; your data is kept."
log "starting ${ADDONS_CONTAINER}, which runs palaia's add-ons ..."
run_addons || die "could not start ${ADDONS_CONTAINER} (Docker's message is above). Run this again; your data is kept."
install_updater </dev/null

# --- Each tailnet device keeps its own address (issue #621) -----------------
# Docker forwards the ports published on the tailnet address into the
# container. Tailscale marks every packet it forwards from tailscale0 and
# masquerades marked packets on the way out (its subnet-router SNAT, on by
# default). Its rule decides only when it comes before Docker's in the
# forward chain — after every restart or update of tailscaled — but then the
# hub sees every device as the Docker bridge's address, and the limit on
# failed sign-ins (SPEC-502) counts all of them together. A rule in a table of
# palaia's own clears that mark for palaia's published ports only, after
# Tailscale set it and before its masquerade. Tailscale's settings and
# everything else it forwards stay as they are (an exit node or subnet routes
# still need its SNAT). The mark is Tailscale's subnet-route mark, 0x40000 in
# the byte 0xff0000 it claims (tsconst.LinuxSubnetRouteMark).
SOURCE_TABLE="ip palaia_source_${CONTAINER_NAME}"
SOURCE_RULES="/opt/palaia/tailnet-source-${CONTAINER_NAME}.nft"
SOURCE_UNIT="palaia-tailnet-source@${CONTAINER_NAME}.service"
SOURCE_UNIT_FILE="/etc/systemd/system/palaia-tailnet-source@.service"

# The ruleset: palaia's published ports on the tailnet address, port 80 only
# when palaia has it. Loading it again replaces the table in one transaction.
tailnet_source_rules() {
    ports="$PORT"
    [ -z "$HTTP_PUBLISH" ] || ports="${PORT}, 80"
    printf '%s\n' \
        '# palaia v3 — each tailnet device keeps its own address (issue #621).' \
        '#' \
        "# Written by get-palaia.sh and loaded at boot by ${SOURCE_UNIT}." \
        "# Tailscale masquerades the packets it forwards from tailscale0, so palaia's" \
        "# container would see every device as the Docker bridge's address. This" \
        "# clears Tailscale's mark for palaia's published ports (${ports} on" \
        "# ${BIND_ADDR}) only, before its masquerade. Running get-palaia.sh again" \
        '# rewrites this file.' \
        "table ${SOURCE_TABLE}" \
        "delete table ${SOURCE_TABLE}" \
        "table ${SOURCE_TABLE} {" \
        '    chain forward {' \
        '        type filter hook forward priority filter + 10; policy accept;' \
        "        iifname \"tailscale0\" ct status dnat ct original ip daddr ${BIND_ADDR} ct original proto-dst { ${ports} } meta mark & 0x00ff0000 == 0x00040000 meta mark set meta mark & 0xff00ffff" \
        '    }' \
        '}'
}

# The boot unit, one instance per container; $1 is the nft binary.
tailnet_source_unit() {
    printf '%s\n' '[Unit]' \
        'Description=palaia (%i): tailnet devices keep their own address' \
        'Documentation=https://github.com/byte5ai/palaia/issues/621' \
        '' '[Service]' \
        'Type=oneshot' \
        'RemainAfterExit=yes' \
        "ExecStart=$1 -f $(dirname "$SOURCE_RULES")/tailnet-source-%i.nft" \
        "ExecStop=$1 delete table ip palaia_source_%i" \
        '' '[Install]' \
        'WantedBy=multi-user.target'
}

keep_tailnet_source() {
    if [ "$BIND_ADDR" = "0.0.0.0" ]; then
        # Not on the tailnet (any more): a rule from an earlier install goes.
        if $SUDO test -f "$SOURCE_RULES"; then
            $SUDO systemctl disable --now "$SOURCE_UNIT" >/dev/null 2>&1 || true
            $SUDO nft delete table $SOURCE_TABLE >/dev/null 2>&1 || true
            $SUDO rm -f "$SOURCE_RULES"
        fi
        return 0
    fi
    nft_bin="$($SUDO sh -c 'command -v nft' 2>/dev/null)" || nft_bin=""
    if [ -z "$nft_bin" ]; then
        log "installing nftables ..."
        $SUDO apt-get install -y nftables >/dev/null 2>&1 || true
        nft_bin="$($SUDO sh -c 'command -v nft' 2>/dev/null)" || nft_bin=""
    fi
    if [ -z "$nft_bin" ]; then
        log "WARNING: nft is not available, so after a restart of Tailscale palaia can see every tailnet device under one address, and the limit on failed sign-ins then counts them together. Install nftables and run this again."
        return 0
    fi
    $SUDO mkdir -p "$(dirname "$SOURCE_RULES")"
    tailnet_source_rules | $SUDO tee "$SOURCE_RULES" >/dev/null
    if [ -d "$(dirname "$SOURCE_UNIT_FILE")" ]; then
        tailnet_source_unit "$nft_bin" | $SUDO tee "$SOURCE_UNIT_FILE" >/dev/null
        $SUDO systemctl daemon-reload >/dev/null 2>&1 || true
        $SUDO systemctl enable "$SOURCE_UNIT" >/dev/null 2>&1 || true
        # restart, not start: a re-run must load the rewritten file.
        if $SUDO systemctl restart "$SOURCE_UNIT" >/dev/null 2>&1; then
            return 0
        fi
    elif $SUDO "$nft_bin" -f "$SOURCE_RULES" >/dev/null 2>&1; then
        return 0
    fi
    log "WARNING: could not load ${SOURCE_RULES} (journalctl -u ${SOURCE_UNIT} shows why), so after a restart of Tailscale palaia can see every tailnet device under one address."
}
keep_tailnet_source

# --- Readiness --------------------------------------------------------------
# The dashboard's static page answers even when the hub behind it does not,
# so success means the hub's own health check answers through the container's
# front door (issue #568) — and the container is not restarting in a loop.
HOST_FOR_CHECK="$BIND_ADDR"
[ "$HOST_FOR_CHECK" != "0.0.0.0" ] || HOST_FOR_CHECK="127.0.0.1"
URL="http://${BIND_ADDR}:${PORT}/"
[ "$BIND_ADDR" != "0.0.0.0" ] || URL="http://<this server's address>:${PORT}/"
log "waiting for the hub to be ready ..."
ok=0
i=0
while [ "$i" -lt 120 ]; do
    i=$((i + 1))
    if curl -fsS --max-time 3 "http://${HOST_FOR_CHECK}:${PORT}/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
        ok=1
        break
    fi
    # A hub that exits (a configuration it refuses, say) makes the container
    # stop or restart; waiting longer would only hide that.
    # shellcheck disable=SC2046
    set -- $($DOCKER inspect --format '{{.State.Status}} {{.RestartCount}}' "${CONTAINER_NAME}" 2>/dev/null || echo missing 0)
    case "$1" in exited|dead|missing) break ;; esac
    [ "${2:-0}" -ge 1 ] && break
    sleep 1
done
echo ""
if [ "$ok" != "1" ]; then
    err "the hub did not become ready (its health check never answered)."
    err "Its last log lines:"
    $DOCKER logs --tail 20 "${CONTAINER_NAME}" 2>&1 | sed 's/^/    /' >&2 || true
    err "Fix what they name and run this again; your data is kept."
    exit 1
fi

# The add-on supervisor is ready once Docker's own health check of it passes
# (it listens on its control socket). One that exits, restarts or reports
# unhealthy fails the install, so an update through the dashboard goes back
# to the version before instead of leaving palaia without add-ons (#805).
addons_ready() {
    i=0
    while [ "$i" -lt "${ADDONS_WAIT:-120}" ]; do
        i=$((i + 1))
        # shellcheck disable=SC2046
        set -- $($DOCKER inspect --format '{{.State.Status}} {{.RestartCount}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "${ADDONS_CONTAINER}" 2>/dev/null || echo missing 0 none)
        case "$1" in exited|dead|missing) return 1 ;; esac
        [ "${2:-0}" -ge 1 ] && return 1
        case "${3:-}" in
            healthy) return 0 ;;
            unhealthy) return 1 ;;
        esac
        sleep 1
    done
    return 1
}
log "waiting for ${ADDONS_CONTAINER}, which runs palaia's add-ons, to be ready ..."
if ! addons_ready; then
    err "${ADDONS_CONTAINER}, which runs palaia's add-ons, did not start. Its last log lines:"
    $DOCKER logs --tail 20 "${ADDONS_CONTAINER}" 2>&1 | sed 's/^/    /' >&2 || true
    err "Fix what they name and run this again; your data is kept."
    exit 1
fi

# Every update pulls a whole image and leaves the one before it, and with a
# full disk palaia can no longer save anything (issue #1397). palaia runs now, so
# its older images go: only its own, only those no container uses, never the
# one that ran before this run (palaia-updater.py, remove_old_images). Without
# python3, or when anything is unclear, they all stay.
remove_old_images() {
    [ -n "$PREVIOUS_IMAGE" ] && command -v python3 >/dev/null 2>&1 || return 0
    updater_source | $SUDO python3 -I - remove-old-images \
        --container "$CONTAINER_NAME" --previous "$PREVIOUS_IMAGE" || true
}
remove_old_images
report_others
log "image ${DIGEST:-$IMAGE}"
report_address
report_tools_move
# palaia installer: end
PALAIA_INSTALLER
