# ADR-008: Add-on containers run under a separate supervisor, never through the hub's own docker access

- **Status:** Accepted (2026-12-09)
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
4. **The app stores differ on docker access.** palaia has store packages
   for Umbrel, CasaOS, Runtipi, TrueNAS and Home Assistant
   (`deploy/stores/`). Checked against each store's own Portainer app on
   2026-12-09:
   - CasaOS, Runtipi and TrueNAS let a store app mount the docker socket
     (`IceWhaleTech/CasaOS-AppStore` `Apps/Portainer`,
     `runtipi/runtipi-appstore` `apps/portainer`, `truenas/apps`
     `ix-dev/community/portainer`: `add_docker_socket()`).
   - Umbrel's Portainer app runs its own Docker daemon inside the app
     (`docker:dind`, `privileged: true`, socket under the app's data
     directory) instead of the host socket (`getumbrel/umbrel-apps`
     `portainer`).
   - Home Assistant mounts the socket only read-only and only with
     protection mode off (`docker_api`,
     [app configuration](https://developers.home-assistant.io/docs/add-ons/configuration)),
     so a Home Assistant app cannot start containers.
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
     supervisor creates and owns. It labels the volume with an id of its own
     and the marketplace entry it was made for, and neither mounts nor
     deletes a volume other than the one the hub names (amendment
     2026-12-25: the volume's name is shared by several entry ids, and the
     hub's record may come from an older backup);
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
   (`web_port`) serves the add-on's screen as VNC over a WebSocket at
   `/websockify` (the browser's websockify). The hub relays only that
   WebSocket, as `/api/market/installed/{key}/screen`, behind the owner's
   dashboard sign-in and a one-time ticket; the VNC client is part of the
   dashboard build. The hub never proxies an add-on's web pages: served
   under the hub's address, their script would act with the dashboard's
   rights (issue #493). This replaces SPEC-304's
   `docker run -i` stdio model for container add-ons. That is a deviation
   from SPEC-304 deliverable #1, to be amended with the implementation.

5. **Networks.** Add-on ports are never reachable from outside the host;
   only the hub reaches them. An add-on without the `network` permission
   sits on an internal Docker network with no egress. With `network`, it
   also gets an egress network. How the hub joins depends on its
   networking (a bridge network on the one-liner, host networking under
   compose and on the Pi). That is SPEC detail, held to this invariant.

6. **Every install path offers the same functions, or palaia does not
   offer it.** A user must never find out after installing that their
   install path cannot run add-ons (owner, 2026-12-09).
   - The store packages for CasaOS, Runtipi and TrueNAS ship the
     supervisor as a second service with the host socket, as the one-liner
     and compose do.
   - The Umbrel package ships the supervisor with its own Docker daemon
     inside the app (Context 4), so add-on containers run there, not on
     Umbrel's host daemon. Rule 3 applies to that daemon unchanged.
   - **The Home Assistant package is dropped.** Home Assistant offers no
     way for an app to start containers (Context 4), and shipping every
     add-on as its own Home Assistant app would give each add-on a second
     route to build and test. It comes back only if Home Assistant offers
     a clean way.

7. **Images.** The supervisor pulls only by digest. Entries in palaia's
   signed index (#409) carry the digest. Any other image (a hand-added
   entry) is pinned to the digest resolved at install and is shown to the
   owner on the consent screen. (OCI listings from the official MCP
   registry were a third case until the registry stopped being a
   marketplace source on 2026-12-12, see SPEC-303.)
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
  every add-on means editing the deployment. Rejected.
- **Each add-on as its own app on the store platforms** (the earlier draft
  of Decision 6). Works on Home Assistant, but every add-on needs a second
  package per store, and the user installs add-ons in two places. Rejected.
- **Docker-in-Docker, rootless Podman, sysbox or gVisor everywhere.** Each
  needs privileged mode or host-level setup that the one-liner and the Pi
  image cannot assume. Docker-in-Docker is used only on Umbrel, where the
  host socket is not offered (Decision 6). The others could be optional
  hardening later, not the base.
- **Add-ons as processes inside the hub container** (npx/uvx). No
  isolation from the hub's data and secrets, a larger hub image, and no
  way to ship a browser stack. Rejected for palaia's own add-ons;
  registry packages kept this path only where the runner already existed
  (#735), until the official MCP registry stopped being a marketplace
  source on 2026-12-12 (SPEC-303). No marketplace entry starts a process
  in the hub since then.

## Consequences

- **Security:** palaia gains one root-equivalent component, small and
  never reachable over the network, in exchange for keeping the exposed
  hub unprivileged. The threat model gets the supervisor, its API and the
  add-on volumes as assets. A logged-in browser profile counts as a
  credential (ADR-007 draft).
- **Deployment:**
  - `get-palaia.sh`, `docker-compose.yml`, the Pi unit and the CasaOS,
    Runtipi, TrueNAS and Umbrel packages start a second container with
    the socket (on Umbrel, its own daemon) and the shared control volume.
  - Updates replace both containers together (same image, same tag).
  - The dashboard shows the supervisor's state.
  - `deploy/stores/home-assistant/` is removed, and the install docs,
    MASTERPLAN §9.2 and SPEC-501 drop Home Assistant as an install path.
- **Code:**
  - A supervisor module and entrypoint.
  - The hub's container install path changes from `docker_runtime.py`
    (stdio) to a supervisor client plus an `http` upstream.
  - SPEC-304 is amended.
  - SPEC-604 backups decide whether add-on volumes are included (the
    browser profile is sensitive).
  - The add-on SDK (SPEC-406) templates an HTTP server instead of stdio.
- **Unblocks:** #493 (managed browser) and #512 (first official add-ons).
  The owner decided on 2026-12-09 not to build a Fetch or a Filesystem
  add-on for now; the browser is the first add-on. Host folders stay out
  by rule 3.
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
  3. Every install path offers the same functions: the store packages
     ship the supervisor, and the Home Assistant package is dropped
     (Decision 6). "Ich finde es problematisch verschiedene
     Installationswege dem User anzubieten und hinterher zu sagen: Ätsch,
     über Deinen Weg kannst Du relevante Funktionen gar nicht nutzen."
     "HA-Paket fällt weg."

## Amendment 2026-12-21: the network route (SPEC-709, issue #1242)

The owner can send everything palaia runs through an upstream proxy or an
exit node of the owner's tailnet instead of this server's own connection
(company networks that allow traffic only through a proxy, services that
refuse datacenter address ranges, a fixed egress address). Rules 3 and 5
change as follows; everything else stands.

1. **The supervisor runs one container that is no add-on: the route
   gateway** (`palaia-route`). It runs from the supervisor's own image
   (read off the supervisor's own container; where the supervisor drives a
   daemon of its own, as on Umbrel, `PALAIA_SUPERVISOR_IMAGE` names it),
   with the command `palaia route-gateway`, so there is still no second
   image. Its posture is fixed like an add-on's: the image's non-root user,
   all capabilities dropped, `no-new-privileges`, read-only root, a tmpfs
   `/tmp`, memory and process ceilings, no published port, no host path,
   only its own volume (`palaia-route-data`, the Tailscale device's state).
   The hub hands the supervisor its configuration (`PUT /v1/route`), which
   the supervisor passes on unread; it carries the route's credentials and
   is never logged or put in a label. It runs only while some component
   uses a route, and a changed configuration or a new image recreates it.

2. **A routed add-on loses the egress network.** An add-on with the
   `network` permission on a route gets the route's proxy settings in its
   environment and is not joined to the egress network; the gateway joins
   the add-on's internal network under the alias `palaia-route` and is its
   only way out. Without the gateway it has none (fail closed). The route
   is not part of the spec's fingerprint, which stays the hub's approval
   identity; it has its own label, and a different route recreates the
   container. An add-on without `network` gets no route and still has no
   egress.

3. **A routed script step (SPEC-704) runs on a network of its own.** A
   step with internet access on a route runs on an internal network made
   for that one step, which the gateway joins, instead of the egress
   network; the network is removed when the step ends, however it ends.

4. **Networks.** The gateway has its own bridge network with egress
   (`palaia-route`); a bridge hub joins it, a host-network hub and the host
   reach the gateway by address. Rule 5's invariant holds: no add-on port
   and no gateway port is reachable from outside the host, and the gateway
   refuses connections to the networks it is attached to, so an add-on
   cannot use it to reach another add-on.
