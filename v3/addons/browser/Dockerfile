# palaia add-on: managed browser (issue #493, ADR-008).
#
# One container with a virtual display, a headed Chromium driven by
# Playwright MCP (streamable HTTP on :8931/mcp), and a noVNC view of that
# display (:6080/vnc.html). The VNC server itself listens on 127.0.0.1 only.
# See README.md next to this file for the ports, the volume and the runtime
# posture the add-on supervisor applies.
#
# Build context: this directory (v3/addons/browser).
#
# The base image is pinned by tag and digest, like v3/deploy/Dockerfile. To
# refresh it, resolve the digest again, e.g.
# `docker buildx imagetools inspect node:22-trixie-slim`, and update tag and
# digest together. The digest is the multi-arch index, so the same line
# builds for linux/amd64 and linux/arm64.
FROM node:22-trixie-slim@sha256:f0960f8dc047f358e3fb428f36ccba21732194fa5f0cac849f401e63e62fb9e6

ARG DEBIAN_FRONTEND=noninteractive

# Browsers live in the image, not in HOME, so the read-only root filesystem
# holds everything the browser needs to start.
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    NODE_ENV=production

WORKDIR /opt/palaia-browser

# Playwright MCP, pinned exactly through package.json and package-lock.json.
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund \
 && npm cache clean --force

# Display stack, VNC, noVNC and the init process, then Playwright's Chromium
# with its OS dependencies. `--no-shell` skips the headless shell: this image
# only runs the headed browser. The entrypoint starts it from a fixed path,
# `/usr/local/bin/palaia-chromium`, linked here to the one revision Playwright
# installed (the build fails unless there is exactly one; the folder is
# chrome-linux64 on amd64 and chrome-linux-arm64 on arm64), and Playwright MCP
# attaches to it over CDP.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      tini \
      xvfb \
      x11vnc \
      novnc \
      websockify \
 && ./node_modules/.bin/playwright-core install --with-deps --no-shell chromium \
 && set -- /ms-playwright/chromium-*/chrome-linux*/chrome \
 && [ "$#" -eq 1 ] && [ -x "$1" ] \
 && ln -s "$1" /usr/local/bin/palaia-chromium \
 && rm -rf /var/lib/apt/lists/* /root/.cache /root/.npm /tmp/*

# noVNC's index page is a directory listing on Debian; send the root to the
# viewer instead, with automatic connect and scaling to the window.
RUN printf '%s\n' \
      '<!DOCTYPE html>' \
      '<meta http-equiv="refresh" content="0; url=vnc.html?autoconnect=1&resize=scale">' \
      > /usr/share/novnc/index.html

COPY entrypoint.sh /usr/local/bin/palaia-browser-entrypoint
COPY healthcheck.mjs /opt/palaia-browser/healthcheck.mjs
COPY mcp-server.cjs /opt/palaia-browser/mcp-server.cjs

# Chromium (Chrome for Testing) reads managed policies from this directory.
# The root filesystem is read-only, so it points into /tmp, where the
# entrypoint writes the site-access policy at every start and then makes it
# read-only. Nothing else in /etc/opt/chrome_for_testing exists or can be
# created at runtime.
RUN mkdir -p /etc/opt/chrome_for_testing/policies \
 && ln -s /tmp/chromium-policies /etc/opt/chrome_for_testing/policies/managed

# /data is the add-on's named volume. Docker fills a new, empty named volume
# from this directory, ownership included, so it must exist and belong to
# uid/gid 1000 (the `node` user of the base image). It stays empty in the
# image: the browser profile is created at runtime under /data/profile.
RUN chmod 0755 /usr/local/bin/palaia-browser-entrypoint \
 && mkdir -p /data \
 && chown 1000:1000 /data \
 && chmod 0700 /data

# Every runtime write goes to /tmp (tmpfs) or /data (volume); the root
# filesystem is mounted read-only.
ENV HOME=/tmp/home \
    XDG_CACHE_HOME=/tmp/home/.cache \
    XDG_CONFIG_HOME=/tmp/home/.config \
    XDG_RUNTIME_DIR=/tmp/runtime \
    DISPLAY=:99

USER 1000:1000
WORKDIR /tmp

VOLUME ["/data"]
EXPOSE 8931 6080

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=3 \
  CMD ["node", "/opt/palaia-browser/healthcheck.mjs"]

# tini reaps zombies (Chromium leaves orphans) and forwards SIGTERM to the
# entrypoint script. `-s` registers it as a subreaper, so it also reaps when
# docker's own init (`--init`, `Init: true`) is PID 1 above it.
ENTRYPOINT ["/usr/bin/tini", "-s", "--", "/usr/local/bin/palaia-browser-entrypoint"]
