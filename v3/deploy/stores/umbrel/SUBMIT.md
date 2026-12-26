# Submitting palaia to the Umbrel App Store

Source: `getumbrel/umbrel-apps` — PR-based listing, or a self-maintained
Community App Store added by URL (v3/research/mcp-landscape-2026.md §8).
This package targets the PR route (the store 90%+ of Umbrel users already
browse); the Community App Store route needs no submission at all — see
"Faster alternative" below.

`umbrel-app.yml` here was written against a real, currently-listed app's
manifest (`syncthing/umbrel-app.yml` in that repo) field-for-field, since
Umbrel does not publish a standalone schema document — the shipped apps
*are* the schema. `docker-compose.yml` follows the same app's
`app_proxy` + volume-under-`${APP_DATA_DIR}` convention.

## Steps

1. Fork `getumbrel/umbrel-apps`.
2. Create a `palaia/` directory at the repo root containing this
   directory's `umbrel-app.yml` and `docker-compose.yml` verbatim.
3. Read that repo's own `AGENTS.md` and `.claude/skills/` — its README
   points contributors there for the current packaging/verification
   checklist, which is more current than anything this repo can pin.
   Confirm in particular:
   - `category: ai` is still a value their app list actually accepts
     (unverified here — pick the closest current category if not).
   - The icon and screenshots go into the PR body, not into `palaia/`
     (see "Screenshots and logo" below). `icon.png` in this directory is
     palaia's app icon (source `v3/design/app-icon.svg`), to attach
     there; do not copy it into the package.
4. Run their local validation script (their README/`AGENTS.md` names it)
   against your `palaia/` directory before opening the PR.
5. Open the PR. Fill in `submission:` in `umbrel-app.yml` with its URL
   once opened (a manifest field their tooling reads back).

## Data directory ownership

The container runs as uid/gid `1000:1000` (pinned in `v3/deploy/Dockerfile`,
issue #329), and `docker-compose.yml` says so with `user: "1000:1000"`.
`${APP_DATA_DIR}/data` is a bind mount, so it keeps whatever ownership the
host gives it — on Umbrel that is the same `1000:1000` (inferred from
Umbrel's own app packages, which run as that pair for the same reason; not
verified on a live Umbrel here). If the first boot logs a `PermissionError`
under `/data`, fix the ownership once on the host:

```bash
sudo chown -R 1000:1000 "${APP_DATA_DIR}/data"
```

## Faster alternative: a Community App Store

Umbrel also supports third-party app stores added by URL, no PR or review
needed (v3/research/mcp-landscape-2026.md §8). Publishing this same
`palaia/` directory (this `umbrel-app.yml` + `docker-compose.yml`) at the
root of a small public git repo, then following Umbrel's own "Community
App Stores" instructions to register that repo's URL, gets palaia
installable today — worth doing in parallel with the PR above, which can
take a while to review.

## Screenshots and logo: in the PR body, not in the package

Umbrel's own packaging guide (`.agents/skills/umbrel-package-app/SKILL.md`
in `getumbrel/umbrel-apps`, read 2026-11-28) and its linter
(`.tools/lint-apps.mjs`) say for a new official App Store package:

- `gallery: []` — the Umbrel team adds the gallery images before merge and
  hosts them in a separate assets repository; a non-empty gallery in a new
  submission is a lint warning.
- No `icon` field and no screenshot, gallery or icon files in the package —
  committing them is a lint warning too.
- `releaseNotes: ""` — a non-empty value is a lint error for a new app.
- Screenshots and the app logo go into the **PR body** for review.

So `umbrel-app.yml` here keeps `gallery: []`, no `icon` and empty
`releaseNotes` (`server/tests/deploy/test_store_manifests.py` holds that).
For the PR body, use the dashboard screenshots the README shows, retaken
for every release (`v3/docs/assets/readme/dashboard-*-light.png`: Overview,
Memories, AI apps, Add-ons), and this directory's `icon.png` as the logo.
Re-read that guide before submitting; this section pins what it said on
the date above.

## The add-on supervisor and its Docker daemon (ADR-008)

`docker-compose.yml` runs four services besides `app_proxy`: `hub`,
`addons` (the add-on supervisor, `palaia supervisor`), `docker` (a
`docker:dind` daemon the supervisor alone drives) and `netns` (holds the
network namespace `hub` and `docker` share). Umbrel's linter refuses the
host docker socket (`access.docker_socket`), so add-ons run on that
daemon instead, the way Umbrel's own Portainer app runs one. Expect the
linter warning `access.privileged` on `docker` and justify it in the PR
body: a Docker daemon needs it, and Portainer's carries the same. No
service uses host networking or the host socket. With a network route set
in the dashboard, the supervisor also starts a `palaia-route` gateway
container on that daemon, from the image `PALAIA_SUPERVISOR_IMAGE` names.

Checked with plain `docker compose` on Docker 29 (app_proxy replaced by a
published port): the supervisor drives the daemon, the browser add-on
installs, palaia reaches it, an add-on without the `network` permission
has no internet, a container outside the shared namespace cannot reach
it, and restarting the hub or the daemon keeps it working. Not verified
on a live Umbrel: that umbrelOS accepts
`network_mode: "service:netns"` without adding its own network to those
services, and that `app_proxy` reaches the hub at `palaia_netns_1:8420`.
Check both on a real Umbrel before submitting: install, open the
dashboard, install the browser add-on from palaia's store, and use it
from an assistant.

## What to update before every release

`version` in `umbrel-app.yml` and the image tag in `docker-compose.yml`
should track the `stable` channel — bump `version` on each release; the
`:stable` tag itself always points at the current release already (no
edit needed there unless you want to pin an exact `v3.<version>` tag
instead of the moving `stable` alias; then change every palaia image line
together: `netns`, `hub`, `addons` and `addons`' `PALAIA_SUPERVISOR_IMAGE`).
