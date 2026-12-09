# ADR-008: Add-on containers run under a separate supervisor, never through the hub's own docker access

- **Status:** Accepted (2026-12-09), except Decision 6 (store platforms), which is still open
- **Date:** 2026-12-09
- **Deciders:** owner; drafted by Claude. Closes MASTERPLAN §15 open decision #4.

## Context

MASTERPLAN §5.3 makes containerized add-ons the core of palaia's own add-on
store, and §15 open decision #4 deferred how palaia starts them to a
"docker-socket ADR" that was never written. On 2026-12-09 the owner decided
that the managed browser (#493) is needed as an add-on in any case, and the
first official add-ons (#512) are due now. Checked against `main` on
2026-12-09:

1. **No standard install can start an add-on container today.**
   `market/docker_runtime.py` (SPEC-304) runs every container add-on as
   `docker run --rm -i <image>`, a child process of a `stdio` upstream. The
   runtime image (`deploy/Dockerfile`) has no `docker` CLI, and neither the
   one-liner (`get-palaia.sh`: `docker run … --cap-drop ALL --read-only`),
   nor `deploy/docker-compose.yml`, nor the Pi unit
   (`pi-image/systemd/palaia.service`) gives the hub a docker socket.
2. **The docker socket is root on the host.** Whoever can talk to the
   Docker API can start a privileged container with `/` mounted
   ([Docker: daemon attack surface](https://docs.docker.com/engine/security/#docker-daemon-attack-surface)).
   The hub is the component most exposed to the outside: its cloud entry
   is reachable from the internet through a tunnel or Funnel, it parses
   untrusted MCP traffic, and it is hardened precisely because of that
   (`--cap-drop ALL`, `--read-only`, `no-new-privileges`, uid 1000).
3. **The add-ons that matter are long-running services, not stdio
   children.** The managed browser keeps a logged-in profile between agent
   calls and serves a screen stream to the dashboard (ADR-007 draft in the
   closed PR #515). A `docker run -i` child dies with its session and has
   no second port.
4. **App-store installs do not hand out the socket.** Home Assistant
   mounts it only read-only and only with protection mode off
   (`docker_api`, [app configuration](https://developers.home-assistant.io/docs/add-ons/configuration)).
   palaia also ships for Umbrel, CasaOS, Runtipi and TrueNAS
   (`deploy/stores/`); their store rules for socket access are unverified,
   and none is a place to depend on it.
5. **Home Assistant solved the same problem with a Supervisor:** a
   separate component owns the container runtime, and Home Assistant
   Core asks it through an API restricted by role. MASTERPLAN §5.3 names
   Home Assistant's add-on store as the model.

## Decision

1. **The hub never gets docker access.** No socket, no `docker` CLI in the
   hub container, now or later.

2. **A separate add-on supervisor owns the container runtime.** It runs as
   its own container (`palaia-addons`) from the same image with its own
   entrypoint, so there is no second image to build and publish. It is the
   only palaia component with the docker socket, and it talks to the
   Docker Engine API directly over that socket (no CLI). It has no network
   listener: the hub reaches it only through a unix socket on a volume the
   two share, authenticated with a token both read from that volume.
   **Every install sets it up and starts it by default** (owner,
   2026-12-09: without it the add-on function is not usable). There is
   no switch to turn it off in the dashboard.

3. **The supervisor enforces the limits; the hub cannot widen them.** Its
   API knows add-ons, not containers: install (image pinned to a digest),
   start, stop, update, remove, status, logs. Every container it creates
   gets the posture `docker_runtime.py` already applies (all capabilities
   dropped, `no-new-privileges`, memory and process ceilings, read-only
   root unless the manifest declares `filesystem`) plus fixed rules no
   request can override:
   - never privileged, never host network, PID or IPC, never devices;
   - **no host paths**: storage is only a named volume per add-on that the
     supervisor creates and owns;
   - no published ports to the outside (see 5);
   - only containers it labeled itself can be stopped, updated or removed.

   A compromised hub can therefore start an image the owner never chose,
   but only inside these limits. It cannot gain root on the host through
   the supervisor.

4. **Add-ons are long-running MCP servers over HTTP.** A container add-on
   serves streamable HTTP on a port its manifest declares. Once it is
   healthy, the hub connects to it as an `http` upstream, with the
   existing per-profile grants, secrets and health monitor. Docker's
   restart policy keeps it running. An optional second declared port
   serves a web view (the browser's noVNC), which the hub proxies only
   behind the owner's dashboard sign-in. This replaces SPEC-304's
   `docker run -i` stdio model for container add-ons. That is a deviation
   from SPEC-304 deliverable #1, to be amended with the implementation.

5. **Networks.** Add-on ports are never reachable from outside the host;
   only the hub reaches them. An add-on without the `network` permission
   sits on an internal Docker network with no egress. With `network`, it
   also gets an egress network. How the hub joins depends on its
   networking (a bridge network on the one-liner, host networking under
   compose and on the Pi). That is SPEC detail, held to this invariant.

6. **Where palaia cannot run the supervisor, the platform runs the
   add-on.** On Home Assistant and the other app stores, a palaia add-on
   ships as its own store app built from the same image. The owner adds
   its address in palaia like any `http` upstream, or palaia detects it
   where the platform offers discovery. The dashboard says plainly that
   container add-ons install through the platform's store there. Remote
   add-ons and registry entries work everywhere either way.

7. **Images.** The supervisor pulls only by digest. Entries in palaia's
   signed index (#409) carry the digest. Any other image (a hand-added
   entry, an OCI listing from the registry) is pinned to the digest
   resolved at install and is shown to the owner on the consent screen.
   An update changes the digest only after the owner consents again.

## Alternatives considered

- **Mount the socket into the hub (SPEC-304 as written).** Simplest, but
  it makes the most exposed component root on the host (Context 2), and
  it undoes the hub's own hardening. Rejected.
- **A socket-filtering proxy in front of the hub** (e.g. a docker socket
  proxy that allows only some API endpoints). Endpoint filters cannot see
  request bodies. Once "create container" is allowed, so are
  `Privileged: true` and a bind mount of `/`. A filter would have to
  parse and validate every create request, which is the supervisor
  described above, only without its add-on-level API. Rejected as the
  sole guard.
- **Static companion services in compose** (the ADR-007 draft's route for
  the browser). No socket, but there is no install from the dashboard, and
  every add-on means editing the deployment. It stays the store-platform
  fallback (Decision 6), not the main route.
- **Docker-in-Docker, rootless Podman, sysbox or gVisor.** Each needs
  privileged mode or host-level setup that the one-liner, the Pi image and
  the stores cannot assume. These could be optional hardening later, not
  the base.
- **Add-ons as processes inside the hub container** (npx/uvx). No
  isolation from the hub's data and secrets, a larger hub image, and no
  way to ship a browser stack. Rejected for palaia's own add-ons;
  registry packages keep this path only where the runner already exists
  (#735).

## Consequences

- **Security:** palaia gains one root-equivalent component, small and
  never reachable over the network, in exchange for keeping the exposed
  hub unprivileged. The threat model gets the supervisor, its API and the
  add-on volumes as assets. A logged-in browser profile counts as a
  credential (ADR-007 draft).
- **Deployment:**
  - `get-palaia.sh`, `docker-compose.yml` and the Pi unit start a second
    container with the socket and the shared control volume.
  - Updates replace both containers together (same image, same tag).
  - The dashboard shows the supervisor's state.
  - The store packages stay single-container (Decision 6).
- **Code:**
  - A supervisor module and entrypoint.
  - The hub's container install path changes from `docker_runtime.py`
    (stdio) to a supervisor client plus an `http` upstream.
  - SPEC-304 is amended.
  - SPEC-604 backups decide whether add-on volumes are included (the
    browser profile is sensitive).
  - The add-on SDK (SPEC-406) templates an HTTP server instead of stdio.
- **Unblocks:** #493 (managed browser) and #512 (first official add-ons;
  Fetch as the first, small end-to-end case). A Filesystem add-on gets
  only its own volume. Host folders stay out by rule 3.
- **Effort (estimate, not measured):**
  - Supervisor with tests: 4–5 days.
  - Hub client, install and update path: 3 days.
  - Installer, compose and Pi: 2 days.
  - Docs and threat model: 1 day.
  - Total: about two weeks before the first add-on ships.
- **Owner decisions (2026-12-09):**
  1. The direction is accepted: a separate supervisor, never the socket
     in the hub.
  2. The supervisor is always installed and enabled by default: "without
     it the add-on function would not be usable".
  3. Still open: on the store platforms, add-ons as separate store apps
     (Decision 6), or no container add-ons there at all for now.
