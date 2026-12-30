---
title: Install it
description: Five minutes, one command, then your browser — installing palaia on any platform.
---

palaia runs as a single container. If you already have Docker (Docker
Engine on Linux, or Docker Desktop on macOS/Windows), this is the whole
install.

![The first step of the setup: choose whether you use palaia with ChatGPT and Claude or only on your own devices](./images/install-welcome.webp)

## The one command

On a Linux machine — a home server, a NAS, a Raspberry Pi:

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

With Docker Desktop on macOS or Windows — each command is one line, so they paste the same into
Terminal, PowerShell or Command Prompt:

```bash
docker run -d --name palaia -p 8420:8420 -p 127.0.0.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422 -e PALAIA_INSTALL=docker -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --read-only --tmpfs /tmp --tmpfs /run ghcr.io/byte5ai/palaia:stable
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none -v /var/run/docker.sock:/var/run/docker.sock -v palaia_addons_control:/run/palaia-addons -e PALAIA_HUB_CONTAINER=palaia --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 --restart unless-stopped --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN --read-only --tmpfs /tmp ghcr.io/byte5ai/palaia:stable supervisor
```

The two hub commands differ only in their network part; the supervisor
command is the same on both. On Linux the container shares the
machine's own network, so its name, `palaia.local`, reaches your other
devices (see [below](#finding-it-on-your-network-palaialocal)), and
`PALAIA_CLOUD_BIND` keeps the entrance for cloud AI apps on the machine
itself. Docker Desktop runs containers inside a hidden virtual machine, so
there the ports are handed out instead: 8420 for the dashboard, and 8422, the
entrance for cloud AI apps, for this computer only.

The five extra flags on the hub close off what a non-root container process could
otherwise still reach — nothing about the install changes if you leave
them off, they simply make the container harder to escape from if
something inside it were ever compromised.

That pulls the image, starts both containers, and keeps them running (and restarting after
a reboot). Everything palaia saves lives in the `palaia_home` volume, so the
container itself is disposable — you can remove and recreate it without
losing anything.

Open `http://palaia.local:8420/` in your browser from any device on the
same network — a laptop, a phone — or `http://localhost:8420/` on the
machine itself (with Docker Desktop, always `http://localhost:8420/`).
palaia's setup opens by itself and walks you through, one step at a time:

1. **How you'll use palaia** — with ChatGPT and Claude (they reach palaia
   over a secure web address and sign in; the dashboard stays on your
   private network), or only on your own devices.
2. **Your first memory** — a name such as `work`. What it's for is
   optional; AI apps read it to pick the right memory.
3. **Your account** — a username and a password of at least 12 characters.
   Needed for ChatGPT and Claude; optional when palaia stays private. Your
   usual browser's password manager can make and keep a strong one. No
   password manager? **Suggest a password** puts a long, easy-to-read
   password into both fields and shows it, with a **Copy** button. Save it
   before you continue: palaia can't show it again. palaia then restarts
   once, and from then on the dashboard asks for this account.
4. **Cloud access** — only for ChatGPT and Claude: palaia's public `https://`
   address. palaia restarts once more, then checks that address the way
   ChatGPT and Claude reach it. **Not now** leaves the sign-in to the
   dashboard on.
5. **Connect an AI app** — the steps for the app you use, ending when
   palaia receives its first request.
6. **Tidying up** — whether palaia tidies up your memories in the
   background with an AI model (merging duplicates, linking what belongs
   together), and with which one: an AI tool on the palaia server, an API
   key, or no model at all.

Setup remembers where you are: after a reload, a restart or in another
browser at the same address, it continues at the first step that is still
open. See [Connect your AI](/connect/) for
every app.

palaia speaks English, German, Spanish, French and Italian: the setup
page, setup, the whole dashboard and palaia's own sign-in pages follow the
language your browser prefers, English for any other language. To see
palaia in another of these languages, put it first in your browser's
language settings and reload the page.

Installing on a Linux server instead? [Get palaia running](/onboarding/)
has the one command that also sets up Docker and Tailscale.
[On a server that already runs other things](#on-a-server-that-already-runs-other-things)
below says what it changes there, and its options.

## Raspberry Pi

**Recommended:** on a Raspberry Pi 4 or 5, install 64-bit Raspberry Pi OS
with Docker and run [the one command](#the-one-command), as on any other
Linux machine.

> **The card image is experimental.** Every
> [palaia release](https://github.com/byte5ai/palaia/releases) comes with
> a card image, `palaia-appliance-v<version>.img.xz`, that needs no
> terminal and no Docker of your own. It is built and checked with every
> release, but it has never been started on a real Pi
> ([#280](https://github.com/byte5ai/palaia/issues/280)). Until it has,
> use it only to try it out, and keep the way above for a palaia you rely
> on.

To try the image:

1. Download the image from the release.
2. Write it to a microSD card or USB SSD with
   [Raspberry Pi Imager](https://www.raspberrypi.com/software/): **Choose
   OS** › **Use custom**, then the downloaded file. Imager unpacks it
   itself.
3. Put the card into the Pi, connect the Pi to your network with a cable,
   and switch it on. The first start downloads palaia, which takes a few
   minutes.
4. Open `http://palaia.local/` (or `http://palaia.local:8420/`) from a
   laptop or phone on the same network. palaia's setup opens, with the
   steps above.

SSH is off on the image. If you want to log in to the Pi over the network,
turn SSH on in Raspberry Pi Imager's settings (**Edit settings** ›
**Services** › **Enable SSH**) before you write the card. Updates come from
the dashboard's **Update now** button; see [Later: updating](#later-updating).

## Prefer a config file, or already run other containers?

A ready-to-use file is at `v3/deploy/docker-compose.yml` in the palaia
repository. It is set up like the Linux command above; its first lines say
the three edits for Docker Desktop.

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia/v3/deploy && docker compose up -d
```

Or, a script that runs the right one of the two commands with a couple of
sanity checks (Docker present, Docker actually running) and prints the
address to open at the end:

```bash
curl -fsSL https://get.palaia.ai/docker | bash
```

None of these three paths is more "correct" than another — pick whichever
fits how you already manage containers.

## On a server that already runs other things

On a Linux server you log in to over SSH, one line installs Docker and
Tailscale if they are missing, joins the server to your tailnet unless it
is on one already, and starts palaia there:

```bash
curl -fsSL https://get.palaia.ai | sh
```

On a server that already runs other services, palaia moves aside, never
they. It shares Docker and the server's Tailscale connection and name,
adds only Tailscale entries of its own, and never stops, resets or deletes
anything else. It leaves SSH, the firewall, the accounts and the updates
exactly as they are. At the end, the installer says whether the other
services are as before, and names any that are not.

### A new server

A server that ran nothing before relies on palaia for its safety, so the
AI-guided setup offers to secure it and does so only after you agree: your
own login with a key from your computer and a password you choose,
password logins switched off (for every account, the provider's included),
automatic security updates, protection against password guessing, and a
firewall that lets in only SSH and your private Tailscale network. Your
provider's login stays, with your key. SSH stays reachable from the
internet with your key unless you choose to close it: the setup asks once
and recommends keeping it, because if Tailscale ever fails, your key still
gets you in. If you close it, the setup first checks that your login works
over Tailscale; if that check does not pass within 10 minutes, the server
opens SSH again by itself (key only). Without a terminal on your computer
there is no key: you get automatic updates, the blocking of password
guessers and the firewall, but password login stays, so anyone on the
internet can still try to guess the password. The setup offers to finish
the securing later from a computer with a terminal. The check below says
whether a server counts as new; when it is not sure, it counts as one that
was set up before, and nothing changes.

On a secured server, palaia's helper for the [AI tools on your
server](/ai-tools/) runs under palaia's own user. If it ran under your
account before, the installer installs the tools from your account again
for palaia's user, and the end of the install, the Overview and
**Settings › AI tools** name the tools to sign in to again; your own
sign-ins stay with your account. A firewall rule you add later stays as it
is, and the check names it. The setup file for a new cloud server on [Get
palaia running](/onboarding/) secures the server the same way by default;
`PALAIA_SECURE="no"` in it leaves the server as your provider made it.

When the server is not on your tailnet yet, the installer opens the same
one-time setup page as a new cloud server, at
`http://<server-address>:8420/`, and prints its address and code. That
page speaks English, German, Spanish, French or Italian, whichever your
browser prefers.

### Check first

To see what the installer would do, run the check. It only looks and
changes nothing:

```bash
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

It lists whether palaia is there already, the other containers and
programs, Tailscale with its name and entries, and the firewall. Then it
says what palaia would use: its port, its address and its cloud address,
and whether the server is new.
Its last line names the options to add to the install line, or says
`options: none`. The AI-guided setup on [Get palaia running](/onboarding/)
runs this check first.

### Options

An option goes right before `sh`, the way the check above does it. Several
go side by side, for example
`curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=memory PALAIA_INSTALL_PORT=8430 sh`.

- **`PALAIA_TS_HOSTNAME=<name>`** — palaia's name in your tailnet, and so
  its address: `http://<name>/`. The default is `palaia`. A server that is
  already on your tailnet keeps the name it has there, since other services
  are reached by it; the installer says so. In the setup file for a new
  cloud server, the `PALAIA_TS_HOSTNAME` line does the same. Renaming a
  server later is possible only before palaia's setup has finished; the
  [deploy notes](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md)
  have the steps.
- **`PALAIA_INSTALL_PORT=<port>`** — palaia's port for its setup page and
  dashboard. The default is `8420`.
- **`PALAIA_FRESH=1`** — start from scratch instead of updating (see
  below).
- **`PALAIA_CLOUD=0`** — keep palaia private: no cloud access for ChatGPT
  and Claude. Later runs and updates keep it private, as they do after
  "Keep it private" on the setup page, until a run with `PALAIA_CLOUD=1`.
  Cloud access set up before stays, and the installer says so: choose
  **Private** in palaia's dashboard under Settings › Access & sign-in to
  keep AI apps on the internet out.

The comment at the top of the
[installer](https://github.com/byte5ai/palaia/blob/main/v3/deploy/get-palaia.sh)
lists every option.

### When a port is taken

When another program, container or Tailscale entry already uses palaia's
port, the installer stops before it starts palaia. It names what uses the
port, and a free port to use. Run the line again with that port, for
example `curl -fsSL https://get.palaia.ai | PALAIA_INSTALL_PORT=8430 sh`;
palaia's setup page and address then use it. When something else uses
port 80 on the tailnet, palaia's address keeps its port number, for
example `http://palaia:8420/`.

Cloud access goes through Tailscale on port 443 of the server's name. When
another service already has that port, palaia uses 8443 or 10000, and its
cloud address ends in that port, for example
`https://palaia.<your-tailnet>.ts.net:8443`. The installer says why. When
all three are taken, palaia skips cloud access and works on your private
network only.

### When a container has palaia's name

palaia's containers are called `palaia` and `palaia-addons`. When a
container of one of these names is already there and palaia did not start
it, the installer never removes it. The check says so, and the install
stops before it changes anything, with the one command that solves it, for
example
`curl -fsSL https://get.palaia.ai | PALAIA_CONTAINER_NAME=palaia2 sh`,
which installs palaia beside it under another name.

### Update or start fresh

Running the line again on a server that has palaia updates it. It keeps
palaia's data, its ports, its name and your choice about cloud access: a
palaia kept private stays private, one with cloud access keeps it, until a
run with `PALAIA_CLOUD=1` or `PALAIA_CLOUD=0`. When palaia is already
there, the AI-guided setup asks whether to update or to start fresh.

The line installs the newest release of palaia. While there is no release
yet, it installs the newest test version and says so. With
`PALAIA_CHANNEL=beta` it installs whichever is newer: the newest release or
the newest test version.

**Update from the dashboard.** The line also sets up the small updater
behind the dashboard's **Update now** button; see
[Later: updating](#later-updating).

To start from scratch instead, add `PALAIA_FRESH=1`. The installer stops
palaia and backs up its data to `/var/backups/palaia/`, in a file only
root can read. Only when that backup worked and is on the disk does it
delete palaia's container and data, and nothing else: the backup must
hold every file (the installer first checks that palaia can read them
all), it is read back to its end the way `palaia restore` reads it, and
with a backup password set it must be encrypted. If any of that fails,
nothing is deleted and palaia keeps running. To bring that data back
later, see
[Back up & restore](/backup-restore/#restore).

### From a Claude chat: the setup extension

With Claude Desktop on a Mac or Windows computer, Claude can install
palaia on your server from an ordinary chat, without a terminal and
without the Code tab. A small extension, **palaia setup**, gives it the
three steps it needs: check the server, start the installer, and follow
the install until the setup page's address and code show.

You need a Linux server you can log in to as `root` (most providers give
you root), or as a user who may use `sudo` without typing a password, and
a free [Tailscale](https://tailscale.com/) account with the Tailscale app
on the device you will open palaia from.

1. Download `palaia-setup.mcpb` from the newest v3 release on
   [palaia's releases page](https://github.com/byte5ai/palaia/releases)
   (under **Assets**).
2. Double-click the file. Claude Desktop shows the extension and asks you
   to install it (or: **Settings › Extensions › Advanced settings ›
   Install Extension…**).
3. In the extension's settings, enter your server's address, the user name
   your provider gave you, and the server password your provider showed
   or emailed you. If you log in with an SSH key, leave the password
   empty: your usual key (`~/.ssh/id_ed25519`, `id_ecdsa` or `id_rsa`) and
   a running SSH agent are tried first, and **SSH key** picks another key
   file. The password and a key's passphrase stay in your computer's
   secure storage (Keychain on a Mac, Credential Manager on Windows); they
   never go into a chat.
4. In a new chat, ask Claude: "Set palaia up on my server." It checks the
   server first, which changes nothing, tells you what it found and asks
   before anything changes. Then it starts the installer and gives you the
   setup page's address and code; the page continues as in
   [A new server](#a-new-server) and [Get palaia running](/onboarding/).

To update palaia later, ask Claude the same way: the extension runs the
installer again, which keeps your data.

**What the extension can do, and what it cannot.** It runs exactly three
fixed commands on your server: palaia's check (`PALAIA_CHECK=1`),
palaia's installer line (the one above, with the options the check
names), and a read of the installer's log. It cannot run any other
command, so it cannot secure a new server either; the AI-guided setup on
[Get palaia running](/onboarding/) does that from a terminal. On the first
connection it remembers your server's key; if the server later shows
another one, it stops before sending your password and tells you its new
fingerprint. Claude cannot accept that key for you. Only if you set the
server up again: compare the fingerprint with the one your server
provider's console shows, enter it in the extension's settings under
**Accept a changed server key**, then quit and reopen the Claude app.
That accepts this one change, once; afterwards you can empty the field.

Once palaia runs, empty the extension's password field and remove the
extension in **Settings › Extensions**. The security notes are in the
[threat model](https://github.com/byte5ai/palaia/blob/main/v3/docs/security/threat-model.md#79-the-setup-extension-issue-656).

## Finding it on your network: `palaia.local`

The container announces itself as `palaia.local` on your local network, so
you don't have to remember an IP address: `http://palaia.local:8420/`
opens it from your other devices, the way a Home Assistant box opens at its
name and `:8123`. The `:8420` stays part of the address — the container
runs without any special rights, and the plain web port (80) needs them.
Whether the name reaches your devices depends on how your container engine
handles network traffic:

- **Docker on Linux** — the Linux command and the compose file run the
  container on the machine's own network, so `palaia.local` resolves for
  other devices on the same network that support it (most desktops and
  phones do). Some routers keep the name from crossing between separate
  networks, such as a guest Wi-Fi.
- **Docker Desktop (macOS/Windows)** runs containers inside a hidden VM, so
  the announcement never reaches your actual network. `palaia.local` will
  not resolve here — use `http://localhost:8420/` on that computer.

Either way, nothing about setup depends on this working. On Linux, the
machine's own IP address with `:8420` always works, for example
`http://192.168.1.20:8420/`, and the wizard is reachable there too.
`docker logs palaia` lists the machine's addresses in the line that starts
with `mdns_announce: advertising`.

## Later: updating

The dashboard's **Settings › Updates** shows the version you're running and
whether a newer one exists. **Check now** asks right away; when a newer
version is published, a notice also appears at the top of the dashboard,
with the same **Update now** button or command as Settings › Updates.

**Which updates you get** is your choice there:

- **Releases only** (the default) — finished releases.
- **Test versions too** — also the test versions, which come earlier and
  may still have rough edges. palaia then offers whichever is newer: the
  newest release or the newest test version.

The choice takes effect right away; palaia doesn't restart for it. Before the
first release, "Releases only" has nothing to offer yet and says so.

**Update now.** On a server set up with the `get.palaia.ai` line, and on the
Raspberry Pi image, palaia has a small updater next to it. Then Settings ›
Updates shows **Update now** when an update is on offer: palaia downloads the
new version, restarts with it, and the page shows how it went. Your data,
ports, name and cloud access stay. If the new version doesn't start, the old
one keeps running and the page says why. A server set up before the updater
existed gets it when you run the `get.palaia.ai` line once more.

What the updater can and cannot do:

- It only updates to a newer, published version of palaia. It never goes
  back to an older one and never installs anything else.
- On a server set up with the line, it runs the new version's installer
  with the options your palaia was installed with, just as running the line
  again would. On the Raspberry Pi it switches palaia to the new image and
  brings the helper for the AI tools and the updater itself to that
  version, so the next update already runs the new updater. A Pi flashed
  with an image older than `3.0.0-rc23` keeps the helper and the updater of
  its image: its updater does not renew them yet.
- It opens no port and does not listen on the network. It only acts on a
  request palaia writes into its own data folder.

**Without the updater**, the notice at the top of the dashboard and
Settings › Updates say what to do on your kind of install: the one command
that installs the update, with a copy button, or the app store that does
it. Your data stays in every case: it lives in the `palaia_home` volume,
apart from the program.

- **Set up with the `get.palaia.ai` line**, before the updater existed or
  where it could not be set up: run the line once more on the palaia
  server. It installs the new version and the updater, and keeps your data,
  name, ports and cloud access; after that, updates are one click.

  ```bash
  curl -fsSL https://get.palaia.ai | sh
  ```

  With **Test versions too** chosen, the dashboard's line also says
  `PALAIA_CHANNEL=beta`, and an install made with other options (another
  container name, no Tailscale) gets those options in the line too.
- **Raspberry Pi image**: the updater comes with the image. Should the
  button be missing, log in on the Pi (keyboard and screen, or SSH) and run
  the line the dashboard shows. It downloads the new version, restarts
  palaia with it and turns the button back on; for version `3.0.0` it reads:

  ```bash
  sudo docker pull ghcr.io/byte5ai/palaia:3.0.0 && echo PALAIA_IMAGE=ghcr.io/byte5ai/palaia:3.0.0 | sudo tee /etc/palaia/palaia.env >/dev/null && sudo systemctl restart palaia palaia-addons && sudo systemctl start --no-block palaia-updater-setup
  ```

  A Pi flashed with an image of `3.0.0-rc12` to `3.0.0-rc14` has no
  updater. It updates with
  `sudo docker pull ghcr.io/byte5ai/palaia:beta && sudo systemctl restart palaia`;
  the button and the add-on supervisor come only with a newer Pi image.
- **Started with the two `docker run` commands** from
  [The one command](#the-one-command): download the new version and, only
  once that worked, remove both containers and run both commands again.
  The dashboard shows all of it, ready to copy, with the tag of the version
  on offer: on Linux one command that stops at a failed download, with
  Docker Desktop two steps, the download first. If palaia was started
  without port 8422, a step in between checks that the port is free. For a
  release:

  ```bash
  docker pull ghcr.io/byte5ai/palaia:stable
  # only once the download worked:
  docker rm -f palaia palaia-addons
  # then both `docker run` commands from "The one command", unchanged
  ```

  If you changed a name, port or volume in those commands, change it the
  same way again. With another volume name, an empty palaia starts. Your
  data is still in the old volume.
- **Docker Compose**: in the folder with your compose file, run the line
  the dashboard shows. It first sets both palaia images in
  `docker-compose.yml` to the tag of the version on offer, keeping the old
  file as `docker-compose.yml.bak`. Then it asks Docker Compose which
  version it would start, and stops before the download if a variable
  (`palaia:${PALAIA_TAG}`) or a digest (`@sha256:…`) in the file still
  picks another one; set those lines yourself then. For a release:

  ```bash
  sed -i.bak -E 's#(ghcr\.io/byte5ai/palaia):[A-Za-z0-9_.-]+#\1:stable#' docker-compose.yml && docker compose config --images | awk -v repo=ghcr.io/byte5ai/palaia -v want=ghcr.io/byte5ai/palaia:stable -v msg='palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' 'index($0, repo ":") == 1 || index($0, repo "@") == 1 { n++; if ($0 != want) bad = 1 } END { if (bad || n == 0) { print msg > "/dev/stderr"; exit 1 } }' && docker compose pull && docker compose up -d
  ```

  On Windows, without `sed`: in both palaia lines of `docker-compose.yml`,
  change what follows `palaia:` to the tag yourself (`stable` for a
  release), then run the dashboard's command for Windows in PowerShell. It
  checks the same and works in Windows PowerShell and PowerShell 7:

  ```powershell
  $p = @(docker compose config --images | Where-Object { $_ -like 'ghcr.io/byte5ai/palaia:*' -or $_ -like 'ghcr.io/byte5ai/palaia@*' }); if ($p.Count -gt 0 -and @($p | Where-Object { $_ -ne 'ghcr.io/byte5ai/palaia:stable' }).Count -eq 0) { docker compose pull; if ($?) { docker compose up -d } } else { Write-Host 'palaia: a variable or a digest in the compose file still picks another palaia version. Nothing was downloaded. Set both palaia images to ghcr.io/byte5ai/palaia:stable, then run this again.' }
  ```

  `docker compose pull && docker compose up -d` alone gets the version your
  compose file names: `ghcr.io/byte5ai/palaia:stable` for releases,
  `ghcr.io/byte5ai/palaia:beta` for test versions too. On a
  Synology NAS without a terminal, update in Container Manager instead:
  [Synology: later updating](/install-synology/#later-updating).
- **A self-hosting app store** (Umbrel, CasaOS, Runtipi, TrueNAS SCALE):
  the store updates palaia. Open it where you installed palaia and install
  the update there; the dashboard names the store. A listing may not be
  live for every store yet.
- **Anything else** — an install palaia doesn't recognize — links to this
  section. Find your kind of install above and use its command.
