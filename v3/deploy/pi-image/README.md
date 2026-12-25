# palaia Raspberry Pi appliance image

> **Experimental in 3.0.0.** The image is built and checked with every
> release, but it has never been started on a real Raspberry Pi
> ([#280](https://github.com/byte5ai/palaia/issues/280),
> [#443](https://github.com/byte5ai/palaia/issues/443)). Until the boot test
> in [`BOOT-TEST.md`](BOOT-TEST.md) has passed on real hardware, the
> recommended way onto a Pi is 64-bit Raspberry Pi OS with Docker and
> palaia's Docker command
> ([Install it › The one command](../../site/docs/src/content/docs/install.md#the-one-command)),
> as on any other Linux machine. Use this image only to try it out.

SPEC-603 (`v3/specs/SPEC-603-pi-appliance-image.md`), the buildable half of
[#280](https://github.com/byte5ai/palaia/issues/280): take a Pi, flash one
image, boot, open the browser. No terminal.

This is packaging only — nothing here changes the hub product itself. It
takes the exact container image [`v3/deploy/`](../) already ships
(`ghcr.io/byte5ai/palaia`, on the channel of its release) and installs
Docker, the `palaia.service` and `palaia-addons.service` units that run it, and a port-80 redirect onto
Raspberry Pi OS Lite.

## What the image ships

- **Raspberry Pi OS Lite (arm64)**, unmodified except for what's below —
  see [Base image](#base-image) for exactly which build and why.
- **Docker** (`docker.io` from the base image's own apt archive), enabled
  at boot, with **`docker-cli`**, the `docker` command palaia's units run
  (Debian 13 ships it apart from the daemon and only recommends it, issue
  #443), and **nftables** (the `nft` tool for the port-80 redirect).
- **`palaia.service`** ([`systemd/palaia.service`](systemd/palaia.service)),
  enabled at boot: runs `ghcr.io/byte5ai/palaia:<channel>` with
  `--network host` and the exact same [SPEC-502 hardening
  flags](../install.sh) `install.sh` and `docker-compose.yml` use
  (`--security-opt no-new-privileges:true --cap-drop ALL --read-only
  --tmpfs /tmp --tmpfs /run`) — one posture, never a forked copy (checked
  by `server/tests/deploy/test_pi_image.py`, the same drift-test pattern
  `test_cloud_init.py` already applies to `cloud-init.yaml`). On the host
  network the container's cloud entry (port 8422, the door a public tunnel
  points at) would listen on every address of the Pi, so the unit sets
  `PALAIA_CLOUD_BIND=127.0.0.1`: a tunnel reaches it on loopback, nothing
  on the LAN does.
- **`palaia-addons.service`** ([`systemd/palaia-addons.service`](systemd/palaia-addons.service)),
  enabled at boot: the add-on supervisor, the same image started as
  `palaia supervisor`. It lets palaia run the add-ons you install from its
  store. It is the only container with the docker socket, it has no network
  and drops every capability except `CHOWN`; the hub shares only the
  `palaia_addons_control` volume with it and never gets the socket.
- **mDNS**: the container's own announcer
  ([`mdns_announce.py`](../mdns_announce.py)) reaches the LAN because
  `palaia.service` runs the container on the host network stack — a Pi
  appliance is always a dedicated Linux host, so this has none of the
  desktop-Docker caveats `docker-compose.yml`'s own `network_mode: host`
  comment documents for a shared machine. First boot: open
  `http://palaia.local/` (or `http://palaia.local:8420/`).
- **Port 80 → 8420** (issue #620): after the rest of the boot,
  `palaia-http-redirect.service` runs
  [`http-redirect.sh`](http-redirect.sh), which adds a kernel redirect of
  incoming TCP port 80 to the hub's own port 8420, so `http://palaia.local/`
  works without a port. It lives on the box, outside the container: the
  container still runs non-root with every capability dropped and cannot
  bind a port below 1024 itself — the same split OctoPi uses (OctoPrint on
  5000, port 80 in front of it). A redirect rather than a proxy, because the
  hub then still sees each device's own address, which its failed-sign-in
  limit is keyed on (SPEC-502); through a proxy every caller would share
  one limit. The rule sits in an nftables table of its own (`inet
  palaia_http`, IPv4 and IPv6 in one rule, only for traffic addressed to
  the Pi), never touches Docker's rules, and `systemctl stop
  palaia-http-redirect` removes it as a whole. If something already
  listens on port 80 at that point — a web server you installed on the Pi
  yourself — the script leaves port 80 alone and logs one line saying so;
  the hub stays on `:8420`. Neither unit depends on the other.
  Raspberry Pi OS's first-user wizard (`userconfig.service`, waiting on
  `tty8` when the card was written without a user) would otherwise hold
  `multi-user.target`, and with it this redirect, until someone finished it
  at a keyboard and screen: a drop-in
  ([`systemd/userconfig.service.d/palaia.conf`](systemd/userconfig.service.d/palaia.conf),
  issue #443) runs it as a simple service, so the wizard still shows but
  the boot goes on.
  `nftables.service` stays disabled (Debian's default): its stock
  `/etc/nftables.conf` flushes the whole ruleset, Docker's rules included.
  IPv6 note: nginx in the container listens on IPv4 only, so a redirected
  IPv6 connection is refused just as it was before; `palaia.local` is
  announced with its IPv4 address only.
- **The release channel of its release** (issue #668): `build.sh` fills
  the unit's `@PALAIA_CHANNEL@` with
  [`release-channel.sh`](release-channel.sh), which reads
  `DEFAULT_CHANNEL` from `../install.sh` — `beta` for a release
  candidate, `stable` once final, kept in step with `v3/VERSION` by
  `server/tests/test_version_drift.py`. So an image attached to a release
  candidate pulls `:beta`, the tag that exists then, never a `:stable` that
  would 404 on first boot. Inside the container (SPEC-501),
  `PALAIA_CHANNEL` is baked into the image at
  `v3-release.yml`'s build time, read back by `GET /api/update/check`.
- **The dashboard's update button** (issue #783): `palaia.service` and
  `palaia-addons.service` run the image `PALAIA_IMAGE` names — the release's channel tag by default,
  or the version the host updater pinned in `/etc/palaia/palaia.env`. The
  updater ([`../palaia-updater.py`](../palaia-updater.py), configured by
  [`updater.conf`](updater.conf)) starts when the hub asks for an update
  (`palaia-updater.path` watches `host/update-request.json` in the
  `palaia_home` volume; no open port), pulls the requested version, pins it,
  brings the AI tools helper and its units, and itself with its
  configuration and units, to that version (copied out of the image, as
  the installer does; issue #1237) and restarts both units; if the new
  version does not answer, or a file cannot be written or a unit that ran
  before does not run again, it restores the file, the helper, the updater
  and their units and restarts the old one.
  `palaia-updater-setup.service` writes `host/updater.json` once palaia
  runs, which turns the button on. See the deploy README's "The update
  button" for what it accepts. `python3` is installed explicitly for it.
- **The helper for the AI tools** (SPEC-701): the same helper and unit
  templates the installer sets up
  ([`../tools-helper/`](../tools-helper/), see "AI tools on the server" in
  [`../README.md`](../README.md)), with `python3` from the base image's
  apt archive. `palaia-tools.socket` is enabled at boot and starts the
  helper on the hub's first request; `palaia.service` mounts its folder
  `/var/lib/palaia-tools` read-only and passes the hub's own address
  (`http://127.0.0.1:8420`, host network). Raspberry Pi OS creates its
  first user only at first boot, so the image has no person's user to run
  the helper as: it runs as the system user `palaia-tools` (home
  `/var/lib/palaia-tools/home`), never as root. Tools installed and signed
  in to from the dashboard land in that home.
- **The backup folder** (issue #1057): `palaia.service` mounts
  `/var/lib/palaia/backups/palaia` as `/backups`, the same folder the
  installer gives the hub, for a backup target with `path: /backups`. Its
  `ExecStartPre` creates it before every start when it is missing (uid
  1000, mode `0700`) and leaves one that exists as it is, so a drive
  mounted there keeps its owner. See "Backup folder" in
  [`../README.md`](../README.md).
- **SSH off by default** — the base image's own default, left untouched
  and asserted by CI (see [Verification](#verification)). To enable it:
  flash the image, then before first boot, use Raspberry Pi Imager's own
  "Edit settings" (gear icon) → Services → Enable SSH, or manually create
  an empty file named `ssh` in the image's boot partition. Same mechanism
  Raspberry Pi OS always uses; nothing palaia-specific.

## Base image

Raspberry Pi OS Lite (arm64), pinned by URL + sha256 in
[`base-image.env`](base-image.env) — currently the
`2026-06-18-raspios-trixie-arm64-lite` build, Raspberry Pi Foundation's own
release. `build.sh` refuses to run against anything that doesn't match
that checksum. Re-pin with [`pin-base-image.sh`](pin-base-image.sh) when a
refresh is wanted (e.g. a base-OS security update); this never happens
automatically.

## Reproducibility

What `build.sh` actually proves, and what it doesn't:

- **Proven, and checked by CI on every run**: the *customization step*
  (installing Docker and nftables, dropping in `palaia.service` and the
  port-80 redirect, enabling/disabling units) is deterministic. `build.sh` runs that step twice, against two
  independent copies of the same checksum-verified base image, and diffs
  a sha256 manifest of the resulting rootfs (every file's path and
  content hash, excluding the handful of paths that are legitimately
  per-run noise — apt's own cache/lists timing metadata, `/var/log`,
  `/tmp`, `/etc/machine-id` and its dbus equivalent, none of which this
  image ever ships anyway). A mismatch fails the build.
- **Not claimed**: bit-for-bit identical `.img.xz` output *across
  different days or weeks*. `apt-get install docker.io` resolves against
  whatever the live Debian/Raspbian archive is currently serving — the
  same real-world tradeoff every `apt-get install` in every Dockerfile in
  this repo already has (see `v3/deploy/Dockerfile`'s own `apt-get
  update && apt-get install`). The base OS itself doesn't have this
  problem (pinned, checksummed), only the one package this pipeline adds
  to it.

This scope is why `v3/decisions/005-pi-appliance-image-base.md` picked
"customize a pinned, pre-built base image" over `pi-gen`: `pi-gen`
`debootstrap`s the entire OS from a live mirror on every run, which would
put *all* of Raspberry Pi OS inside the same non-reproducible-over-time
category this pipeline keeps to one package.

## Size budget

Budget: **900MB compressed** (`.img.xz`), checked by `build.sh` after
compression — the same "budget stated and checked" pattern
`v3-release.yml`'s container-image size check already uses. Rough
accounting behind that number: the unmodified base `.img.xz` is already
~500MB; `docker.io`, `docker-cli` and their dependencies (containerd,
runc, iptables, supporting libraries) add on the order of 180-250MB of real (non-zero,
so it compresses less well than the padding around it) content; the
700MB of growth `build.sh` appends to make room for that install is
mostly zero-filled and compresses to nearly nothing. 900MB leaves
meaningful headroom above that estimate; `build.sh`'s own check is the
actual gate, not this paragraph.

## Building locally

Needs root (loop devices, `chroot`), `qemu-user-static`/binfmt registered
for arm64 (`docker run --privileged --rm tonistiigi/binfmt --install
arm64`, or `docker/setup-qemu-action` in CI), and the usual disk image
toolchain (`parted`, `e2fsprogs`, `xz-utils`, `util-linux`).

```bash
sudo ./build.sh
sudo ./inspect.sh /tmp/pi-image-build/run-1/palaia-appliance.img
```

Output: `/tmp/pi-image-build/out/palaia-appliance-v<VERSION>.img.xz` (+
`.sha256`). Override `PI_IMAGE_WORK_DIR`/`PI_IMAGE_OUTPUT_DIR` to change
where.

## Verification

What CI can verify, and does, on every `workflow_dispatch`/release-tag
run of `.github/workflows/v3-pi-image.yml` (never on a PR — this is slow):

1. **Reproducibility** — `build.sh`'s own double-build-and-diff, above.
2. **Rootfs inspection** (`inspect.sh`, loop-mounted read-only) — Docker
   enabled with the `docker` command every palaia unit runs (each unit's
   programs are checked, issue #443), `palaia.service` and
   `palaia-addons.service` enabled, `palaia.service` running the image of its
   release's channel (the one `release-channel.sh` prints) with
   host networking and its cloud entry on loopback,
   `palaia-http-redirect.service` enabled and redirecting port 80 to 8420
   only when port 80 is free and not waiting for the first-user wizard,
   `nft` present and `nftables.service` off,
   `palaia-tools.socket` enabled with its helper running as `palaia-tools`
   and its folder mounted into the hub, SSH not enabled and no `/boot` ssh
   marker file.
3. **Size budget** — the compressed image against the number above.

What CI *cannot* verify — the image never actually boots in CI, on real
hardware, with a real network — is the owner's job, protocol in
[`BOOT-TEST.md`](BOOT-TEST.md).

## Data

Same volume convention as every other palaia install path: `palaia_home`,
a named Docker volume holding everything under `/data` (config, vault,
index). `docker volume inspect palaia_home` / `docker exec palaia ls
/data` and ordinary Docker volume backup tooling all work identically to
the compose or one-liner install — nothing about running from this image
changes where or how that volume is managed.
