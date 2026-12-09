# palaia add-on: managed browser

The container image for palaia's first official add-on (issue #493). It
gives agents a real, logged-in browser through MCP, and gives the owner a
live view of that browser's screen in the dashboard. palaia's add-on
supervisor starts it; the design is in
[ADR-008](../../decisions/008-addon-container-runtime.md).

One container runs:

- **Xvfb**, a virtual display `:99` (1280x800, 24-bit).
- **Chromium**, headed (Playwright's Chrome for Testing build), on that
  display and the persistent profile, open for the add-on's whole life: the
  owner signs in through it on the dashboard's screen whether an AI app is
  connected or not. Its DevTools port listens on `127.0.0.1:9222` only.
- **Playwright MCP** [`@playwright/mcp`](https://github.com/microsoft/playwright-mcp)
  `0.0.86` (pinned in `package.json` and `package-lock.json`), attached to
  that Chromium over CDP, so AI apps use the owner's tabs and sign-ins. It
  is started through `mcp-server.cjs`, which withholds the one tool that
  runs arbitrary code (see "Tools" below).
- **x11vnc** on the display, listening on `127.0.0.1:5900` inside the
  container only.
- **websockify** on port 6080 (VNC over a WebSocket), bridged to that local
  VNC.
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

## Settings: which websites

The add-on's settings decide which websites the browser may reach. They
arrive as environment variables (the field names, upper-cased):

| Field | Variable | Values |
|-------|----------|--------|
| `site_access` | `SITE_ACCESS` | `all` (the default): every website. `listed`: only the websites in `allowed_sites` |
| `allowed_sites` | `ALLOWED_SITES` | Domain names such as `example.com, mail.example.org`, separated by commas, spaces or new lines. Each one includes all its subdomains (`example.com` covers `www.example.com`); a leading `*.` is accepted and means the same |

palaia's bundled add-on index (`server/src/palaia_hub/market/data/starter-index.json`) declares them as follows. The dashboard's install form shows each field's `title`; leaving `site_access` unset means `all`:

```json
{
  "type": "object",
  "properties": {
    "site_access": {
      "type": "string",
      "enum": ["all", "listed"],
      "default": "all",
      "title": "Websites the browser may open: all, or only those listed below",
      "description": "All websites, or only the ones you list below."
    },
    "allowed_sites": {
      "type": "string",
      "title": "Allowed websites, when only listed ones (e.g. example.com, mail.example.org; subdomains included)",
      "description": "Only used when the browser may open listed websites only. Domain names separated by commas, such as example.com, mail.example.org. Each includes its subdomains."
    }
  }
}
```

With `listed`, Chromium itself enforces the list, for the AI apps and for the
owner on the screen alike (it is one browser):

- Pages, frames and redirects to any other site are refused ("blocked by
  administrator"), and so is every `file://` and `chrome://` address
  except the new-tab page. A managed policy (`URLBlocklist` `*` plus
  `URLAllowlist`) does this.
- Every other request a page makes (fetch, images, scripts, WebSockets,
  addresses given as IP numbers, the container's own loopback) goes to a
  proxy at `127.0.0.1:9` where nothing listens, and fails. Only the listed
  sites bypass it (policy `ProxySettings`).
- WebRTC may not send UDP around that proxy (policy `WebRtcIPHandling`).
- Chromium does not even look up the name of a site that is not listed
  (`--host-resolver-rules`), so a page cannot leak data through DNS
  queries.

The entrypoint writes the policy to `/tmp/chromium-policies` (the image links
`/etc/opt/chrome_for_testing/policies/managed` there, as the root filesystem
is read-only) and then makes the file and its folder read-only, so nothing
running in the container can change or add a policy afterwards.

Consequences the owner should know:

- Sites load their pictures, scripts and fonts from other domains (a CDN, a
  separate static domain). Those have to be listed too, or the page loads
  incompletely.
- Signing in through another provider ("Sign in with Google") needs that
  provider's domain on the list.
- A misconfiguration stops the add-on with a message in its log instead of
  starting a browser that reaches nothing: `listed` with an empty list, a
  value of `site_access` other than `all` or `listed`, or an entry that is
  not a domain name.

## Tools

The add-on offers Playwright MCP's core tools; the optional `vision`, `pdf`
and `devtools` sets are not switched on. One core tool is withheld:
`browser_run_code_unsafe` runs arbitrary JavaScript in the Playwright MCP
process (its own description calls it "RCE-equivalent"). No flag or config
file switches it off, so `mcp-server.cjs` removes it from the list Playwright
MCP builds its tool set from before the server starts, and refuses to start
if a new Playwright MCP version no longer has it where expected. An AI app
that a web page talked into calling it could otherwise read and send
anything the process can reach and rewrite the site-access policy.
`browser_evaluate`, which runs JavaScript inside the page and so under the
browser's own rules, stays.

palaia itself marks every result of this add-on as untrusted content
written by third parties, because it declares the `network` permission
(the hub's `palaia_hub.upstream.untrusted`).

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

Chromium is started by the entrypoint with `--user-data-dir /data/profile
--no-sandbox --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222`,
maximized to the display, and with `--host-resolver-rules` when site access
is `listed` (see "Settings"). Playwright MCP is started through
`mcp-server.cjs` with:

```
--port 8931 --host 0.0.0.0 --allowed-hosts '*'
--cdp-endpoint http://127.0.0.1:9222 --output-dir /tmp/playwright-output
--shared-browser-context
```

Playwright MCP does not start a browser of its own: launched with
`--user-data-dir` it would open Chromium on the first tool call and close it
when the last AI app disconnects, and the owner would see a black screen
while nothing is connected. Attached over CDP it uses the one browser that is
always open, and every MCP session shares its pages
(`--shared-browser-context`).

## Lifecycle

The entrypoint starts Xvfb, x11vnc, websockify, Chromium and Playwright MCP
in that order and waits for each to be ready.

- If any of them exits, it stops the others and exits with status 1, so
  Docker's restart policy restarts the add-on as a whole.
- On `SIGTERM` (`docker stop`) it stops Playwright MCP first, then Chromium,
  which writes the profile to disk on `SIGTERM`, then the rest, and exits 0,
  well inside Docker's 10-second stop timeout.
- If the owner closes Chromium's last window on the screen, Chromium exits
  and the add-on restarts with a fresh window, profile intact.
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
against that release's README, check that `mcp-server.cjs` still mirrors
that release's `cli.js`, and rebuild. The smoke test fails if the withheld
tool comes back.

## Smoke test

```bash
v3/addons/browser/smoke/smoke-test.sh palaia-addon-browser:dev
```

It needs only Docker. It starts the image under the posture above with a
brand-new volume and no published ports, then, from a second container on
the same network (using the image's own node as the client):

1. waits for `healthy`, checks that `/data` belongs to 1000:1000 and that
   Chromium is already running;
2. runs MCP `initialize` and `tools/list`, and calls `browser_navigate` to
   `https://example.com`, expecting the title "Example Domain"; Chromium must
   still be running after that session ended;
3. fetches `:6080/vnc.html` (expects 200) and checks that ports 5900 (VNC)
   and 9222 (DevTools) are refused;
4. sets a cookie and a local storage value, restarts the container while the
   browser is open, and reads both back;
5. checks that `docker stop` takes less than 10 seconds and exits 0;
6. starts it again with site access `listed` and only `example.com`:
   a request from that page to `https://example.org` must fail while one to
   `example.com` loads, `https://example.org` must be refused as a page, and
   neither the policy file nor a new file in its folder can be written from
   inside the container;
7. starts it with `listed` and an empty list and expects it to stop with a
   message saying so.

Step 2 also checks that `browser_run_code_unsafe` is not offered.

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
