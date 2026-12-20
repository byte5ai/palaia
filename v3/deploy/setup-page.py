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
    "glow-1": ("rgba(96,150,255,.14)", "rgba(18,36,85,.53)"),
    "glow-2": ("rgba(160,110,255,.10)", "rgba(54,22,90,.33)"),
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
