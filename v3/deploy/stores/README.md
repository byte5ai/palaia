# App-store packages (SPEC-501)

MASTERPLAN §9.2: palaia installable where self-hosters already shop.
Every subdirectory here is a ready-to-submit package for one store,
pinning the GHCR image (SPEC-112) at the `stable` channel tag and setting
`PALAIA_DEPLOYMENT` to that platform's name — the field
`GET /api/update/check`'s guidance reads to point the dashboard's "Update
available" banner at the right place (`v3/server/src/palaia_hub/update.py`).

| Directory | Platform | Route |
|---|---|---|
| `umbrel/` | Umbrel | PR to `getumbrel/umbrel-apps`, or a self-hosted Community App Store |
| `casaos/` | CasaOS | PR to `IceWhaleTech/CasaOS-AppStore`, or a third-party store by URL |
| `runtipi/` | Runtipi | Publish your own app store (official repo is closed to new apps) |
| `truenas/` | TrueNAS SCALE | PR to `truenas/apps`, `community` train |

There is no Home Assistant package: Home Assistant gives an app no way to
start containers, so palaia's add-ons could not run there, and every
install path must offer the same functions (ADR-008 Decision 6).

Submitting any of these is an owner action — see each directory's own
`SUBMIT.md` for the exact
steps, what was verified against a real listing versus inferred from
docs, and what to update on every release.

## What's shared across every package

- **Image**: `ghcr.io/byte5ai/palaia:stable` — never `beta` or `edge`. A
  store listing is what a new user finds first; it should always install
  the same thing `docker compose up -d` against the shipped
  `v3/deploy/docker-compose.yml` would.
- **`PALAIA_DEPLOYMENT`**: set to that platform's own name
  (`umbrel`/`casaos`/`runtipi`/`truenas`), so the
  dashboard's update banner says "open $STORE to update" by name instead
  of showing the compose helper a store user has no use for (SPEC-501
  deliverable #4 — see `update_guidance` in
  `v3/server/src/palaia_hub/update.py`).
- **Runs as uid/gid `1000:1000`**: `v3/deploy/Dockerfile` pins the image's
  non-root user to that pair (issue #329), and every package declares it
  (`user: "1000:1000"` in the compose files; `run_as_context` for TrueNAS).
  Named volumes take the image's ownership automatically; the bind mounts
  these stores use keep the *host's* — so each `SUBMIT.md` carries the
  one-line `chown -R 1000:1000 <data dir>` a user needs if the first boot
  logs a `PermissionError` under `/data`.
- **The add-on supervisor** (ADR-008): every package starts a second
  container from the same image (`palaia supervisor`) next to the hub. It
  is the only palaia container with docker access, runs as root with every
  capability dropped except CHOWN, has no network and a read-only root
  filesystem, and shares only a control folder (`/run/palaia-addons`) with
  the hub. With a network route set in the dashboard, it also starts a
  `palaia-route` gateway container from the same image, which has internet
  access. CasaOS, Runtipi and TrueNAS give it the host's docker socket,
  as their Portainer apps get it. Umbrel refuses the host socket in its
  linter, so the Umbrel package brings its own Docker daemon (`docker`,
  `docker:dind`, privileged, as Umbrel's Portainer app does), listening
  only on a socket in the app's data folder. That daemon and the hub share
  one network namespace held by the `netns` service, so the hub reaches
  add-ons by address and no other Umbrel app can.
  `server/tests/deploy/test_addon_supervisor_deploy.py` holds every
  package to this.
- **Jargon-free copy**: every description/tagline a store actually shows
  a browsing user avoids palaia's own internal vocabulary (checked
  against `palaia_addon_sdk.jargon`'s shared blocklist in
  `server/tests/deploy/test_store_manifests.py` — the same blocklist the
  add-on SDK and skill lint already use).
- **Icon**: `icon.png` (or `logo.png` for Runtipi) in each package
  directory is palaia's app icon, the same file as the MCPB bundle's own
  `v3/tools/build-mcpb/icon.png`. Its source is `v3/design/app-icon.svg`
  (the logo of the palaia website on its dark background). After changing
  the SVG, render it at 512 × 512 in headless Chromium (for example
  `chromium --headless --screenshot=icon.png --window-size=512,512
  v3/design/app-icon.svg`) and copy the PNG over all five files.

## First boot on a bind mount (owner check, issue #329)

None of this can be exercised here (no store host, no docker daemon), so
the uid fix is verified mechanically only —
`server/tests/deploy/test_container_uid.py` pins the Dockerfile's uid/gid
and every package's `user:` declaration, and the docker smoke test asserts
the running container's uid on CI. Whether a *real* first boot on each
platform's bind mount succeeds is a one-time owner check; record the result
here so the packages are not submitted on an assumption.

| Platform | Data directory as mounted | First boot writes `/data`? | Checked on |
|---|---|---|---|
| Umbrel | `${APP_DATA_DIR}/data` | not yet run | — |
| CasaOS | `/DATA/AppData/palaia/data` | not yet run (expected to need the `chown` in its `SUBMIT.md`) | — |
| Runtipi | `${APP_DATA_DIR}/data` | not yet run | — |
| TrueNAS SCALE | the dataset picked at install | not yet run | — |

## Validation

`server/tests/deploy/test_store_manifests.py` — one pydantic model per
platform, built from that platform's own docs and (where reachable) a
real currently-listed app's manifest, since none of Umbrel/CasaOS/Runtipi
publish a standalone offline schema document to run a linter against.
Each model's docstring cites its source. Run it with the rest of the
suite: `uv run pytest server/tests -q` from `v3/`.
