# palaia v3 — packaging & distribution

SPEC-112. The 5-minute install: one container, one command, then the
browser (MASTERPLAN §9). Everything after `docker run` happens in the
first-run wizard (later SPECs).

## Quick start

On a Linux machine (a home server, a NAS, a Raspberry Pi):

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:stable supervisor
```

The second command starts the add-on supervisor. It lets palaia run the add-ons you install from its store; it is the only palaia container with access to Docker, and it has no network.

Then open `http://palaia.local:8420/` from any device on the same network
(`http://localhost:8420/` on the machine itself). The container runs on the
machine's own network, so its name announcement reaches your other devices
(see [mDNS](#mdns-httppalaialocal8420) below); `PALAIA_CLOUD_BIND` keeps the
cloud entry on the machine's loopback address, where only a tunnel on the
machine itself reaches it.

With Docker Desktop (macOS, Windows), whose containers run inside a hidden
virtual machine, publish the ports instead: 8420, and the cloud entry (8422)
for a tunnel on this computer only. Each command is one line, so they paste the
same into Terminal on a Mac and into PowerShell or Command Prompt on Windows:

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

Then open `http://localhost:8420/`. A name like `palaia.local` cannot reach
your network from inside Docker Desktop's virtual machine.

Each pair pulls the image channel of this release, the same one
`curl -fsSL https://get.palaia.ai | sh` installs: `stable`, the newest release.

The five hardening flags are explained in [`docker-compose.yml`](docker-compose.yml)
and in [Container posture](#container-posture) below; the container runs as a
non-root user either way, and drops the rest. The hub command and the compose
file use the same five; the supervisor has its own posture, below.

Or use compose (host network on Linux; its header says what to change for
Docker Desktop):

```bash
cd v3/deploy && docker compose up -d
```

Or the convenience script (never required — see `install.sh`; it only
wraps the two `docker run` commands above, and picks the Linux or the Docker
Desktop pair). Piping a script from `main` into `bash` is
the usual trade-off: to read it first, or to pin what you run, download it
from a release tag instead —
`curl -fsSLo install.sh https://get.palaia.ai/v3.<version>/docker`,
read it, then `bash install.sh` (issue #400):

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

For a second palaia on the same computer, give it a name, a volume and three
free ports of its own, for example
`curl -fsSL https://get.palaia.ai/docker | PALAIA_CONTAINER_NAME=palaia2 PALAIA_VOLUME=palaia2_home PALAIA_INSTALL_PORT=8430 PALAIA_HUB_PORT=8431 PALAIA_CLOUD_PORT=8432 bash`.
`PALAIA_HUB_PORT` is the hub's internal port. It matters on Linux, where
palaia uses the computer's own network. With Docker Desktop it stays inside
the container, and the script checks the other two ports before it starts
anything.

## Cloud-init (rented servers)

SPEC-601. For a server you rent rather than a machine you already own —
Hetzner Cloud, DigitalOcean, or similar — the vehicle is
[`cloud-init.yaml`](cloud-init.yaml): paste the whole file into the
provider's server-creation user-data field (Hetzner Cloud calls it "Cloud
config"; DigitalOcean calls it "User data"; the file is about 5 KB and
downloads the installer when the server starts), fill in one setup code
first, and the server finishes its own setup with no
terminal session needed: a few minutes after boot, open
`http://<server-address>:8420/`, enter the code and click "Connect with
Tailscale" — a one-time setup page (SPEC-605,
[`setup-page.py`](setup-page.py)) joins the server to your tailnet and
closes itself. The page waits 30 minutes for the code, so have the Tailscale
account and app ready before creating the server; each step on the page then
gives it 30 minutes again, and it shows how long it stays open. Missed it?
Restart the server from the provider's control panel: until the setup has
finished once, every start runs it again (a cloud-init per-boot script) and
opens a fresh page with the same code; afterwards a start leaves it alone. Prefer a key? Fill in
`TAILSCALE_AUTH_KEY` instead and no page is shown. A server made this way is
new, so the file also secures it (`PALAIA_SECURE="yes"`, see "Securing a new
server" below; `PALAIA_SECURE="no"` leaves it as the provider made it). Your
own account and key (`PALAIA_HARDEN_USER`, `PALAIA_HARDEN_KEY`) go in only
together; without a key both stay empty and SSH keeps password login for now.
It names the image's initial account as the provider's
(`PALAIA_HARDEN_PROVIDER`): cloud-init's default user when that account exists
(root included), else root when there is no person's account. When that is not
clear, it guesses nothing: it makes no own account and key and secures the
rest. It keeps securing and install apart: securing that did not finish runs
again at the next start, the install does not. The onboarding page's "A cloud server in three steps"
section shows the same file with a copy button; this is the file it copies from — never a second,
hand-typed one.

**Already have a server?** cloud-init only ever runs on a machine's *first*
boot, so pasting `cloud-init.yaml` into a box that is already running does
nothing. For that case the universal installer
[`get-palaia.sh`](get-palaia.sh) — served at `get.palaia.ai` — does the same
install over SSH (Docker, Tailscale and the hardened container, reachable on the
tailnet only), ending at the identical hub. The setup file in fact runs this same
installer. On the server:

```bash
curl -fsSL https://get.palaia.ai | sh
```

Plain POSIX `sh`, so `| sh` and `| bash` both work, on a fresh server and on
one that already runs Docker or is already on your tailnet (both are kept).
`PALAIA_TS_HOSTNAME=<name>` names palaia in your tailnet (default `palaia`); a
server already on a tailnet keeps the name it has there. Without a key it opens the same one-time setup page and prints its address
and code (or uses `PALAIA_SETUP_CODE`). The page then offers **cloud access**:
Tailscale Funnel forwards palaia's *cloud entry* — the AI-connection routes
only, never the dashboard or its API — so ChatGPT and Claude reach the hub over
HTTPS; if your tailnet has not allowed Funnel yet, the page shows Tailscale's
own "allow" link, and "Keep it private" skips the step (`PALAIA_CLOUD=0` skips
it up front). Either choice holds for later runs and the update button until a
run with `PALAIA_CLOUD=1`; the installer keeps it in `/etc/palaia/install-choices`.
Keeping it private sets up no cloud access and turns none off that was set up
before (the installer says so): palaia's dashboard decides who gets in, and
**Private** under Settings › Access & sign-in keeps AI apps on the internet out. It installs the newest release (`:stable`); while there is
none yet, the newest test version (`:beta`), and it says so in one line.
`PALAIA_CHANNEL=beta` installs whichever of the two is newer; the check
(`PALAIA_CHECK=1`) names the image it would install. The command above
needs nothing added. Other options are listed in the script header.

The install runs on the server on its own, as root in a service of its own
(`systemd-run`; `setsid` where systemd is missing): closing the window or SSH
session that started it, a dropped connection or a laptop going to sleep does
not stop it. The command shows its progress while it runs, and the same lines
go to `/var/log/palaia-install.log` (root only). Run the command again while an
install is still running and it starts no second one: it shows the running
one's progress from its start and ends with it, with its exit status. A setup
page that an earlier, stopped run left open is closed for a fresh one.

**Next to other services** (issue #706). On a server that already runs other
things, palaia moves aside, never they. It shares Docker and the server's
Tailscale connection and name (never `tailscale up --reset`), adds only Serve
and Funnel entries of its own, leaves SSH, the firewall, accounts and updates as
they are (an active `ufw` gets only the setup page's port, while that page is
open), and never stops, resets or deletes anything else. To see first what it would do, run the check; it only
looks and changes nothing:

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

It lists palaia if it is there already (and its data), other containers and
listening programs, Tailscale with its name and its other Serve or Funnel
entries, the firewall, and what that means for palaia: the port it would use,
its address, its cloud address, and the options to add (its `options:` line).
The install looks at the same things before it starts and again at the end,
and its last lines say whether the other services are as before, naming any
that are not. Ports: another program, another container or a Tailscale Serve
entry on palaia's port (`PALAIA_INSTALL_PORT`, default 8420; its cloud entry
`PALAIA_CLOUD_PORT`, default 8422) stops the install before the hub starts,
with its name and a free port to run the line again with; a Serve entry on the
tailnet's port 80 keeps the port number in palaia's address. A run on a server
that has palaia keeps the ports it was installed with. Cloud access uses
Funnel's port 443, or 8443 or 10000 when another entry has 443 (the address
then ends in that port and the installer says why), and is skipped when all
three are taken. A container with palaia's name (`palaia`, or `palaia-addons`
for its add-ons; `PALAIA_CONTAINER_NAME` sets the first) that palaia did not
start is never removed: the check says so, and the install stops before any
change, with the one command that solves it.

**Update or start fresh.** Running the line again updates palaia and keeps
its data. The installer also sets up the host updater behind the dashboard's
**Update now** button — see [The update button](#the-update-button-installer-and-pi-image). `PALAIA_FRESH=1` starts from scratch instead: it stops palaia, backs
up its data volume to `/var/backups/palaia/` (palaia's own backup, written by
the image just pulled: a `tar.gz`, or an encrypted `.zip` once a backup
password is set or palaia stores credentials; only root can read it. Before
it is written the installer checks that palaia's user can read every file of
the data and that an encryption-capable image writes it; afterwards it is
read back to its end with the hub's own check, `palaia_hub/backup_check.py`,
and synced to the disk before anything is deleted), then deletes
palaia's container and its data volume, and nothing else; if the backup
fails, nothing is deleted and palaia runs on. A data folder instead of a
volume is refused before anything changes. The backup restores like any
other (see the docs' "Back up and restore").

A key instead of the page: put the auth key in a file only root can read and
pass `PALAIA_TSKEY_FILE=/path`. Tailscale reads it from there
(`tailscale up --auth-key=file:…`), so the key is never a command-line argument,
and the installer deletes the file afterwards — on success, failure or
cancellation. (`PALAIA_TSKEY` still works but leaves the key in your shell
history.)

What it does, in order: installs Docker and Tailscale if they are missing,
joins your tailnet (unless the server is on one already), sets up cloud access
if you allowed it, then starts the hub with the exact hardening flags
[`install.sh`](install.sh) uses (`--security-opt no-new-privileges:true
--cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run` — never a forked copy of
that list, checked by `server/tests/deploy/test_cloud_init.py`'s drift test).
The dashboard port is published on the tailnet address only (8420, and port 80
there too when it is free — see "Opening it by name" below), plus two
loopback-only ports for a tunnel on the server itself: `127.0.0.1:8422`, the
cloud entry, and `127.0.0.1:8420`, the whole hub (for the deliberate "open"
mode; it leads to a listener of its own in the container, 8423, which takes the
caller's address from the tunnel). An active `ufw` stays exactly as it is: the hub needs no rule there,
since Docker forwards its ports to the tailnet address before `ufw` sees them.
An inactive one is switched on only when a new server is secured (below) or
with `PALAIA_FIREWALL=on`, SSH let in first. The installer counts as done only when the hub's own health check answers
through the container's front door; otherwise it prints the hub's last log lines.
The hub is reachable from your own devices on the tailnet and nowhere else;
with cloud access on, the internet sees the AI connection only.

**Backup folder** (issue #1057). The installer and the Pi image give the hub
a folder of the server for the backups it writes by itself:
`/var/lib/palaia/backups/<container name>` (`…/palaia` by default, always on
the Pi), mounted as `/backups`. A backup target with `path: /backups` in
`config.yaml` then works with `keep_last` as on Compose. palaia configures no
target by itself (`config.yaml` has none by default, see
`server/src/palaia_hub/config.py`); the folder is only there to be used. It is
created when missing, owned by uid 1000 (the hub's user) with mode `0700`; one
that exists stays as it is, owner included, so a drive or network share
mounted there is never changed. One folder per container name, because
`keep_last` deletes every palaia backup file in its folder beyond that number.
The installer mounts it on every run, so the update button (which runs the
installer of the new release) brings it to existing installs; it starts the
hub without it, with a warning, if the folder cannot be created. On the Pi,
`palaia.service` creates it before every start (`ExecStartPre`); Pi images of
`3.0.0-rc17` and older lack it, since their updates change only the image, not
the unit.

**Securing a new server** (issue #823). Whoever sets palaia up on a server that
ran nothing before relies on palaia for its safety. The check's `server:` line
says whether a server is new: only SSH and the system's own services; no
firewall on, and `ufw` (on or off, or its files left behind) as its package
ships it; no account besides the provider's; SSH as the system ships it (the
cloud image's `60-cloudimg-settings.conf` and cloud-init's `50-cloud-init.conf`
only with exactly what the image or cloud-init write there); no container and
no web server. Anything else is "already set up" (left as it is) or "not sure"
(counts as set up unless you say it is new); palaia's own traces never count.
No provider web console is assumed anywhere. On a new server the install guide
asks once and, after a yes, runs the installer's steps (`PALAIA_HARDEN=<step>`,
each safe to run again), each and the install through the provider's login
(your own account's `sudo` asks for its password):

1. `prepare` — your own account (`PALAIA_HARDEN_USER`, with sudo) with the
   public key from your computer (`PALAIA_HARDEN_KEY`; the two go only
   together), also put on the provider's account, which stays; automatic
   security updates (`unattended-upgrades`); fail2ban against password
   guessing; `ufw` on, letting in only `tailscale0`, Tailscale's port
   `41641/udp` and SSH. palaia records that the firewall is its own before it
   changes anything, so a run that stopped halfway goes on where it stopped; it
   never resets `ufw`. A rule someone adds to it later stays, and `prepare` run
   again and `PALAIA_CHECK=1` name it, as they name a default that lets in what
   no rule turns away and rule files changed from how `ufw` ships them. It
   counts as done only once all of this is in place. An
   `ufw` that is off but not as its package ships it (rules, before/after rules
   or settings someone made) stops it before any change. You set the account's
   password in a password window (`setup-key.sh --password <account>`, handed
   to `chpasswd` over the login; nothing stores it).
2. `keyonly` — once `prepare` is done, that account has a password and it
   logged in with its key: writes
   `/etc/ssh/sshd_config.d/00-palaia-hardening.conf` (it sorts before the
   cloud image's `50-cloud-init.conf`, so its values win:
   `PasswordAuthentication no`, `KbdInteractiveAuthentication no`,
   `PermitRootLogin no`, or `prohibit-password` when the provider's account is
   root), checks what SSH would really use with `sshd -T -C` for your account,
   the provider's and root, from a tailnet address and a public one, and
   reloads SSH. A `Match` block that can let passwords back in stops it before
   any change; anything failing takes the drop-in out again. SSH stays open to
   the internet, by key only.

Then the guide asks once whether SSH should stay reachable from the internet
with your key, and recommends keeping it: if Tailscale ever fails, your key
still gets you in. No opinion keeps it. Only to close it:

3. `close` — only after `keyonly`, with SSH still as it left it, `ufw` holding
   exactly palaia's rules and default policy (anything else, or no answer from
   `ufw`, stops it), a login of your account over Tailscale, and nothing else
   listening on a public address: saves the firewall, arms an undo timer
   (`palaia-harden-undo.timer`, 10 minutes, also after a reboot), takes SSH out
   of the firewall and checks that exactly palaia's rules without SSH are left.
   Anything failing puts the firewall back. Only then it marks sshd's log: only
   a login after that mark, on a connection made after it, counts.
4. `confirm` — after such a login over Tailscale, with SSH and the firewall
   still as `close` left them: the undo goes. Without it, the timer (`undo`,
   which runs before anything that asks Docker) puts the firewall back as
   `close` found it (SSH open to the internet, key only), and ends only once
   that is done; a failed or hung run is retried every minute.

**Without a key** (no terminal on your computer, or the setup file without a
key) only `prepare` runs, without an account: automatic updates, fail2ban and
`ufw` letting in only SSH and Tailscale. SSH keeps password login, so anyone on
the internet can still try to guess the password; nothing closes. Finish it
later from a computer with a terminal: `prepare` with your account and key,
then `keyonly`.

palaia's AI-tools helper then runs as its own system user. Afterwards you log
in as your account with your key, over the internet or, if you closed SSH, over
Tailscale only. `/etc/palaia/hardening` records how far securing got. Without
a yes, nothing of this happens and SSH stays open to the internet.

**Opening it by name** (issues #619, #620). The installer's last line and the
setup page's "Done" screen give palaia's address on the tailnet as a name, not
a number. With MagicDNS on (the default for Tailscale networks created since
October 2022) that is the
machine's tailnet name — the one given with `PALAIA_TS_HOSTNAME` (default
`palaia`), or `palaia-1` when the name is taken; a server that was on the
tailnet before keeps its own. The installer also publishes the hub on port 80 of the tailnet address
(`-p <tailnet-address>:80:8420`, next to `:8420`), so the address is
`http://palaia/`; the full name (`palaia.<tailnet>.ts.net`) is printed
next to it. Docker forwards the port in the kernel, so each caller keeps its
own tailnet address (see the next paragraph) and the container needs no
extra permission for it. It does so only when nothing listens on port 80 there
yet (checked with `ss` before the start; a listener on every address counts,
one on another single address such as `127.0.0.1:80` does not, and a Tailscale
Serve or Funnel entry on port 80 counts too). When port 80 is
taken, the address keeps its port (`http://palaia:8420/`) and the installer
says why; with MagicDNS off it is the tailnet IP and port, with the reason too.
The boot unit below starts the same container, so the publish survives reboots.
Open that address for the first sign-in: palaia issues its sign-in for the
address it was first set up at.

**Another name** (issue #701). Only on a server palaia joined to the tailnet
itself: one that was on it before keeps its name, since other services are
reached by it (the installer never renames it). And only before palaia's
browser setup has finished: once cloud access is on there, its sign-in is tied
to the address, and palaia's stale Funnel entry would push the new name's cloud
address to another port. On the server, in this order:

1. `sudo tailscale funnel status` lists the Serve and Funnel entries. Find
   palaia's own: the one that forwards to `http://127.0.0.1:8422` (palaia's
   cloud entry; the `PALAIA_CLOUD_PORT` it was installed with instead of
   8422). Every other entry belongs to another service and stays.
2. Only if palaia has one: `sudo tailscale funnel --https=<port> off`, with the
   port its address ends in (443 when it ends in none). That removes every
   entry on that port, so if another service has one there too, stop: rename
   nothing.
3. `sudo tailscale set --hostname=<name>`, then the installer line again.

**Each device keeps its own address** (issue #621). Tailscale marks every
packet it forwards from `tailscale0` and masquerades marked packets on the way
out (its subnet-router SNAT, on by default). Whenever its rule comes before
Docker's in the forward chain — after every restart or update of `tailscaled`
— the hub would see every device as the Docker bridge's address, and its limit
on failed sign-ins would count all of them together. The installer therefore
writes `/opt/palaia/tailnet-source-palaia.nft`, an nftables table of its own
(`ip palaia_source_palaia`) that clears Tailscale's mark for palaia's published
ports on the tailnet address only, and loads it now and at every boot with
`palaia-tailnet-source@palaia.service`. Tailscale's settings stay as they are,
and so does everything else it forwards: an exit node or subnet routes on the
same server still get its SNAT. The installer adds the `nftables` package if
`nft` is missing; when it cannot, it says so and goes on.

**Where the data lives.** Same as the installer and the one-liner
install: the `palaia_home` named Docker volume, holding everything under
`/data` (config, vault, index). Nothing about running the hub this way
changes where or how that volume is managed — `docker volume inspect
palaia_home` and `docker exec palaia ls /data` work exactly as they do
there. For a backup, use palaia's own (see **Backing up.** below), not a
copy of the volume.

**Updating.** The file runs its install step only until it has finished
once. It installs with `get-palaia.sh`, so the server updates like every
installer install: **Update now** in the dashboard's update notice or
Settings › Updates. Where that button is missing, the dashboard shows the
one line to run on the server (over the tailnet with SSH, or the
provider's console), `curl -fsSL https://get.palaia.ai | sh` with this
install's options; nothing here needs re-pasting.

**Reboots.** The container is bound to the server's tailnet address, so
after a reboot it can only start once `tailscaled` has that address. The
installer adds a systemd drop-in that starts Docker after `tailscaled`
(issue #400). The address can still arrive later, when Tailscale's control
server is slow to answer at boot; Docker's start then fails ("cannot assign
requested address") and Docker does not try again — `--restart
unless-stopped` restarts a container that exits, not one that never
started. A failed start can also leave the container detached from its
network, so a plain `docker start` would run it without its ports. The
installer therefore also enables
`palaia-start-on-tailnet@palaia.service`: it waits for the address,
attaches the container to its network again if needed and repeats that one
failed start, and leaves a running container, or one you stopped yourself,
alone (issue #614). A minute of "connection refused" right
after a reboot is the server still starting, not a broken install;
`journalctl -u palaia-start-on-tailnet@palaia` shows when the unit
started palaia.

**Backing up.** palaia's own backup, from the server itself (over the
tailnet, or a provider console), any time:

```bash
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

With a backup password set, the file is an encrypted `.zip`: write
`palaia-backup.zip` in all four places. Don't archive the data volume
itself with `tar`: such an archive holds the secret store and its key
unencrypted, even when a backup password is set. The dashboard's
**Download backup** writes the same file as the command above; restoring
it is described on the docs site's "Back up & restore" page.

**The one thing cloud-init cannot prove by itself.** Everything above is
checked in CI at the file level — the config parses
(`cloud-init schema --config-file`), its `docker run` flags never drift
from `install.sh`'s, the one placeholder stays the only one. Whether a
real, freshly created VPS actually finishes this and serves the wizard is
inherently something only booting a real server proves — the same
reasoning as this file's "Manual verification" section above, applied to
a cloud instance instead of a local VM. That is an owner action, not
something CI claims:

- [ ] Create a server on a real provider (Hetzner Cloud, DigitalOcean, or
      similar), pasting `cloud-init.yaml` with a setup code filled in
      into its user-data field; finish the setup page at
      `http://<public-address>:8420/`.
- [ ] Wait for the server to finish booting (a couple of minutes is
      typical for the package installs plus image pull).
- [ ] From a device already on the same tailnet, open the address the
      setup page showed (`http://palaia/` with MagicDNS on) and
      confirm the setup wizard loads.
- [ ] Confirm the same address is *not* reachable from a device that is
      not on the tailnet (e.g. a phone on mobile data).
- [ ] If anything above did not come up, `/var/log/cloud-init-output.log`
      on the server (reachable over the tailnet, or the provider's own
      console) has the full log of what ran.

## AI tools on the server (SPEC-701)

palaia can tidy up with an AI command-line tool you have on the server —
Claude Code, Codex, Antigravity or Grok — signed in with your own
subscription. The hub's container cannot see or start programs on the server
(it is read-only, has no capabilities and no Docker socket), so the installer
adds a small **helper** next to it. You install and sign in to the tools from
the dashboard (Settings › AI tools); the tools keep their own sign-ins, and
palaia never reads, copies or stores them.

- **Who gets it.** `get-palaia.sh` installs it by default and says so in one
  line; `PALAIA_NO_AI_TOOLS=1` skips it, also on later runs and updates until
  a run with `PALAIA_NO_AI_TOOLS=0`. It needs systemd and `python3` 3.9 or
  newer (installed with apt when missing); without them the installer says so
  in one line and goes on. The Pi image ships it (see
  [`pi-image/README.md`](pi-image/README.md)). **Compose, `docker run` and
  app-store installs have no helper:** there palaia uses an AI provider's API
  key (Settings › Model), which works on every install.
- **Which user it runs as.** Never root. When you ran the installer as
  yourself (`curl … | sh`, or `sudo` from your own account), it runs as you,
  so the tools you already installed and signed in to are found. When only
  root ran it (cloud-init, a root shell), it runs as the system user
  `palaia-tools`, home `/var/lib/palaia-tools/home` (only that user may enter
  it); tools installed from the dashboard land there. A run as root alone (the
  update button's, a root shell) keeps the user the run before chose; a run
  with `sudo` from another account moves the helper to that account. On a
  server palaia secures (issue #823) it always runs as `palaia-tools`,
  whoever ran the installer. When that moves a helper that ran as your
  account, the installer installs the tools from your home again for
  `palaia-tools`; your sign-ins stay with your account (palaia never reads
  or copies them), so the end of the install and the dashboard (Overview,
  Settings › AI tools) name the tools to sign in to again (issue #826).
- **How the hub reaches it.** A Unix socket, `/var/lib/palaia-tools/helper.sock`
  (systemd `palaia-tools.socket`, which starts `palaia-tools.service` on the
  first request): no TCP port, nothing on the network. The socket belongs to
  uid 1000, the hub's user in the image, with mode `0600`, and the helper also
  checks the caller's uid. The container gets the folder read-only
  (`-v /var/lib/palaia-tools:/palaia-tools:ro`) together with
  `PALAIA_TOOLS_SOCKET` and `PALAIA_TOOLS_HUB_URL=http://127.0.0.1:<port>`, the
  address the tools use to reach palaia from the server (the installer
  publishes it on loopback in every setup). Container posture unchanged.
- **What it can do.** Only five requests: list the tools, run one session of a
  tool with a fixed command line, run a tool's official installer, run a
  tool's own sign-in (or sign-out) in a terminal shown in the dashboard, and
  check whether a tool's network route works. Its log
  (`journalctl -u palaia-tools`) names the request, tool, duration and outcome,
  never prompts or output.
- **Where it comes from.** The helper (`/usr/local/lib/palaia/palaia-tools-helper.py`)
  and its two units (`/etc/systemd/system/palaia-tools.{socket,service}`,
  templates in [`tools-helper/`](tools-helper/)) are copied out of the image
  the installer has just pulled, so they always match the hub. Running the
  installer again replaces them and restarts the helper.
- **Removing it.** Run the installer again with `PALAIA_NO_AI_TOOLS=1`: it
  removes the units and the helper and starts the hub without the mount. The
  tools and their sign-ins stay in the user's home; to remove those too, use
  each tool's own uninstall, or for the system user `sudo userdel -r
  palaia-tools`.

## What's in the image

Multi-stage build (`Dockerfile`):

1. **web-build** — builds `v3/web` (Vite) into a static `dist/`. Built once,
   on the build machine, and copied into both the amd64 and the arm64 image
   (it is platform-independent).
2. **hub-build** — installs the `palaia` package from the `v3` uv
   workspace into a venv, `--no-dev`.
3. **runtime** — `python:3.12-slim` + `nginx-light` as the single public
   entry point. nginx serves the built dashboard as static files and
   reverse-proxies `/api/*` and `/mcp/*` to the hub, which binds only to
   `127.0.0.1` inside the container (`PALAIA_HOST`/`PALAIA_PORT`, internal —
   not the port you publish). Runs as a non-root user (`palaia`).

No embedding models are baked into the image. The hub downloads its model
(about 90 MB for the default) from Hugging Face the first time it needs it,
into the `/data` volume, and loads it from there after every restart:

| Folder | What is in it | Set elsewhere with |
|---|---|---|
| `/data/models/fastembed` | the model files | `FASTEMBED_CACHE_PATH` |
| `/data/models/huggingface` | the Hugging Face download client's working files and logs | `HF_HOME` |

Outside a container both folders sit in the hub's data folder
(`PALAIA_HOME`) the same way. If you set either variable, palaia uses your
folder; it has to be writable for the hub. The hub log names the folder when
it loads the model ("loading embedding model … from …"). Backups leave both
folders out: a restored hub downloads the model again on first use.

## Importing memory from another tool (issue #739)

Most exports go in through the dashboard: **Memories › Import** takes a zip
or one export file of up to 8 GB (issue #782), uploads it in chunks to the
data volume (`/data/import-jobs/`), checks the free disk space first, shows
what would be created and what cannot be taken, and imports on your go. The
import runs as a job of the hub: closing the browser stops nothing, a
restart or update of the container resumes it without duplicates, and its
end is reported in the notifications. A connected AI tool can do the same
through import sessions (see
[`docs/import-mappings.md`](../docs/import-mappings.md#ways-to-run-an-import)).
Without the dashboard, run the `palaia import` command inside the
container. It reads a zip, so zip a folder export first.

```bash
# 1. Find the folder of the memory to import into (one name/path pair per memory).
docker exec palaia cat /data/vaults.yaml

# 2. Copy the zip into the data volume. Streaming it through `docker exec`
#    writes it as the hub's own user, which can read and later delete it.
docker exec -i palaia sh -c 'cat > /data/import.zip' < export.zip

# 3. Check first: what would be created, and what cannot be taken and why.
docker exec palaia palaia import auto /data/import.zip --vault /data/vaults/work --dry-run

# 4. Import, then delete the copy.
docker exec palaia palaia import auto /data/import.zip --vault /data/vaults/work
docker exec palaia rm /data/import.zip
```

`auto` detects the source from the files; name it instead (`v2`,
`basic-memory`, …) when the check says the files fit more than one.
`palaia import --help` lists the sources this image knows. With compose,
`docker compose exec -T hub …` (from the folder with the compose file) does
the same as `docker exec palaia …`; `-T` lets step 2's `<` through. The `<`
needs a Linux or macOS shell; on Windows, run the steps in WSL.

The hub can keep running: the command writes into the same memory folder
the hub serves, and the hub picks the new notes up like any other change
to the folder. Running the import again is safe; everything imported before
is skipped. The import writes only into `imported/<source>/` (and `inbox/`
for items meant for review) and changes nothing already in the memory.

> The steps above are checked against a local `palaia serve`, not yet
> against the container itself.

## mDNS (`http://palaia.local:8420`)

The container runs a small announcer (`mdns_announce.py`, python-zeroconf)
that advertises `palaia.local` via mDNS, so the hub opens at
`http://palaia.local:8420/` from other devices on the same network — the
way Home Assistant's container opens at its host's name and `:8123`. The
port stays: the container runs as a non-root user with every capability
dropped, so it cannot listen on port 80 of the machine's own network
(issue #620 tracks a forwarder outside the container where that is
possible, e.g. the Pi image).

- **On Linux the container runs on the host network** (`--network host` in
  the Quick start command, `network_mode: host` in `docker-compose.yml`).
  Docker's default bridge network does not forward multicast traffic, so an
  announcement made from a bridge-network container reaches nothing outside
  it. On the host network the container sees every interface of the
  machine; the announcer advertises only its local-network addresses
  (never a Docker bridge, a virtual machine bridge or a VPN/tailnet
  address), only on those interfaces, and checks them again every half
  minute, so a network that comes up after the container, or a new DHCP
  address, is picked up without a restart. Most desktop systems and phones
  resolve `.local` names out of the box; some routers block mDNS between
  separate networks (VLANs, guest Wi-Fi).
- **The host network changes nothing about what is reachable:** port 8420
  answers on the machine's addresses exactly as `-p 8420:8420` made it
  answer; the hub's own port (8421) stays on loopback; and
  `PALAIA_CLOUD_BIND=127.0.0.1` keeps the cloud entry (8422) on the
  machine's loopback address, as the installer and compose publish it on
  the bridge network.
- **Not possible on Docker Desktop** (macOS/Windows): it runs containers
  inside a VM, so even `--network host` doesn't put the container on your
  actual network. Use its command under [Quick start](#quick-start) and `http://localhost:8420/`.
- **Always-available fallback:** the entrypoint prints the reachable
  `http://<ip>:<port>/` URL to stdout/stderr on every start (`docker logs`),
  and the mDNS announcer logs which addresses it advertises, or that it
  has none yet. Nothing about first-run depends on mDNS working.

`PALAIA_MDNS_ENABLED=0` disables the announcer entirely (e.g. for a headless
CI smoke test, or a host where mDNS is administratively blocked).

## Updates (SPEC-501)

A container cannot portably replace itself, and this SPEC does not
pretend otherwise. What it does ship:

- **The update channel** (amendment 2026-12-09) — the user's own setting,
  `update_channel` in `config.yaml`, changed in the dashboard's Settings ›
  Updates: `stable` ("Releases only", the default) or `beta` ("Test
  versions too"). It takes effect on the next check, without a restart.
- **The check.** `GET /api/update/check` compares this hub's own version
  against the newest version on its update channel, read from the
  `org.opencontainers.image.version` annotation of the channel tags' GHCR
  manifests (see `v3/server/src/palaia_hub/update.py`). On `stable` it
  reads `:stable` and offers final releases only; before the first final
  release there is no `:stable` and the answer is "up to date, no release
  yet". On `beta` it reads `:stable` and `:beta` and offers whichever is
  newer by SemVer precedence. A tag that answers 404 counts as not
  published. Three states only: `up_to_date`, `update_available`,
  `cannot_check` — an offline hub reports `cannot_check`, never an error
  page. An `edge` image is never version-checked. The dashboard's "Update
  available" banner and Settings › Updates are driven by this endpoint.
- **The update button** (amendment 2026-12-09). Installer and Pi installs
  carry a small host updater that watches the `host/` folder of the data
  volume (`/data/host` in the container; the hub creates it at start).
  When `host/updater.json` is there, Settings › Updates offers *Update
  now*: the hub writes `host/update-request.json`
  (`{"action": "update", "version", "request_id", "requested_at"}`,
  atomically) and shows the updater's progress and result from
  `host/update-status.json`, also after its own restart. Nothing listens
  on a port. The hub refuses a request that is not the update it offers
  right now, and while one is waiting or running; the updater checks
  every request again on its own. The same service backs the dashboard
  routes (`GET /api/update/status`, `PUT /api/update/channel`,
  `POST /api/update/install`) and the admin tools over MCP:
  `v3/server/src/palaia_hub/update_service.py`. The dashboard's update
  banner has the same *Update now* (one shared flow,
  `v3/web/src/routes/settings/updateFlow.ts`).
- **Old images** (issue #1397). Once an update of palaia runs, the installer
  and the Pi's updater delete the images earlier updates left
  (`remove_old_images` in `palaia-updater.py`). The image that ran before
  stays for going back. Another one goes only when all its names are
  `ghcr.io/byte5ai/palaia`, no container uses it, running or not, and it is
  older than the one that runs now. The add-on supervisor does the same after
  an add-on's update, for palaia's own add-ons only. Compose and app-store
  installs keep their images: whoever runs those tools decides.
- **Without the updater** (issue #822) the banner and Settings › Updates
  show plain words and the one command that installs the update on this
  kind of install, with a copy button
  (`palaia_hub.update.update_guidance`). The kind comes from
  `PALAIA_INSTALL`, which `get-palaia.sh` (`installer`), the Pi image's
  `palaia.service` (`pi`) and the documented `docker run` commands and
  `install.sh` (`docker`) set, or from `PALAIA_DEPLOYMENT` (`compose`, the
  app stores). Not `PALAIA_DEPLOYMENT` for the first three: the installer
  and the documented commands also start palaia 3.0.0-rc15 and older,
  which refuse a `deployment` value they don't know; `PALAIA_INSTALL` they
  ignore, and so does this palaia when its value is new to it. What each
  kind gets:
  - `installer`: `curl -fsSL https://get.palaia.ai | sh`, with the
    install's own options (`PALAIA_INSTALL_OPTIONS`, from the installer;
    never a key or code) and `PALAIA_CHANNEL=beta` for a test version. It
    also installs the updater.
  - `pi`: the updater's own steps as one line (pull the version, pin it in
    `/etc/palaia/palaia.env`, restart `palaia` and `palaia-addons`), then
    `palaia-updater-setup`, which turns the button back on.
  - `docker`: `docker pull` of the offered tag, `docker rm -f palaia
    palaia-addons`, and the Quick start pair with that tag — the Linux
    form as one command chained with `&&`, so a failed download leaves the
    running palaia alone; the Docker Desktop one (when `PALAIA_CLOUD_BIND`
    is not `127.0.0.1`) as two steps, the download first, since Windows
    PowerShell has no `&&`. Without `PALAIA_CLOUD_HOST_PORT` (started
    without the cloud entry's port) a step in between checks that port
    8422 is free. `install.sh` sets `docker` only when it runs
    that pair as written (name, ports, volume and image).
  - `compose`: a `sed -i.bak` that sets both palaia images in
    `docker-compose.yml` to the offered tag, a check that `docker compose
    config --images` resolves every palaia image to exactly that tag (a
    variable or a digest pin stops it before the download), then `docker
    compose pull && docker compose up -d`. Windows has neither `sed` nor
    `awk`, so the guidance also carries `windows_commands`: the same check
    in PowerShell (5.1 and 7, without `&&`) for a file whose tag the user
    set by hand, then the download and, only once it worked, the restart.
    It compares the tags case-sensitively, as the `awk` check does, and
    fails (`throw`) on a refusal or when compose cannot read the file.
    `palaia update` prints that form when it runs on Windows; the command
    itself runs there too, without the rest of the CLI.
  - App stores: the store's name; it updates palaia.
  - `unknown`: the update section of the install guide.
- **`palaia update`** — the compose helper (deliverable #4): edits
  the pinned image tag in a compose file to a different channel
  (`--channel stable|beta`) and prints the one line that installs it:
  ```bash
  palaia update --channel stable --file docker-compose.yml
  docker compose -f docker-compose.yml pull && docker compose -f docker-compose.yml up -d
  ```
  Every compose call in the printed line names the file the command read
  with `-f`: the one given with `--file`, else `docker-compose.yml`, so a
  `COMPOSE_FILE` in the environment or a `compose.yaml` next to it cannot
  send the download and restart to another project. With `--channel`, the printed line first checks that compose
  resolves every palaia image to that channel; a file whose palaia image
  is a variable, carries a digest or has no tag is refused and left
  unchanged. It never runs that line itself.
- **Watchtower.** The image carries
  `com.centurylinklabs.watchtower.enable=true`
  ([label docs](https://containrrr.dev/watchtower/container-selection/))
  for operators already running Watchtower with `--label-enable` — palaia
  itself never runs or assumes Watchtower.
- **App stores.** Umbrel/CasaOS/Runtipi/TrueNAS SCALE each have their own
  update button — a store deployment's dashboard banner points at that
  store by name instead of showing the compose helper (see
  `v3/deploy/stores/`).

### The update button (installer and Pi image)

The hub's container has no Docker socket, so it cannot replace itself.
Installs made with `get-palaia.sh` and the Raspberry Pi image get a small
**host updater** instead (SPEC-501 amendment 2026-12-09, issue #783):
[`palaia-updater.py`](palaia-updater.py), installed as
`/usr/local/lib/palaia/palaia-updater` with two systemd units
([`pi-image/systemd/palaia-updater.path`](pi-image/systemd/palaia-updater.path)
and [`palaia-updater.service`](pi-image/systemd/palaia-updater.service)).

- **How it is started.** The hub writes `host/update-request.json` into its
  data volume (`/data/host/` in the container; on the host the volume's
  folder, found with `docker volume inspect` or the `PALAIA_VOLUME` path).
  `palaia-updater.path` watches that file and starts the one-shot
  `palaia-updater.service` as root. Nothing listens on a port.
- **What it accepts.** Exactly
  `{"action": "update", "version": "<semver>", "request_id": "<uuid4>", "requested_at": "<ISO-8601 UTC>"}`.
  The version must be published as `ghcr.io/byte5ai/palaia:<version>` and
  newer than the running one (the hub's own version order). Anything else is
  rejected, and nothing changes. A request that arrives while an update runs
  is rejected too.
- **What it does.** On an installer install it downloads that release's
  installer (`https://get.palaia.ai/v3.<version>/install`) and runs it with
  `PALAIA_IMAGE` pinned to the version and the options the install was made
  with (container name, `PALAIA_NO_TAILSCALE`, `PALAIA_CLOUD`, the tailnet
  name and login server, the data folder; never a key or setup code). That is
  the installer's own update path: data, ports, tailnet name and cloud access
  stay. On the Pi it pulls the image, writes `PALAIA_IMAGE=…` into
  `/etc/palaia/palaia.env` (read by `palaia.service` and by
  `palaia-addons.service`, the add-on supervisor, which runs the same
  image) and restarts both; it counts as started only when both run the
  new version and the hub answers. Before that restart it brings the
  helper for the AI tools to the new version, as the installer does:
  `palaia-tools-helper.py` and its units `palaia-tools.socket` and
  `palaia-tools.service` come out of the new image
  (`/usr/share/palaia/tools-helper/`), the service rendered for the
  helper's user that `tools_helper` in `/etc/palaia/updater.conf` names,
  each written to a new file renamed into place (a link there is neither
  followed nor replaced: the update then changes nothing); then
  `systemctl daemon-reload`, the running helper stops and its socket
  restarts. An image without a helper leaves the one there. In the same
  way it replaces itself: the program, `/etc/palaia/updater.conf` and its
  units `palaia-updater.path`, `palaia-updater.service` and
  `palaia-updater-setup.service` come out of the new image
  (`/usr/share/palaia/pi-updater/`, where `updater` in `updater.conf`
  names their places; the path unit rendered with `host_dir`), but only a
  program that compiles and a configuration of kind `pi`. The run under way
  keeps the program it started with (Python has read it whole); the next
  run is the new updater. A changed path unit is restarted after the
  reload. The updater of a Pi flashed with an image before `3.0.0-rc23`
  has none of this: on that Pi every update, the first to `3.0.0-rc23` and
  every later one, swaps only the container, and helper and updater stay
  those of its image.
- **When it fails.** A failed download or pull changes nothing. If the new
  version does not start, it goes back to the one that ran before (the
  installer again with the previous image's digest; on the Pi the previous
  environment file and the previous helper, updater and units). On the Pi
  every failure after the first replaced file ends that way: a file that
  cannot be written (a full disk), a `systemctl` step that fails, a helper
  socket or path unit that ran before and does not run any more, or a stop
  of the updater. The old files are kept next to the new ones
  (`.palaia-updater-old-*`) until the update is through and come back by a
  rename, which needs no free space and no log. Units that ran before are
  started again even if the update left them stopped or failed; units that
  were off stay off. When systemd does not answer which of them run, the
  update ends before it changes anything.
- **What it reports.** Progress and result go to `host/update-status.json`
  (`running`, `done`, `failed` or `rejected`, the versions, one plain
  sentence and the last log lines), which the dashboard shows. Every end
  of a run leaves `done`, `failed` or `rejected` there, never `running`:
  a stop (`systemctl stop`, shutdown, time limit) is caught and written as
  `failed`; after a kill or crash the unit's `ExecStopPost` step
  (`palaia-updater finish`) does it; and the service also runs once at
  boot, which closes an update cut off by a power loss. The hub can then
  ask again.
  `host/updater.json` (`{"kind": "installer" | "pi", "updater_version": 1}`)
  tells the hub that the button works here.
- **What it cannot do.** It never downgrades, never installs another image,
  and never takes a download address from the request (only the unit's own
  environment can change it, for tests). Compose and app-store installs have
  no updater; their dashboard keeps showing the steps above. Installs from
  before the updater get it when the installer runs once more.
- **Why Python.** `host/` belongs to the hub's user, so the updater, which
  runs as root, must never follow a link placed there. It opens every file
  relative to the folder without following links and writes new files
  that are renamed into place; plain `sh` cannot do that. The installer
  makes sure `python3` is there (it already needs it on every Tailscale
  install); where it cannot, the button stays off and the installer says
  so.

### Channel and deployment

Two env vars, both baked in rather than hand-edited on a normal install:

- **`PALAIA_CHANNEL`** (`edge`/`beta`/`stable`) — baked into the image at
  build time by the release workflow, matching the GHCR tag(s) that build
  is pushed under (see `.github/workflows/v3-release.yml`'s
  `--build-arg PALAIA_CHANNEL=...`). A local `docker build` with no
  `--build-arg` stays `edge`. Since the amendment of 2026-12-09 it no
  longer decides what the update check compares against — that is the
  user's `update_channel` above; it stays visible as the image's own
  channel, and an `edge` image is never version-checked.
- **`PALAIA_DEPLOYMENT`** (`compose`/`umbrel`/`casaos`/`runtipi`/
  `truenas`/`unknown`) — set by whichever deployment
  package is running (the shipped `docker-compose.yml` sets `compose`;
  each `v3/deploy/stores/*` package sets its own platform's name). Only
  changes which instructions the update banner shows.

Both are surfaced back out: `channel` in `GET /api/info` and the
dashboard's footer (next to the running version), alongside `deployment`
in `GET /api/update/check`.

## Image channels

Published by `.github/workflows/v3-release.yml`:

| Tag | Trigger |
|---|---|
| `edge` | a manual run of the workflow on `main` (`workflow_dispatch`) — not built on every merge |
| `v3.<version>` and `<version>` | a `v3.*` git tag (the bare `<version>` tag is docker's usual form for pinning a release) |
| `stable` | a final release tag (`v3.*` without a SemVer suffix) whose version is newer than the one `stable` carries |
| `beta` | any `v3.*` git tag whose version is newer than the one `beta` carries: a test version (`-rc1`, `-beta2`, `-alpha1`, `-dev1`: any SemVer suffix) or a final release (amendment 2026-12-09: `beta` means the newest of both, also for a plain `docker pull`) |

`stable` and `beta` move only forward, in the workflow's `promote` job:
after the build's checks passed, one release at a time, each reading the
channel again right before it moves it, so two release builds running side
by side never move a channel back (issue #805;
`v3/tools/beta_follows_release.py`). A channel given by hand when the
workflow is run on a release tag is pushed as given.

Images are `linux/amd64` and `linux/arm64` (Raspberry-class hosts —
verified in CI via QEMU emulation, per the SPEC's acceptance criteria).

Each build also bakes `PALAIA_CHANNEL` (matching the table above) and an
`org.opencontainers.image.version` manifest annotation `/api/update/check`
reads back — see "Updates (SPEC-501)" above. The workflow also accepts a
manual `channel` input (`workflow_dispatch`) to additionally tag an
existing *release* `stable`/`beta` — dispatch it on the `v3.*` tag. On a
branch commit the input is refused (issue #393): such a build carries no
release version, so a `stable` pointing at it would make every hub read
"up to date" against `0.0.0` until the next real tag.

## Manual verification (fresh Linux VM)

The acceptance criteria this SPEC names are inherently environment-level
(image size, healthcheck behavior under `restart: unless-stopped`, data
surviving container recreation) rather than something a unit test proves.
Recommended check, on a fresh Linux VM with only Docker installed:

```bash
docker build -f v3/deploy/Dockerfile -t palaia:local .
docker images palaia:local            # check compressed size < 400MB
docker run -d --name palaia -p 8420:8420 -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons palaia:local
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp palaia:local supervisor
docker inspect --format '{{.State.Running}}' palaia-addons   # "true": the add-on supervisor is up
curl -f http://localhost:8420/api/health  # {"status": "ok", ...}
docker inspect --format '{{.State.Health.Status}}' palaia   # "healthy" once past start_period
docker restart palaia                 # recreate-equivalent: container comes back, /data intact
docker exec palaia ls /data           # config.yaml present from before restart
```

## Container posture

SPEC-502's hardening pass. Both the compose file and the `docker run`
one-liner apply the same set, so the two ways of starting palaia give the
same container:

| Flag | What it does | Why it is safe here |
|---|---|---|
| `USER palaia` (in the image) | The hub, nginx and the mDNS announcer all run as an unprivileged system user, pinned to uid/gid `1000:1000` so a bind-mounted `/data` can be chowned to a known number (issue #329) | Already true before this pass; listed for completeness |
| `--security-opt no-new-privileges:true` | No process inside can gain privileges through a setuid binary | Nothing in the image is setuid, and nothing a user installs later should be able to become root |
| `--cap-drop ALL` | Every Linux capability is removed | The hub binds 8421 and nginx binds 8420 — both above 1024, so not even `NET_BIND_SERVICE` is needed |
| `--read-only` plus `--tmpfs /tmp --tmpfs /run` | The image's own filesystem cannot be modified at runtime | Everything written at runtime goes to `/data` (the volume, including the embedding model under `/data/models`) or `/tmp/nginx` (rendered config, temp paths, pid — see `entrypoint.sh` and `nginx.conf.template`); logs go to stdout/stderr |

If you add something to the image that needs to write outside `/data` and
`/tmp`, give it its own `tmpfs` rather than dropping `--read-only`.

The add-on supervisor (`palaia-addons`, the same image started as
`palaia supervisor`) has a different posture, because it is the one container
that starts other containers for you:

| Setting | What it does |
|---|---|
| `--user 0:0` | Runs as root, which it needs to talk to the docker socket |
| `--cap-drop ALL --cap-add CHOWN` | Every capability is removed except `CHOWN` |
| `--network none` | No network at all; it talks to the hub only through the shared control volume |
| `--read-only --tmpfs /tmp` | Its filesystem cannot be modified at runtime |
| `-v /var/run/docker.sock` | The docker socket. Only this container has it; the hub never gets the socket, so a hub compromise does not reach Docker |

With a network route set (dashboard, **Settings › Network route**), the
supervisor also runs a third container, `palaia-route`: the same image as
`palaia route-gateway`, as the non-root user `1000:1000`, every capability
dropped, read-only, no published port, with its own volume
(`palaia-route-data`) and its own network with internet access. Add-ons and
script steps that use the route reach the internet only through it.

nginx also sets the browser-hardening headers on the static dashboard it
serves, byte-identical to the ones the hub sets on its own responses
(`palaia_hub.security.headers`) — nginx never reaches the hub process for
those files, so without them the one surface a browser actually renders
would be the only one with no policy on it.

**Verify the posture on a real daemon.** This cannot be asserted by the test
suite: the Python CI job has no Docker daemon, and these are properties of
the runtime rather than of the code.

```bash
cd v3/deploy && docker compose up -d
docker inspect palaia --format '{{.HostConfig.ReadonlyRootfs}} {{.HostConfig.CapDrop}} {{.HostConfig.SecurityOpt}}'
docker exec palaia id                       # uid/gid of `palaia`, not 0
docker exec palaia touch /opt/palaia/nope   # must fail: read-only file system
curl -si http://localhost:8420/ | grep -i content-security-policy
curl -si http://localhost:8420/oauth/login | head -1   # reaches the hub, not the SPA shell
```
