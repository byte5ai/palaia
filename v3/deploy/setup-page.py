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
# Exit status: 0 once the server is on the tailnet (cloud access on or not),
# 1 on timeout (default 30 minutes), 4 when another program holds the port,
# 5 when `tailscale up` fails: then Tailscale's own lines and the likely cause
# go to stderr (issue #647). Either way the port is closed again the moment it
# exits; the installer then starts the hub bound to the private-network
# address only.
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
import json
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


def funnel_note(url):
    """Why palaia's cloud address carries a port number, or "" when it does not.

    Funnel takes 443 when it is free; it moves to another port only because
    another Serve or Funnel entry of this machine already holds 443 (issue #706).
    """
    port = urlparse(url or "").port
    if not port or port == 443:
        return ""
    return (
        "Port 443 of this machine's Tailscale name is already used by another Serve or "
        f"Funnel entry, which palaia leaves as it is, so its cloud address ends in :{port}."
    )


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
        self.proc = None

    def run(self, wait):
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
            self.result = f"could not start tailscale: {exc}"
            return
        timer = threading.Timer(wait, self.stop)
        timer.daemon = True
        timer.start()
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
        timer.cancel()
        if self.result == "skipped":
            return
        self.url = funnel_url(self.target)
        if self.url:
            self.result = "on"
        elif self.result is None:
            self.result = " ".join(self.text[-3:]) or "Tailscale did not turn on Funnel"

    def stop(self):
        if self.result is None:
            self.result = "nobody allowed cloud access in time"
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
    """Where palaia opens on the tailnet: (address, full address, note).

    `http://palaia/` when the installer publishes the hub on port 80 of the
    tailnet address too (`port_80`), `http://palaia:<port>/` when port 80 is
    taken there, and the tailnet IP with the port when MagicDNS is off.
    """
    names = tailnet_name()
    if names is None:
        ip = tailnet_ip() or "<tailnet address>"
        return f"http://{ip}:{hub_port}/", "", NO_MAGICDNS_NOTE
    short, full = names
    if port_80:
        return f"http://{short}/", f"http://{full}/", ""
    return f"http://{short}:{hub_port}/", f"http://{full}:{hub_port}/", PORT_80_BUSY_NOTE


def address_main(args):
    address, full, note = private_address(args.port, args.port_80)
    log(f"palaia's private address: {address}")
    print(f"address={address}", flush=True)
    print(f"full_address={full}", flush=True)
    print(f"address_note={note}", flush=True)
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
    def __init__(self, code, port):
        self.code = normalise(code)
        self.port = port
        self.login_url = None
        self.ip = None
        self.address = None  # (address, full address, note) once joined
        self.failed = None
        self.stopping = False  # the page itself ends `tailscale up`
        self.proc = None
        self.cloud = None  # a Cloud while the cloud step runs
        self.finished = threading.Event()
        self.lock = threading.Lock()

    def code_ok(self, given):
        return hmac.compare_digest(normalise(given).encode(), self.code.encode())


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
        state.failed = f"could not start tailscale: {exc}"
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
        state.failed = f"Tailscale could not join this server ({last}). {cause}".strip()


# The design system's colours (v3/design/tokens.json), carried inline: this
# page runs on the bare server before palaia exists and loads nothing.
COLORS = {
    "canvas": ("#F5F7FA", "#0F1520"),
    "surface": ("#FFFFFF", "#161D2A"),
    "surface-muted": ("#EEF1F5", "#1C2433"),
    "border": ("#E3E7ED", "#263043"),
    "border-control": ("#808B9B", "#6F7B8C"),
    "text": ("#1D232C", "#E8ECF1"),
    "text-2": ("#4B5563", "#AEB6C2"),
    "brand": ("#009FE3", "#009FE3"),
    "action": ("#0369A1", "#38BDF8"),
    "action-hover": ("#04618F", "#7DD3FC"),
    "on-action": ("#FFFFFF", "#0A0F1A"),
    "focus": ("#0369A1", "#009FE3"),
    "ok": ("#157A3A", "#4ADE80"),
    "error": ("#B91C1C", "#F87171"),
}
LIGHT = "".join(f"--{name}: {light};" for name, (light, _) in COLORS.items())
DARK = "".join(f"--{name}: {dark};" for name, (_, dark) in COLORS.items())

MARK = (
    '<svg viewBox="0 0 24 24" fill="none" aria-hidden="true">'
    '<circle cx="12" cy="12" r="3" fill="var(--brand)"/>'
    '<g stroke="var(--brand)" stroke-opacity=".5" stroke-width="1.3">'
    '<line x1="12" y1="12" x2="12" y2="3"/><line x1="12" y1="12" x2="20" y2="8"/>'
    '<line x1="12" y1="12" x2="19" y2="18"/><line x1="12" y1="12" x2="5" y2="18"/>'
    '<line x1="12" y1="12" x2="4" y2="8"/></g><g fill="var(--brand)" fill-opacity=".85">'
    '<circle cx="12" cy="3" r="1.7"/><circle cx="20" cy="8" r="1.7"/>'
    '<circle cx="19" cy="18" r="1.7"/><circle cx="5" cy="18" r="1.7"/>'
    '<circle cx="4" cy="8" r="1.7"/></g></svg>'
)

PAGE = (
    (
        """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>palaia setup</title>
<style>
:root{{color-scheme:light;@LIGHT@}}
@media (prefers-color-scheme: dark){{:root{{color-scheme:dark;@DARK@}}}}
body{{margin:0;background:var(--canvas);color:var(--text);
font:14px/20px "Inter",system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:32rem;margin:8vh auto;padding:0 16px}}
.brand{{display:flex;align-items:center;gap:8px;margin-bottom:16px;font-size:20px;font-weight:700}}
.brand svg{{width:20px;height:20px}}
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


def steps(active):
    names = ("Code", "Private network", "Cloud access", "Done")
    marks = (f'<span class="{"on" if i == active else ""}">{n}</span>' for i, n in enumerate(names))
    return '<div class="steps">' + "".join(marks) + "</div>"


def code_form(error=""):
    hint = f'<p class="err" role="alert">{html.escape(error)}</p>' if error else ""
    return (
        steps(0) + "<h1>Set up palaia</h1>"
        "<p>Enter the setup code you were given.</p>"
        f"{hint}"
        '<form method="get" action="/connect"><label for="code">Setup code</label>'
        '<input id="code" name="code" autocomplete="off" autofocus required '
        'placeholder="XXXX-XXXX-XXXX"><div class="row"><button type="submit">Continue</button>'
        "</div></form>"
    )


def poll_script(code, shown):
    """Reload once the phase differs from the one this page shows — also when
    it changed between rendering and the first poll."""
    status_url = "/status?code=" + html.escape(normalise(code))
    return (
        f'<script>const p="{html.escape(shown)}";setInterval(async()=>{{try{{'
        f'const r=await fetch("{status_url}");const s=await r.json();'
        "if(s.phase!==p)location.reload();}catch(e){}},2500)</script>"
    )


def phase(state):
    if state.failed:
        return "failed"
    if not state.ip:
        return "join" if state.login_url else "preparing"
    if state.cloud is not None and state.cloud.result is None:
        return "cloud-link" if state.cloud.link else "cloud-check"
    return "done"


def connect_body(state, code):
    current = phase(state)
    safe_code = html.escape(normalise(code))
    if current == "failed":
        return steps(1) + f'<p class="err">Something went wrong: {html.escape(state.failed)}</p>'
    if current == "preparing":
        return (
            steps(1)
            + "<h1>Preparing the connection</h1><p>This takes a few seconds.</p>"
            + poll_script(code, current)
        )
    if current == "join":
        return (
            steps(1) + "<h1>Connect this server to your private network</h1>"
            "<p>Log in with the Tailscale account you use on your own devices. "
            "Your devices and this server then reach each other privately.</p>"
            f'<div class="row"><a class="btn" href="{html.escape(state.login_url)}" '
            'target="_blank" rel="noopener">Connect with Tailscale</a></div>'
            '<p class="muted">This page moves on by itself once you have logged in.</p>'
            + poll_script(code, current)
        )
    if current == "cloud-check":
        return (
            steps(2)
            + "<h1>Setting up cloud access</h1><p>This takes a few seconds.</p>"
            + poll_script(code, current)
        )
    if current == "cloud-link":
        return (
            steps(2) + "<h1>Let ChatGPT and Claude reach palaia</h1>"
            "<p>Cloud AI apps connect from the internet. Tailscale can forward "
            "<strong>only palaia's AI connection</strong> to this server over HTTPS; "
            "the dashboard stays on your private network. Each app still has to sign in.</p>"
            "<p>Your Tailscale network has not allowed this yet. Open the link, "
            "allow it, then come back.</p>"
            f'<div class="row"><a class="btn" href="{html.escape(state.cloud.link)}" '
            'target="_blank" rel="noopener">Allow in Tailscale</a>'
            f'<form method="post" action="/skip?code={safe_code}">'
            '<button class="ghost" type="submit">Keep it private</button></form></div>'
            '<p class="muted">You can turn cloud access on later.</p>' + poll_script(code, current)
        )
    return done_body(state)


def done_body(state):
    url, full, note = state.address or (f"http://{state.ip}:{state.port}/", "", "")
    cloud = state.cloud
    if cloud is None:
        cloud_line = ""
    elif cloud.url:
        note = funnel_note(cloud.url)
        cloud_line = (
            '<p class="ok">Cloud access is ready at '
            f"<code>{html.escape(cloud.url)}</code> — you finish it in palaia.</p>"
            + (f'<p class="muted">{html.escape(note)}</p>' if note else "")
        )
    elif cloud.result == "skipped":
        cloud_line = '<p class="muted">Cloud access is off. You can turn it on later.</p>'
    else:
        cloud_line = (
            f'<p class="muted">Cloud access is off ({html.escape(cloud.result or "")}). '
            "You can turn it on later.</p>"
        )
    return (
        steps(3) + "<h1>Done</h1><p>This server is now on your private network.</p>"
        f"{cloud_line}"
        f'<p>In a minute or two, palaia opens at <a href="{html.escape(url)}">'
        f"{html.escape(url)}</a> on any device with the Tailscale app turned on.</p>"
        + (f'<p class="muted">Full name: <code>{html.escape(full)}</code></p>' if full else "")
        + (f'<p class="muted">{html.escape(note)}</p>' if note else "")
        + '<p class="muted">This setup page closes itself now.</p>'
    )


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

        def send(self, status, body, ctype="text/html; charset=utf-8", location=None):
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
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
                self.send(403, PAGE.format(body=code_form("That code is not right.")))
            return None, None

        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/":
                return self.send(200, PAGE.format(body=code_form()))
            if path not in ("/connect", "/status"):
                return self.send(404, PAGE.format(body="<p>Not found.</p>"))
            path, code = self.checked()
            if path == "/status":
                answer = {"joined": bool(state.ip), "phase": phase(state)}
                return self.send(200, json.dumps(answer), "application/json")
            if path == "/connect":
                return self.send(200, PAGE.format(body=connect_body(state, code)))
            return None

        def do_POST(self):
            if urlparse(self.path).path != "/skip":
                return self.send(404, PAGE.format(body="<p>Not found.</p>"))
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

    state = State(code, args.hub_port)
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

    deadline = time.monotonic() + args.timeout
    try:
        while time.monotonic() < deadline and not state.failed:
            ip = tailnet_ip()
            if ip:
                # The address first: setting state.ip shows "Done", and that
                # screen must name palaia's address, not just its number.
                state.address = private_address(args.hub_port, args.port_80)
                state.ip = ip
                log(f"joined the tailnet as {ip}; palaia's address: {state.address[0]}")
                if args.cloud_target:
                    state.cloud = Cloud(args.cloud_target)
                    state.cloud.run(max(1, int(deadline - time.monotonic())))
                    log(f"cloud access: {state.cloud.url or state.cloud.result}.")
                time.sleep(args.linger)
                return 0
            time.sleep(2)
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
        if not state.ip:
            # Drop the pending login, so the link can no longer be used by
            # anyone to pull this server into their network.
            try:
                subprocess.run(
                    ["tailscale", "logout"], capture_output=True, timeout=30, check=False
                )
            except (OSError, subprocess.TimeoutExpired):
                log("could not reset the pending Tailscale login — run 'tailscale logout'.")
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
    return page_main(parser.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
