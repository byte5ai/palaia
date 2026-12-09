# palaia add-on: managed browser

The container image for palaia's first official add-on (issue #493). It
gives agents a real, logged-in browser through MCP, and gives the owner a
live view of that browser's screen in the dashboard. palaia's add-on
supervisor starts it; the design is in
[ADR-008](../../decisions/008-addon-container-runtime.md).

One container runs:

- **Xvfb**, a virtual display `:99` (1280x800, 24-bit).
- **Playwright MCP** [`@playwright/mcp`](https://github.com/microsoft/playwright-mcp)
  `0.0.86` (pinned in `package.json` and `package-lock.json`), driving a
  **headed** Chromium (Playwright's Chrome for Testing build) on that display.
- **x11vnc** on the display, listening on `127.0.0.1:5900` inside the
  container only.
- **websockify** serving **noVNC** on port 6080, bridged to that local VNC.
- **tini**, which reaps zombie processes and forwards signals to the
  entrypoint script.

Image: `ghcr.io/byte5ai/palaia-addon-browser:<version>`, for `linux/amd64`
and `linux/arm64` (Raspberry Pi). Base: `node:22-trixie-slim` (Debian 13),
pinned by digest in the `Dockerfile`.

## Ports

| Port | What | Who reaches it |
|------|------|----------------|
| 8931 | MCP, streamable HTTP at `http://<container>:8931/mcp` | the hub, as an `http` upstream |
| 6080 | websockify: VNC over a WebSocket at `/websockify`; also noVNC's own page at `/vnc.html`, for development only | the hub, which relays only the WebSocket, behind dashboard sign-in |
| 5900 | VNC | nobody outside the container: bound to `127.0.0.1` |

Nothing is meant to be published on the host. The VNC stream has no
password of its own; the dashboard sign-in in front of it is the guard.
The dashboard brings its own noVNC client and never loads the page this
image serves. Never publish 6080 or 8931 directly.

## Volume

`/data` is the add-on's named volume. The browser profile lives in
`/data/profile` (cookies, local storage, logins), so it survives restarts and
image updates. Treat it as a credential: whoever has the volume has the
logged-in sessions.

The image contains an empty `/data` owned by uid/gid 1000. Docker fills a
new, empty named volume from it, so a fresh volume is writable without any
setup.

## Runtime posture

The image is built for exactly what the supervisor always applies:

```
--cap-drop ALL --security-opt no-new-privileges --read-only
--tmpfs /tmp --shm-size 256m --memory 1g --pids-limit 512
-v <volume>:/data      # and Init: true (docker's init as PID 1)
```

- Runs as uid/gid 1000 (`node`).
- Root filesystem read-only. Every runtime write goes to `/tmp` (`HOME`,
  X socket and lock, font and shader caches, Playwright output) or to
  `/data` (the profile).
- Chromium runs with `--no-sandbox`: its sandbox needs user namespaces or a
  setuid helper, both unavailable without capabilities. The container is the
  isolation boundary.
- Works with or without Docker's `--init`; the image's own tini runs as a
  subreaper below it.

Playwright MCP is started with:

```
--port 8931 --host 0.0.0.0 --allowed-hosts '*' --browser chromium
--no-sandbox --user-data-dir /data/profile --output-dir /tmp/playwright-output
--shared-browser-context
```

`--shared-browser-context` lets every MCP session use the one browser on the
persistent profile. Without it, a second session (for example the hub
reconnecting while its old session is still open) fails with "Browser is
already in use for /data/profile". With it, `browser_close` is refused; the
browser closes when the last session ends and starts again on the next tool
call. A session alone does not start Chromium; the first tool call does.

## Lifecycle

The entrypoint starts Xvfb, x11vnc, websockify and Playwright MCP in that
order and waits for each to be ready.

- If any of them exits, it stops the others and exits with status 1, so
  Docker's restart policy restarts the add-on as a whole.
- On `SIGTERM` (`docker stop`) it stops Playwright MCP first, which closes
  Chromium cleanly and writes the profile to disk, then the rest, and exits 0,
  well inside Docker's 10-second stop timeout.
- A Chromium profile lock left behind by a killed or replaced container is
  removed at start; only this container ever uses the profile.
- After a hard kill (`SIGKILL`, out of memory) Chromium may lose cookie
  changes from its last 30 seconds or so; local storage and everything older
  are kept.

The Docker `HEALTHCHECK` sends a real MCP `initialize` to
`http://127.0.0.1:8931/mcp` with node (no curl in the image) and closes the
session again. It is healthy only when the MCP server answers.

## Build

```bash
docker build -t palaia-addon-browser:dev v3/addons/browser
```

For the other architecture, with buildx:
`docker buildx build --platform linux/arm64 -t palaia-addon-browser:dev-arm64 --load v3/addons/browser`.
The Dockerfile has nothing architecture-specific; Playwright downloads the
matching Chromium build.

To move to a newer Playwright MCP, change the version in `package.json`, run
`npm install --package-lock-only` in this directory, check the CLI flags above
against that release's README, and rebuild.

## Smoke test

```bash
v3/addons/browser/smoke/smoke-test.sh palaia-addon-browser:dev
```

It needs only Docker. It starts the image under the posture above with a
brand-new volume and no published ports, then, from a second container on
the same network (using the image's own node as the client):

1. waits for `healthy` and checks that `/data` belongs to 1000:1000;
2. runs MCP `initialize` and `tools/list`, and calls `browser_navigate` to
   `https://example.com`, expecting the title "Example Domain";
3. fetches `:6080/vnc.html` (expects 200) and checks that port 5900 is
   refused;
4. sets a cookie and a local storage value, restarts the container while the
   browser is open, and reads both back;
5. checks that `docker stop` takes less than 10 seconds and exits 0.

It removes its container, volume and network at the end. CI
(`.github/workflows/v3-addon-browser.yml`) runs it on amd64 and arm64 for
every pull request that touches this directory.

To look at the screen by hand on a development machine, publish the noVNC
port to loopback only, e.g. add `-p 127.0.0.1:6080:6080` to the `docker run`
and open `http://127.0.0.1:6080/`.

## Release

A tag `addon-browser-v<version>` (an owner action) makes CI build both
architectures, run the smoke test, and push
`ghcr.io/byte5ai/palaia-addon-browser:<version>`. The run summary shows the
multi-arch digest; palaia's add-on index pins that digest, never the tag.
