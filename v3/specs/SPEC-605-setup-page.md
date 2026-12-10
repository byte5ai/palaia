---
id: SPEC-605
title: Setup page — join the tailnet in the browser, no key, no chat
phase: 6
depends_on: [SPEC-601]
model: opus-5
effort: high
status: in-progress
---

# SPEC-605: Setup page for the private network

## Goal
Owner decision 2026-10-08, from the live onboarding test: getting the
Tailscale auth key onto the server must be friendly for a non-technical
person and must never pass through the AI chat. Consoles and terminals are
off-putting. Instead, like Home Assistant's first-run page: palaia briefly
shows a setup page in the browser, protected by a one-time code; the person
clicks "Connect with Tailscale", logs in to their Tailscale account, and the
server joins their private network. No key to create, copy or paste.

## Hard constraints
- **Host-side, not in the hub.** Tailscale runs on the host
  (`get-palaia.sh`, `cloud-init.yaml`); the hub container stays
  `--cap-drop ALL --read-only` with no access to `tailscaled`. The setup
  page is a small helper the installer / cloud-init starts on the host and
  stops again. No image change, so the path is testable from `main`
  (get.palaia.ai serves `main`) without a release.
- **Short, guarded exposure.** The public port is open only while the
  helper runs: it closes once nothing has happened on it for 30 minutes
  (each step behind the code restarts that, #732). Every request needs the
  one-time code; a wrong code gets nothing (no login link, no hint). After
  the server has joined the tailnet, or on timeout, the helper exits and the
  public port is closed; the installer then continues exactly as today
  (hub bound to the tailnet address, ufw tailnet-only).
- **The key path stays.** `PALAIA_TSKEY` (installer) and the
  `TAILSCALE_AUTH_KEY` line (cloud-init) keep working for technical users.
  The setup page is the default only when no key is given.
- The person names the machine (`PALAIA_TS_HOSTNAME`, default `palaia`;
  the install skill asks once, #701). A server already on a tailnet keeps
  the name it has there.

## Additions from the 2026-10-23 installation test (#550, #564, #567, #568)
- **Cloud access on the same page.** After the join the page offers Tailscale
  Funnel for the hub's loopback *cloud entry* (`127.0.0.1:8422`, AI-connection
  routes only — see `deploy/nginx.conf.template`). If the tailnet has not
  allowed Funnel, the page shows Tailscale's own allow link; "Keep it private"
  skips. On a server already on a tailnet the installer runs the same step
  without the page (`setup-page.py cloud`). The hub refuses the cloud entry
  until the owner turns on Cloud mode, so preparing it early exposes nothing.
- **One installer.** `cloud-init.yaml` runs `get-palaia.sh` instead of
  carrying a second copy of the install procedure; the setup page is embedded
  in the installer only.
- **Keys never in argv.** `PALAIA_TSKEY_FILE` (root-only file, deleted
  afterwards); Tailscale reads it via `--auth-key=file:`.
- **Plain `sh`.** The installer is POSIX sh: the published `| sh` ran it under
  dash, which stopped at `set -o pipefail`.
- **Real readiness.** Done only when `/api/health` answers through nginx and
  the container is not restarting.

## Amendment 2026-12-10: securing a new server (issue #823)

Owner, 2026-12-10 (release blocker): "palaia ist immer ein good citizen. Aber
wenn jemand palaia auf einem frischen Host einrichtet, ist es palaias Aufgabe,
für Sicherheit zu sorgen." Since `799d4059c` the setup left a new server with
the firewall off and SSH open to the internet with password login. Issue #823
holds the full decision; this is how it is built.

- **New or already set up: the check decides.** `PALAIA_CHECK=1` ends its
  report with a `server:` line. `new` only when nothing listens besides SSH,
  the system's own services and palaia's own; no firewall is on (ufw,
  firewalld, nftables, netfilter-persistent) and ufw holds no saved rules
  while it is off; no person's account exists besides the provider's; SSH is
  configured as the system ships it (the cloud image's `50-cloud-init.conf`
  and `60-cloudimg-settings.conf` count as shipped only while they hold
  nothing but `PasswordAuthentication yes|no`); no other container and no
  web server is there. Anything else is `already set
  up` (another service, container, web server, firewall or SSH port) or `not
  sure` (an extra account, SSH settings changed, an unknown program on
  loopback, Docker without palaia). `not sure` counts as already set up
  unless the person says the server is new. palaia's own traces (its
  containers, its port helpers, its setup page, the account and settings its
  securing made) never count. A server palaia secured says `secured by
  palaia`; one where securing started says so too, so a rerun continues it.
- **Consent once.** On a new server the install guide explains in one short
  paragraph what securing does and why, recommends it and asks once. Only a
  yes runs it; an explicit no leaves the server as it is, and the closing
  summary says plainly that it stays open and what that means. The setup
  file (SPEC-601) carries the same choice as a line of its own.
- **Server side: `PALAIA_HARDEN=<step>`** in `get-palaia.sh`, run in the
  session as root like the check, each step safe to run again:
  The provider's account is the one that ran the step, or the one
  `PALAIA_HARDEN_PROVIDER` names (the setup file names the image's initial
  account); recorded at `prepare`, it never changes afterwards.
  1. `prepare` — the person's own account (`PALAIA_HARDEN_USER`, in the sudo
     group) with their key (`PALAIA_HARDEN_KEY`, a public key from their
     computer, never the setup key); the same key also on the provider's
     account, whose password and logins stay as they are; automatic security
     updates (`unattended-upgrades`); fail2ban's SSH jail against password
     guessing while SSH is still open; ufw on, letting in everything on
     `tailscale0`, Tailscale's direct-connection port `41641/udp` and, until
     `close`, SSH. An ufw that is already on and not palaia's is left alone;
     one that is off but holds saved rules makes `prepare` stop before any
     change. Without a shell on the person's computer there is no key: the
     account comes without one (the console route below).
  2. `close` — refuses until the account has a password and sshd's log shows
     a key login of it that came in over `tailscale0`; refuses while another
     program listens on a public address (closing would cut it off). Then it
     saves SSH's and the firewall's state, arms an undo
     (`palaia-harden-undo.timer`, 10 minutes, also after a reboot), writes
     `/etc/ssh/sshd_config.d/00-palaia-hardening.conf` — sorting before the
     cloud image's `50-cloud-init.conf`, so its values win —
     with `PasswordAuthentication no`, `KbdInteractiveAuthentication no` and
     `PermitRootLogin no` (`prohibit-password` when the provider's account is
     root, so it keeps its key login). It checks the settings SSH would
     really use with `sshd -T -C` (its `Match` blocks included) for the
     person's account, the provider's account and root, from the person's
     tailnet address and from a public address, reloads SSH, removes public
     SSH from ufw and checks that ufw no longer lets it in. Any of these
     failing puts everything back. Only then it marks sshd's log (its
     journal cursor and the SSH processes running then): only a key login
     after that mark, from a connection made after it, counts for `confirm`
     and the undo.
  3. `confirm` — ends the undo only once such a login of the account over
     `tailscale0` shows and SSH and the firewall are still as `close` left
     them; otherwise it refuses and the undo stays armed.
  4. `undo` — what the timer runs, before anything else of the installer
     (Docker is never asked, so a hung Docker cannot stop it): with such a
     login and SSH as closed it keeps the securing; otherwise it puts SSH's
     settings and the firewall back as `close` found them and ends the undo
     only once that is checked. A failed or hung run (stopped after two
     minutes) is retried every minute.
  **Console route** (no shell on the person's computer, so no key): the
  person's way in is the provider's web console. `prepare` makes the account
  without a key; the person sets its password at that console (`sudo passwd
  <account>`); `close` then needs that password but no login over Tailscale,
  makes the same changes and checks, and the server counts as secured at
  once (no undo: SSH is not the way in). SSH then takes no password and no
  connection from the internet; the console stays.
  The install afterwards runs palaia's helper for the AI tools under its own
  system user (SPEC-701 amendment). On a server that was already set up the
  installer changes nothing about SSH, firewall, accounts or updates: on an
  ufw that is on it adds only the setup page's rule while that page is open.
- **Person's side: the install guide** asks the name, finds or makes the
  person's own key, runs `prepare`, sets the account's password through the
  password window (`setup-key.sh --password <account>`, which hands it to
  `chpasswd` over the login and only for the account palaia made), checks
  the key login, installs, then checks the login over Tailscale, runs
  `close`, checks again and runs `confirm`. Every step and the install run
  through the provider's login (the setup key); the person's own account is
  used only after setup, since its `sudo` asks for its password. Without a
  shell the guide gives the console route's lines for the provider's web
  console. Its closing summary says what was secured, how to log in
  (account, key, over Tailscale; on the console route: only through the
  provider's web console) and the way back in when Tailscale fails (the
  provider's web console, with the provider's account or the new account's
  password).

## Deliverables
1. `v3/deploy/setup-page.py` (or inlined into both scripts from one source
   of truth, same drift-test pattern as the docker-run flags): runs
   `tailscale up --hostname=palaia` without an auth key in the
   background, captures the login URL it prints, serves one plain page on
   `0.0.0.0:8420`: code field → on the right code, a "Connect with
   Tailscale" button to that login URL, then "Waiting for you to log in…"
   until `tailscale ip -4` answers, then "Done — open http://<tailnet-ip>:8420/
   from a device on your Tailscale network". Python 3 standard library only.
2. One-time code, per path:
   - installer run by an AI with a shell: the AI passes
     `PALAIA_SETUP_CODE`; otherwise the installer generates one and prints
     it prominently;
   - console paste: printed by the installer;
   - cloud-init: the file carries a `PALAIA_SETUP_CODE="..."` line the AI
     (or the onboarding page) fills with a fresh random code — this replaces
     the `tskey-REPLACE_ME` edit as the default.
   Code format readable aloud and typeable on a phone (e.g. 3×4 characters
   without look-alikes).
3. `get-palaia.sh`: no key and no TTY → setup page instead of `die`.
   `cloud-init.yaml`: no key filled in → setup page instead of stopping.
   Both stay safe to re-run.
4. Install skill (`palaia-install`): Steps 2a / 3 / 4 / 5 rewritten around
   the setup page; Step 4 (create a key) becomes the power path only.
   Drift tests for the old key edit are replaced, not allow-listed.
5. Onboarding page + `v3/deploy/README.md`: same flow, same wording.

## Open points
- Runtime: settled — cloud-init itself is written in Python, so every image
  that runs it has `python3`; the installer installs it with apt if missing.
- Plain HTTP: the code and the login link travel unencrypted during the
  setup window. Accepted for the 30-minute, code-gated window (a browser
  warning for a self-signed certificate would scare the very people this is
  for); revisit if the page ever stays up longer.
- Remaining terminal touch: an *existing* server that the AI cannot reach
  still needs one console paste (a fixed line, no secret, no editing). The
  skill should offer, for an empty existing server, recreating it with the
  setup file instead (no console at all).

## Acceptance criteria
- [ ] Fresh Ubuntu VPS, cloud-init without a key: browser page at
      `http://<public-ip>:8420/`, code, Tailscale login, hub reachable on
      the tailnet; `:8420` no longer answers on the public address.
- [ ] Same via `curl -fsSL https://get.palaia.ai | sh` without a key.
- [ ] Wrong code: no login link is ever served; timeout closes the port.
- [ ] Re-running the installer on a joined server skips the setup page.
- [ ] Live onboarding test (naive user + install skill) reaches a green hub
      on the owner's test VPS without the key passing through the chat.
- [ ] amendment 2026-12-10: the check calls a server `new` only on the
      conditions above and never changes anything (test); `not sure` is
      never `new`.
- [ ] amendment 2026-12-10: a new Ubuntu VM with password SSH, secured
      through the steps: key login as the new account over Tailscale works,
      password login is refused, root login follows the rule, ufw lets in
      only `tailscale0` and `41641/udp`, unattended-upgrades is on, the
      provider's account keeps its password and gets key login, the AI-tools
      helper runs as `palaia-tools`, the hub answers.
- [ ] amendment 2026-12-10: without the login over Tailscale the undo puts
      SSH and the firewall back within its 10 minutes; a server already set
      up (a web server, its own ufw rules) keeps SSH, firewall, accounts and
      updates exactly as they were; a second run changes nothing.
- [ ] amendment 2026-12-10: a login before `close` finished (the same second
      included) never counts; a failed SSH reload, ufw change or restore
      leaves the undo armed and retried; a `Match` block that keeps password
      login on stops `close`; a hung Docker does not stop the undo; edited
      cloud-image drop-ins and saved ufw rules make a server `not sure` or
      `already set up` (tests).
- [ ] amendment 2026-12-10: the console route on a VM: the account's password
      set at the console, `close` without a key: password and public SSH off,
      the console login works, the setup page and the hub stay reachable.
