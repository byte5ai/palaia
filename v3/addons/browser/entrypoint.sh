#!/bin/bash
# Starts the managed browser's pieces in order and supervises them:
#   1. Xvfb on :99 (virtual display)
#   2. x11vnc on that display, 127.0.0.1:5900 only
#   3. websockify on :6080 (VNC over a WebSocket), bridged to that local VNC
#   4. Chromium, headed, on the persistent profile, always open: the owner
#      signs in through it on the dashboard's screen (issue #493), whether an
#      AI app is connected or not. Its DevTools port listens on 127.0.0.1 only.
#   5. Playwright MCP (streamable HTTP on :8931/mcp), attached to that
#      Chromium over CDP, so the AI apps use the same pages and sign-ins.
# If any of them exits, the others are stopped and the script exits non-zero,
# so Docker's restart policy brings the add-on back as a whole. On SIGTERM or
# SIGINT it stops Playwright MCP first, then Chromium (which flushes the
# profile on SIGTERM), then the rest, and exits 0.
set -uo pipefail

readonly DISPLAY_NUM=99
readonly SCREEN="${PALAIA_BROWSER_SCREEN:-1280x800x24}"
readonly MCP_PORT=8931
readonly NOVNC_PORT=6080
readonly VNC_PORT=5900
readonly CDP_PORT=9222
readonly CHROMIUM=/usr/local/bin/palaia-chromium
readonly PROFILE_DIR=/data/profile
readonly OUTPUT_DIR=/tmp/playwright-output

export DISPLAY=":${DISPLAY_NUM}"

log() { printf '[palaia-browser] %s\n' "$*" >&2; }

mkdir -p "$HOME" "$XDG_CACHE_HOME" "$XDG_CONFIG_HOME" "$OUTPUT_DIR" "$PROFILE_DIR" \
  || { log "cannot create runtime directories (is /tmp writable and /data mounted?)"; exit 1; }
install -d -m 0700 "$XDG_RUNTIME_DIR"

# Chromium's singleton lock names the hostname and PID of the browser that
# held the profile. A container that was killed, or replaced on update, leaves
# it behind. Only one browser ever runs on this profile (this container's), so
# a lock present at start is always stale.
rm -f "$PROFILE_DIR/SingletonLock" "$PROFILE_DIR/SingletonSocket" "$PROFILE_DIR/SingletonCookie"

# X server socket directory. Xvfb creates it only as root and complains
# otherwise; /tmp is a fresh tmpfs, so create it here. Also drop a stale X
# lock in case /tmp is not a fresh tmpfs (a manual run without --tmpfs).
install -d -m 1777 /tmp/.X11-unix
rm -f "/tmp/.X${DISPLAY_NUM}-lock" "/tmp/.X11-unix/X${DISPLAY_NUM}"

declare -A PIDS=()
STOPPING=0

stop_all() {
  local code="$1"
  STOPPING=1
  trap '' TERM INT
  # Playwright MCP first: it closes Chromium cleanly on SIGTERM.
  if [[ -n "${PIDS[mcp]:-}" ]] && kill -0 "${PIDS[mcp]}" 2>/dev/null; then
    kill -TERM "${PIDS[mcp]}" 2>/dev/null
    for _ in $(seq 1 60); do
      kill -0 "${PIDS[mcp]}" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "${PIDS[mcp]}" 2>/dev/null
  fi
  # Then Chromium: on SIGTERM it writes the profile out and exits.
  if [[ -n "${PIDS[chromium]:-}" ]] && kill -0 "${PIDS[chromium]}" 2>/dev/null; then
    kill -TERM "${PIDS[chromium]}" 2>/dev/null
    for _ in $(seq 1 100); do
      kill -0 "${PIDS[chromium]}" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL "${PIDS[chromium]}" 2>/dev/null
  fi
  for name in websockify x11vnc xvfb; do
    [[ -n "${PIDS[$name]:-}" ]] && kill -TERM "${PIDS[$name]}" 2>/dev/null
  done
  wait 2>/dev/null
  exit "$code"
}

on_signal() {
  log "received $1, stopping"
  stop_all 0
}
trap 'on_signal TERM' TERM
trap 'on_signal INT' INT

wait_for() {
  # wait_for <description> <seconds> <test command...>
  local what="$1" secs="$2"
  shift 2
  local i
  for ((i = 0; i < secs * 10; i++)); do
    "$@" && return 0
    sleep 0.1
  done
  log "timed out waiting for $what"
  stop_all 1
}

port_listening() {
  # True if something listens on TCP port $1 (any address), read from /proc.
  local hex
  hex=$(printf '%04X' "$1")
  grep -q "^ *[0-9]*: [0-9A-F]*:${hex} [0-9A-F]*:0000 0A" /proc/net/tcp /proc/net/tcp6 2>/dev/null
}

log "starting Xvfb on :${DISPLAY_NUM} (${SCREEN})"
Xvfb ":${DISPLAY_NUM}" -screen 0 "$SCREEN" -nolisten tcp -noreset &
PIDS[xvfb]=$!
wait_for "the X display" 10 test -S "/tmp/.X11-unix/X${DISPLAY_NUM}"

log "starting x11vnc on 127.0.0.1:${VNC_PORT}"
x11vnc -display ":${DISPLAY_NUM}" -rfbport "$VNC_PORT" -localhost -noipv6 \
  -forever -shared -nopw -quiet -noxdamage -norc &
PIDS[x11vnc]=$!
wait_for "x11vnc" 10 port_listening "$VNC_PORT"

log "starting websockify on :${NOVNC_PORT}"
websockify --web /usr/share/novnc "0.0.0.0:${NOVNC_PORT}" "127.0.0.1:${VNC_PORT}" &
PIDS[websockify]=$!
wait_for "websockify" 10 port_listening "$NOVNC_PORT"

# Chromium runs for the whole life of the add-on, so the screen always shows
# a browser to sign in with. Playwright MCP only attaches to it; on its own
# (`--user-data-dir`) it would start a browser per first tool call and close
# it again when the last AI app disconnects, leaving the owner a black screen.
SCREEN_SIZE="${SCREEN%x*}"
log "starting Chromium (DevTools on 127.0.0.1:${CDP_PORT})"
"$CHROMIUM" \
  --user-data-dir="$PROFILE_DIR" \
  --no-sandbox \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port="$CDP_PORT" \
  --no-first-run \
  --no-default-browser-check \
  --disable-dev-shm-usage \
  --window-position=0,0 \
  --window-size="${SCREEN_SIZE/x/,}" \
  --start-maximized \
  about:blank &
PIDS[chromium]=$!
wait_for "Chromium's DevTools port" 30 port_listening "$CDP_PORT"

# Playwright MCP shuts itself down when its stdin closes. A background job
# here would get /dev/null (closed at once), so it reads from a FIFO this
# script holds open for reading and writing: nothing is ever written, and it
# never reaches end-of-file.
STDIN_FIFO="$XDG_RUNTIME_DIR/mcp-stdin"
rm -f "$STDIN_FIFO"
mkfifo -m 0600 "$STDIN_FIFO"
exec 3<>"$STDIN_FIFO"

log "starting Playwright MCP on :${MCP_PORT}"
node /opt/palaia-browser/node_modules/@playwright/mcp/cli.js \
  --port "$MCP_PORT" \
  --host 0.0.0.0 \
  --allowed-hosts '*' \
  --cdp-endpoint "http://127.0.0.1:${CDP_PORT}" \
  --output-dir "$OUTPUT_DIR" \
  --shared-browser-context \
  <&3 &
PIDS[mcp]=$!

# Block until any piece exits (or a signal arrives, which runs the trap).
while true; do
  wait -n
  status=$?
  ((STOPPING)) && break
  for name in "${!PIDS[@]}"; do
    if ! kill -0 "${PIDS[$name]}" 2>/dev/null; then
      log "$name exited (status $status), stopping the add-on"
      stop_all 1
    fi
  done
done
