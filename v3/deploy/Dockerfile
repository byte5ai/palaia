# palaia v3 hub image — multi-stage build.
#
# Stage 1 (web-build): builds the dashboard (v3/web) with Vite. Kept generic
# on purpose — the web app is still a skeleton (SPEC-109 lands it properly);
# this stage just builds whatever `npm run build` currently produces and
# copies the resulting `dist/` forward. Nothing here assumes a specific set
# of routes or assets.
#
# Stage 2 (hub-build): installs the `palaia` Python package (uv, from
# the v3 workspace) into a virtualenv, without dev dependencies.
#
# Stage 3 (mcpb-build, mcpb-node): the `mcpb` CLI and template the hub builds each
# Claude Desktop extension download with (v3/tools/build-mcpb, SPEC-306).
#
# Stage 4 (runtime): slim Debian base with the hub's venv, the built
# dashboard, and nginx as the single public entry point — nginx serves the
# static dashboard and reverse-proxies `/api/*` (and, from SPEC-105 onward,
# the MCP mount point) to the hub process on a loopback-only internal port.
# Runs as a non-root user. No embedding models are baked in: they download
# on first use into the PALAIA_HOME volume (see v3/deploy/README.md).
#
# Base images (`node:26-slim`, `python:3.12.14-slim`, `uv:0.8`) are pinned by
# tag AND digest (issue #400): the tag stays for readability, the `@sha256:`
# freezes the exact image so a rebuild is reproducible and cannot silently
# pull a re-tagged layer. .github/dependabot.yml watches this directory, so
# Dependabot keeps each digest current — without a bot a digest pin rots into
# a frozen, unpatched base, which is why the pin and the bot ship together.
#
# The digests were resolved against the registry (Docker Hub / ghcr.io),
# never hand-written. To refresh one by hand, resolve it again — e.g.
# `docker buildx imagetools inspect node:26-slim --format '{{.Manifest.Digest}}'`
# — and update tag and digest together; never edit a digest to a value you
# have not resolved. The GitHub Actions in .github/workflows/v3-*.yml are
# likewise SHA-pinned (see the note at the top of v3-release.yml).

# ---------------------------------------------------------------------------
# Stage 1: web build
# ---------------------------------------------------------------------------
# Always built on the machine running the build (--platform=$BUILDPLATFORM), once
# for every target platform: the dashboard is platform-independent JavaScript,
# and building it again under arm64 emulation once hung for an hour (issue
# #821). Both runtime images copy this one output.
FROM --platform=$BUILDPLATFORM node:26-slim@sha256:ec7758ee051e457b468b32bde57b0879010b325bb9862718e9615225ce4aaae1 AS web-build
WORKDIR /web
# .npmrc must ride along: it carries legacy-peer-deps=true (see its own
# comment), without which `npm ci` fails peer resolution inside this image
# while passing everywhere the file is present.
COPY v3/web/package.json v3/web/package-lock.json v3/web/.npmrc ./
RUN npm ci
COPY v3/web/ ./
# src/lib/skills.ts inlines the client skill sources from ../../../clients/
# (v3/clients/skills/*/SKILL.md, via vite's ?raw imports) — from /web that
# resolves to /clients, so the skills must ride along or the build fails
# with UNRESOLVED_IMPORT.
COPY v3/clients/ /clients/
RUN npm run build
# Result: /web/dist — copied into the runtime stage below. If a future SPEC
# changes the web app's build output directory, only this COPY needs to
# follow along with vite.config.ts's `build.outDir`.

# ---------------------------------------------------------------------------
# Stage 2: hub build (uv-managed venv, no dev dependencies)
# ---------------------------------------------------------------------------
FROM python:3.12.14-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS hub-build
COPY --from=ghcr.io/astral-sh/uv:0.8@sha256:1d31be550ff927957472b2a491dc3de1ea9b5c2d319a9cea5b6a48021e2990a6 /uv /uvx /usr/local/bin/
WORKDIR /src
# The venv's console-script shebangs and the python symlink embed the path
# it was created at, so it must be built at the exact path the runtime
# stage will copy it to (venvs aren't relocatable) — hence UV_PROJECT_ENVIRONMENT
# rather than the workspace-default `.venv` under /src.
# --no-dev: runtime image never needs pytest/ruff/mypy/httpx.
ENV UV_PROJECT_ENVIRONMENT=/opt/palaia/venv
# Two-step sync (issue #405): the dependency layer is built from the
# manifests and the lockfile alone (`--no-install-project`), so an edit to
# the hub's own sources — or its tests — re-installs only the project, not
# every third-party wheel.
COPY v3/pyproject.toml v3/uv.lock ./
COPY v3/server/pyproject.toml ./server/pyproject.toml
COPY v3/sdk/pyproject.toml ./sdk/pyproject.toml
# The `mdns` extra is python-zeroconf for the mDNS announcer (see
# mdns_announce.py in the runtime stage): a deploy concern, not a hub
# feature, so it stays out of `palaia`'s default dependencies but comes from
# the lockfile like everything else (issue #626). Nothing in this image is
# installed outside the lockfile; the CI batch audits exactly these extras.
RUN uv sync --frozen --no-dev --no-editable --package palaia --extra embeddings --extra mdns --no-install-project
COPY v3/server/ ./server/
# about_palaia (issue #746) answers from the docs of this very build: the wheel
# packs the docs site's page sources (force-include in server/pyproject.toml),
# which it finds at ../site/docs from the server folder.
COPY v3/site/docs/src/content/docs/ ./site/docs/src/content/docs/
# The client skills the hub serves (issue #1074): the wheel packs them
# (force-include in server/pyproject.toml) from ../clients/skills.
COPY v3/clients/skills/ ./clients/skills/
RUN uv sync --frozen --no-dev --no-editable --package palaia --extra embeddings --extra mdns

# ---------------------------------------------------------------------------
# Stage 3: Claude Desktop extension tooling
# ---------------------------------------------------------------------------
# `GET /api/connect/mcpb` personalizes, packs and signs a fresh extension per
# download with the `mcpb` CLI, from the same template CI validates
# (palaia_hub/mcpb/template.py). The CLI is a Node program, so the runtime
# stage takes this stage's `node` binary along with the template (issue #594:
# the image once shipped neither, and every download answered 501). Same
# pinned base as the web build, so one digest bump covers both.
# The CLI and its dependencies are plain JavaScript (the lockfile has no
# native or per-platform package), so they are installed once on the build
# machine like the dashboard. Only the `node` binary has to match the target
# platform; it comes from the mcpb-node stage below, which runs nothing.
FROM --platform=$BUILDPLATFORM node:26-slim@sha256:ec7758ee051e457b468b32bde57b0879010b325bb9862718e9615225ce4aaae1 AS mcpb-build
WORKDIR /mcpb
COPY v3/tools/build-mcpb/package.json v3/tools/build-mcpb/package-lock.json ./
RUN npm ci
COPY v3/tools/build-mcpb/manifest.template.json v3/tools/build-mcpb/icon.png ./
COPY v3/tools/build-mcpb/proxy/ ./proxy/

# The node binary for the platform this image is built for. No RUN here, so
# nothing executes under emulation.
FROM node:26-slim@sha256:ec7758ee051e457b468b32bde57b0879010b325bb9862718e9615225ce4aaae1 AS mcpb-node

# Tailscale for the route gateway (SPEC-709): `palaia route-gateway` runs from
# this image in its own container and, for the route through an exit node of
# the owner's tailnet, starts tailscaled there in userspace networking mode.
# Only the two static binaries reach the runtime image. Pinned by version and
# by the SHA-256 Tailscale publishes next to each tarball
# (https://pkgs.tailscale.com/stable/<file>.sha256), the same release
# palaia-browser pins. To move to a newer release, change the version and both
# sums together. Downloaded on the build machine for the target architecture,
# so nothing here runs under emulation; same pinned base as the runtime.
FROM --platform=$BUILDPLATFORM python:3.12.14-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS tailscale
ARG TARGETARCH
ARG TAILSCALE_VERSION=1.106.6
RUN set -eu; \
    case "${TARGETARCH:-}" in \
      amd64) sum=c5913f5e0ffe507759df6bdc318c6668b808dd798dd48ccdb085403c3b702eb7 ;; \
      arm64) sum=76acc25127c51ea02241030e996e986144d8b9e1097140bba84bd37853ed0c28 ;; \
      *) echo "no Tailscale build pinned for architecture '${TARGETARCH:-}' (build with BuildKit)" >&2; exit 1 ;; \
    esac; \
    name="tailscale_${TAILSCALE_VERSION}_${TARGETARCH}"; \
    python3 -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' \
      "https://pkgs.tailscale.com/stable/${name}.tgz" /tmp/tailscale.tgz; \
    echo "${sum}  /tmp/tailscale.tgz" | sha256sum -c -; \
    mkdir /out; \
    tar -xzf /tmp/tailscale.tgz -C /out --strip-components=1 "${name}/tailscale" "${name}/tailscaled"

# ---------------------------------------------------------------------------
# Stage 4: runtime
# ---------------------------------------------------------------------------
FROM python:3.12.14-slim@sha256:f77ac9e44ae96ef2c90b8053ea08c31f8be030f824196b0ae4db6d462c84e51f AS runtime

# nginx: single public entry point (static dashboard + reverse proxy to the
# hub's internal port). curl: used by the HEALTHCHECK below. gettext-base:
# provides envsubst, used to render nginx.conf.template at container start.
# git: every vault is a git repository, and the vault engine drives it
# through the `git` binary (palaia_hub/vault/gitlayer.py). Without it,
# creating a vault fails with "No such file or directory: 'git'".
# libatomic1: the `node` binary from stage 3 links against it, and the Python
# base does not carry it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx-light curl gettext-base git libatomic1 \
    && rm -rf /var/lib/apt/lists/*

# A fixed uid/gid, never "whatever the base image hands out next" (issue
# #329): the app-store packages under stores/ bind-mount a host directory
# onto /data, and a bind mount keeps the host's ownership — so every package
# declares `user: "1000:1000"` and its SUBMIT.md says what to chown. 1000 is
# the conventional first non-system uid, the one Umbrel and Runtipi app
# packages commonly run as. Changing this number breaks every existing
# bind-mount install, so treat it as part of the image's contract.
RUN groupadd --system --gid 1000 palaia \
    && useradd --system --uid 1000 --gid palaia --create-home --home-dir /home/palaia \
       --shell /usr/sbin/nologin palaia

# Hub venv from stage 2 (already built at this exact path — see the
# UV_PROJECT_ENVIRONMENT note above).
COPY --from=hub-build /opt/palaia/venv /opt/palaia/venv
ENV PATH="/opt/palaia/venv/bin:${PATH}"

# Built dashboard, served by nginx.
COPY --from=web-build /web/dist /opt/palaia/dashboard

# Claude Desktop extension tooling from stage 3: the template with its `mcpb`
# CLI, and the `node` that runs it. PALAIA_MCPB_TEMPLATE_DIR (set below) is
# where palaia_hub/mcpb/template.py looks in an image with no checkout.
COPY --from=mcpb-node /usr/local/bin/node /usr/local/bin/node
COPY --from=mcpb-build /mcpb /opt/palaia/mcpb

# tailscale and tailscaled from the tailscale stage, for the route gateway's
# exit-node route (palaia_hub/netroute/tailscale_node.py). The hub never runs
# them.
COPY --from=tailscale /out/tailscale /out/tailscaled /usr/local/bin/

COPY v3/deploy/nginx.conf.template /opt/palaia/nginx.conf.template
COPY v3/deploy/entrypoint.sh /opt/palaia/entrypoint.sh
COPY v3/deploy/mdns_announce.py /opt/palaia/mdns_announce.py
# SPEC-701: the helper for the AI tools on the host, with its systemd units
# (v3/deploy/tools-helper/). Nothing in the container runs them: get-palaia.sh
# copies this folder out of the image it has just pulled (`docker create` +
# `docker cp`), so helper and hub always come from the same release.
COPY v3/server/src/palaia_hub/aitools/helper.py /usr/share/palaia/tools-helper/palaia-tools-helper.py
COPY v3/deploy/tools-helper/palaia-tools.socket v3/deploy/tools-helper/palaia-tools.service /usr/share/palaia/tools-helper/
# The Raspberry Pi appliance's host updater with its configuration and units
# (v3/deploy/pi-image/), the files pi-image/build.sh installs. Nothing in the
# container runs them either: the Pi's updater copies them out of the image
# it updates to, so its next run is that release's updater (issue #1237).
COPY v3/deploy/palaia-updater.py /usr/share/palaia/pi-updater/palaia-updater
COPY v3/deploy/pi-image/updater.conf v3/deploy/pi-image/systemd/palaia-updater.path v3/deploy/pi-image/systemd/palaia-updater.service v3/deploy/pi-image/systemd/palaia-updater-setup.service /usr/share/palaia/pi-updater/
RUN chmod +x /opt/palaia/entrypoint.sh \
    && mkdir -p /var/lib/nginx/body /tmp/nginx \
    && chown -R palaia:palaia /var/lib/nginx /tmp/nginx

# Data directory for PALAIA_HOME (mounted as a volume in compose/the
# one-liner). Owned by the non-root user up front so first run doesn't hit
# a permission error on a freshly created named volume (Docker copies the
# image's ownership into a new named volume). A *bind* mount keeps the
# host directory's ownership instead — that is what the fixed uid above
# and the `user:` line in every store package are for.
RUN mkdir -p /data && chown palaia:palaia /data

# SPEC-501: which release stream this exact image belongs to. Baked at
# build time by the release workflow (v3-release.yml passes
# `--build-arg PALAIA_CHANNEL=<stable|beta|edge>`, matching the GHCR tag(s)
# that build is pushed under) — never guessed at runtime, since a tag alone
# doesn't tell a running container which tag it was pulled by. A local
# `docker build` with no --build-arg stays "edge", same as config.py's own
# default for an un-imaged dev run.
ARG PALAIA_CHANNEL=edge

ENV PALAIA_HOME=/data \
    PALAIA_HOST=127.0.0.1 \
    PALAIA_PORT=8421 \
    PUBLIC_PORT=8420 \
    CLOUD_PORT=8422 \
    PALAIA_MDNS_ENABLED=1 \
    PALAIA_MCPB_TEMPLATE_DIR=/opt/palaia/mcpb \
    PALAIA_CHANNEL=${PALAIA_CHANNEL}

# Documented Watchtower-compatible opt-in label (SPEC-501 deliverable #4):
# https://containrrr.dev/watchtower/container-selection/ — an operator
# running Watchtower with `--label-enable` gets palaia included without any
# palaia-specific Watchtower configuration. palaia itself never runs
# Watchtower, and the dashboard never assumes it is running — this label
# only makes the *option* discoverable for operators who already use it.
LABEL com.centurylinklabs.watchtower.enable="true"

# 8420: the dashboard and everything else (the private door). 8422: the
# cloud entry, AI-connection routes only (nginx.conf.template), for a tunnel.
# 8423: the tunnel door, the whole hub for a tunnel on the server (Public
# mode); get-palaia.sh publishes it on loopback where the image exposes it.
EXPOSE 8420 8422 8423
VOLUME ["/data"]

USER palaia
WORKDIR /home/palaia

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PUBLIC_PORT}/api/health" || exit 1

ENTRYPOINT ["/opt/palaia/entrypoint.sh"]
