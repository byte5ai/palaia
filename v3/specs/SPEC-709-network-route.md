---
id: SPEC-709
title: Network route — how everything palaia runs reaches the internet
phase: 7
depends_on: [SPEC-302, SPEC-701, SPEC-703, SPEC-704]
model: opus-5
effort: high
status: in-progress
---

# SPEC-709: Network route

## Goal
Issue #1242. The owner chooses, for everything palaia runs, how it reaches
the internet: directly (the default), through an upstream proxy, or through
an exit node of the owner's tailnet. One setting for the whole server, with
an optional override per component: the hub itself, each add-on, each AI
tool on the server (its installer included). Typical reasons: a company
network that allows traffic only through a proxy, services that refuse or
limit requests from datacenter address ranges, a fixed and known egress
address.

The browser add-on had its own route setting (palaia-browser#9, #1204). It
becomes one case of this one: the same route types and words, set in one
place.

## Words
- **Route**: `direct` (this server's own connection), `proxy` (an HTTP or
  SOCKS5 proxy, optionally with user name and password) or `tailscale` (an
  exit node of the owner's tailnet).
- **Component**: `hub`, `addon:<addon key>`, `aitool:<claude|codex|agy|grok>`.
- **Server-wide route**: the route every component uses unless it has an
  override.
- **Override**: a component's own choice of `direct`, `proxy` or
  `tailscale`. There is one proxy and one exit node per server; an override
  chooses which of them (or direct) a component uses.
- **Route gateway**: a container palaia runs (`palaia-route`) that carries
  the traffic of every component on a `proxy` or `tailscale` route.

## Settings (config.yaml, `network:`)
```yaml
network:
  route: direct              # server-wide: direct | proxy | tailscale
  proxy_url: null            # http://host:port or socks5://host:port, no credentials
  proxy_username: null
  tailscale_exit_node: null  # the exit node's name or Tailscale IP address (IPv4 or IPv6)
  overrides:                 # component -> direct | proxy | tailscale
    "aitool:agy": tailscale
```
- Secrets, in the secret store (SPEC-302), never in config.yaml, a
  settings response, a log or a tool result:
  `network-proxy-password`, `network-tailscale-auth-key`. Each belongs to
  one address: the password to `proxy_url` and `proxy_username`, the auth key
  to `tailscale_exit_node`. The dashboard
  sends a new one write-only with `PUT /api/network`, which stores it only
  together with settings it accepts (a refused proxy address never leaves
  its password with the proxy set before); the write-only
  `PUT /api/secrets/<name>` and `DELETE /api/secrets/<name>` (and
  `palaia_secret_set`, `palaia_secret_delete`) also change them, for the
  address set now (a new one is refused while there is none), and a change
  re-applies the route. For these two names both need the `revision` of the
  settings the caller saw, compared under the route's lock: without it or
  with an old one they are refused (409) and nothing changes, so a
  credential meant for one address never reaches another. Other secrets take
  none. Both ways go through the same change of
  the network service (see "Consistency") and the same check of who may
  write the name: a secret an agent target names, or a held one, needs the
  owner's session on either way.
- The route keeps its credentials in a table of its own in the secret store,
  encrypted like every secret: one row per credential and address, found
  only through a hash of that address. The route uses the row of the address
  in `config.yaml` and nothing else; without one it has no credential, stays
  down where it needs one, and says so. The names above stay what the owner,
  the tools and an earlier version see: palaia writes them as a copy, and the
  route never reads them. An earlier version reads that copy with the address
  in `config.yaml`, so the copy is absent while the two could differ.
- The `network:` section holds only fields the release before knows: rc23
  refuses a section with an unknown field and does not start (issue #1271).
  `config.yaml` may get a new field here only once the release before it can
  read the file. Test builds of rc24 stored more; see "Consistency",
  "Earlier versions".
- A change of an address whose credential is stored has to say what the new
  address gets: a new credential, or none. Without that it is refused (422)
  and nothing changes. The dashboard's form asks for it; a change of an
  override, or of the server-wide route, touches neither addresses nor
  credentials.
- In the dashboard's form what is typed as password or auth key, and the
  choice to go on without one, belongs to the address shown at that moment:
  any change of the proxy address, the user name or the exit node clears
  both. A card that is not shown sends the saved address and no credential.
- A change names the settings it starts from (`revision`). One that starts
  from older ones is refused (409); the dashboard loads the current ones and
  says so. The revision stands for the settings and the two credentials in
  use, so it changes with either; it is keyed with a secret of this server
  and tells nothing about a credential. The dashboard's remove dialog sends
  the one it was opened with.
- Validation: `proxy_url` is `http://` or `socks5://` (`socks5h://` is
  accepted and stored as `socks5://`; the gateway always lets the proxy
  resolve names), host and port required, no user info, no path. Saving
  refuses port 0; a hub that has it stored (rc23 took it) still starts,
  with the proxy route down. `proxy` needs `proxy_url`; `tailscale` needs
  `tailscale_exit_node` and, until the gateway has signed in once, the auth
  key. A route a component uses that is missing its fields is refused with
  the field's name.
- Overrides for components that do not exist (an add-on that was removed)
  are dropped when the add-on is removed, and by the next change of the
  settings. Never by a change of a credential alone, and never while the list
  of add-ons cannot be read.

## How the route is applied
Every component on `direct` behaves as before (the hub's clients keep
following a proxy named in the hub's own environment, issue #1045). For
`proxy` and `tailscale` that environment is ignored, and:

| Component | Mechanism | Enforcement (no silent direct egress) |
|---|---|---|
| hub (updates check, marketplace, Telegram and messengers, webhooks, agent targets, upstream MCP servers and their sign-in, model APIs, credential gateway, sign-in providers) and script steps of palaia agents | every outbound HTTP client of the hub goes through one routed transport to the gateway; script steps get the proxy variables | the hub has no other client; script-step containers sit on an internal network whose only way out is the gateway |
| add-ons | the proxy variables in the container (or, for an add-on that takes the route through its own settings, those settings) | the add-on loses the shared egress network; the gateway joins the add-on's internal network as `palaia-route`, its only way out |
| AI tools, their status, sign-in and installer | the helper sets the proxy variables (plus each tool's extra switch) in the tool's environment | the helper confines each started process with Landlock to TCP connections to the gateway's port, palaia's own MCP port and port 53; where the kernel lacks Landlock network rules, the dashboard says the route is not enforced |

- Proxy variables: `HTTPS_PROXY`, `HTTP_PROXY`, `https_proxy`, `http_proxy`,
  `NO_PROXY`, `no_proxy`, and `NODE_USE_ENV_PROXY=1` for Node programs.
  The proxy URL is the gateway's, with a per-component credential; the
  owner's proxy password never leaves the gateway.
- Local and tailnet addresses always stay direct: `NO_PROXY` lists
  `localhost`, `127.0.0.0/8`, `::1`, `10.0.0.0/8`, `172.16.0.0/12`,
  `192.168.0.0/16`, `169.254.0.0/16`, `100.64.0.0/10`, `fc00::/7`,
  `fe80::/10`, `fd7a:115c:a1e0::/48`, `.local`, `.internal`, `.lan`,
  `.home.arpa`, `.ts.net`. The hub's transport also sends a name that
  resolves only to such addresses, and a single-label name, directly. When
  an add-on sends such a destination to the gateway anyway, the gateway
  connects it directly (never through the proxy or exit node): an add-on has
  no other way out. The hub and the AI tools reach local destinations on
  their own, so the gateway refuses those destinations for them (403).
  Loopback, multicast and every network the gateway itself is attached to
  are refused for everyone, so a component cannot use it to reach another
  add-on.
- An external server the hub starts as a process (a `stdio` upstream) gets
  the proxy variables of the hub's route; a route that cannot be used starts
  no process, and a new route (or a new gateway address) restarts them. The
  hub cannot hold such a process to the route.
- Docker image downloads (add-ons, updates) are made by Docker itself and
  follow Docker's own proxy setting, not this one. The server installer and
  Tailscale on the host are not routed either.

## Route gateway (`palaia route-gateway`)
- Runs as its own container `palaia-route`, started by the add-on
  supervisor from the supervisor's own image (no second image), posture as
  an add-on: all capabilities dropped, `no-new-privileges`, read-only root,
  tmpfs `/tmp`, memory and process ceilings, no published port, volume
  `palaia-route-data` at `/data` (the Tailscale device's state), restart
  `unless-stopped`. It runs only while some component uses `proxy` or
  `tailscale`.
- Networks: `palaia-route` (its own, with egress; a bridge hub joins it,
  the host reaches it by address), plus the internal network of every routed
  add-on and script step, with the alias `palaia-route`.
- Configuration: one environment variable `PALAIA_ROUTE_CONFIG`, JSON:
  ```json
  {"version": 2, "key": "<64 hex>", "default": "direct",
   "proxy": {"url": "socks5://proxy.example.net:1080", "username": "u", "password": "p"},
   "tailscale": {"exit_node": "home-router", "auth_key": "tskey-…", "hostname": "palaia-route"},
   "routes": {"hub": "proxy", "aitool-agy": "tailscale", "addon-browser": "tailscale"}}
  ```
  `version` is 2 (component credentials bound to their route, below).
  `default` is the server-wide route, for a component that has no entry in
  `routes`. `proxy`/`tailscale` are `null` when unused; the section of the
  `default` route is always there, also while every component has an
  override. A change recreates the
  container; the Tailscale state on the volume keeps the device signed in.
- Docker health check: any HTTP answer of `/status` on port 3128 (the
  hub image's own check asks the hub's port and does not apply). It says
  the gateway runs, not that its routes work.
- Listens on TCP 3128. Proxy requests (`CONNECT host:port`, and absolute-form
  plain-HTTP requests) need `Proxy-Authorization: Basic`. User name:
  `<component>[.<tag>]`, component `hub`, `addon-<key>` or `aitool-<tool>`,
  tag `[a-z0-9]{1,16}` (e.g. one run). Password:
  `hex(HMAC-SHA256(key, "palaia-route:" + username + ":" + binding))[:40]`,
  where `binding` is `hex(SHA-256(canonical JSON of {"kind": <the
  component's route in this configuration>, "upstream": <that route's
  section of this configuration, or null>}))` (keys sorted, no spaces). So
  a credential opens the gateway only while it runs exactly the route the
  owner wants for that component: one minted for a later route is refused
  by a gateway still running an earlier one, and one from an earlier route
  (a container that was not put on its new route) is refused once the
  gateway runs the new one. The component decides the route (`routes`,
  else `default`); a bad or stale credential gets 407, and a component
  whose route is `direct` gets 403: it must not use the gateway at all.
- Upstreams: HTTP proxy (CONNECT, `Proxy-Authorization` when a user name is
  set), SOCKS5 (user/password auth RFC 1929 when set; names resolved by the
  proxy), Tailscale: `tailscaled --tun=userspace-networking
  --socks5-server=127.0.0.1:1055` inside the container (its own device in
  the tailnet; the host's routing is never changed), signed in with the auth
  key from a private file, exit node chosen with `tailscale set
  --exit-node=<name> --exit-node-allow-lan-access=false`, as the browser
  add-on does. If the route is down, the request fails with 502 and a plain
  reason; nothing falls back to direct.
- `GET /status` and `POST /probe` (origin-form, `Authorization: Bearer
  hex(HMAC-SHA256(key, "palaia-route-status"))[:40]`): per route `state`
  (`starting`, `reachable`, `unreachable`), `target` (e.g. `proxy
  socks5://proxy.example.net:1080`, `exit node home-router`; never a
  credential), `detail` (plain words), `address` (the egress address seen by
  the address service through that route), `checked_at`, `last_ok_at`,
  `last_error_at`; per user name `connections`, `last_at`, `last_error`
  (bounded). Probes run at start, every 5 minutes and on `POST /probe`.
- Egress address: `https://www.cloudflare.com/cdn-cgi/trace` (`ip=` line),
  asked only by a probe or a check.

## Supervisor (ADR-008 amendment)
- `PUT /v1/route` `{"config": {…}|null}`: create or recreate (or remove)
  the gateway, its network and volume; join a bridge hub to `palaia-route`;
  join the gateway to every routed add-on network.
- `GET /v1/route`: `{"state": "running|stopped|missing", "address": "<IP on
  palaia-route>"|null, "port": 3128, "config": "<hash>"|null}`; `config` is
  the hash of the configuration the gateway was created with (its label).
  The hub counts a route change as applied only when it is the hash of what
  it asked for; until then it hands nobody the gateway's address (fail
  closed), no script step with internet access runs, the hub asks the
  supervisor to remove a gateway that runs anything else (`PUT /v1/route`
  with `null`), the dashboard shows the route unreachable, and the hub
  applies the change again every minute. An add-on that could not be put on
  its route yet is shown failing and not enforced, and is tried again as
  well; one that still has its direct way out while its route is not
  direct is stopped (`POST /v1/addons/<key>/stop`) and started on its
  route once that works.
- `POST /v1/addons/<key>/cut-off`: take the add-on's container off the
  egress network, whether it runs or not. While an add-on's route is not
  direct, the hub cuts off every container it does not put on the route
  now: a stopped one, one palaia did not approve, one with an unfinished
  change, one it has to stop. So a container started outside palaia
  (`docker start`) has no direct way out, also while the hub is down. Every
  minute the hub asks the supervisor for the real network state of every
  container add-on, confirmed or not, and puts those that are not on their
  route on it. One with an install, update or settings change under way is
  left to that.
- `GET /v1/addons/<key>/container`: `{"container": "<id>", "started_at":
  "<time>"}|null`, which container is the add-on's now and its last start.
- `POST /v1/addons/<key>/reconnect` `{"container": "<id>"}`: put exactly
  that container back on the egress network, without starting it; 400 when
  it is not the add-on's container any more or was created with a route.
  The hub notes in the install record which container it cut off
  (`cut_off_container`). Back on `direct`, that one gets its egress again,
  also when palaia cannot apply it again (a record from before rc16);
  another container, or one palaia never cut off, does not.
- The hub also notes which container it stopped itself because of the route,
  with its start time (`route_stopped`), so it starts it on its route after a
  restart of the hub too. The mark ends when the add-on is on its route
  again or is removed, and does not count once somebody else started the
  container: a stop after that is the owner's. An add-on palaia cannot
  rebuild runs again as it is once its route is `direct`.
- `AddonSpec.route: {"env": {…}} | null`. With a route the container gets
  that env on top of its own, is not joined to the egress network, and the
  gateway is joined to its network with the alias `palaia-route`. The route
  is **not** part of the spec's fingerprint (the hub's approval identity);
  it has its own label `ai.palaia.route`, and a different route recreates
  the container.
- `JobSpec.route: {"env": {…}} | null`: with network access and a route,
  the step runs on its own internal network with the gateway as its only way
  out; the network is removed afterwards. The hub hands out a step's route
  only while the gateway is confirmed to run the current configuration;
  otherwise the step does not run and says why.

## Consistency (issue #1269)
Three states are kept apart: what the owner wants (the `network:`
settings and the credentials stored for their addresses), what the gateway runs (the
configuration the supervisor confirms by its hash), and what each
component uses (the hub's and the helper's proxy URL, each add-on
container's route label, each script step's route). The invariant, in
every path (a save, a credential change through `/api/secrets`, a failed
or late answer of the supervisor, two saves at once, a process end at any
step, a restart):

1. **A component never uses a route the owner no longer wants.** Every
   component credential is bound to the component's wanted route
   (`binding` above), so a container or job that still holds credentials of
   an earlier route, or a gateway that still runs one, cannot carry its
   traffic. The hub and the AI tools get the gateway's address only while
   the gateway is confirmed; it is withdrawn before any change is applied.
   A gateway the supervisor does not confirm is removed. An add-on whose
   container still has its direct way out but cannot be put on its route
   loses it and is stopped until it can. One that does not run loses it
   too, so it has none when something other than palaia starts it. What
   keeps add-ons on their route needs only the install records and the
   supervisor's answers, never the add-on catalog, and a failure with one
   add-on or with the gateway never keeps the others from it.
2. **The status never claims more than is applied.** A supervisor answer
   that arrives after a change or apply started is about an earlier route
   and is dropped; so is a gateway status read across a change. An add-on
   counts as on its route (`enforced: true`) only once the supervisor
   confirmed its running container has exactly the route the owner wants
   now and the gateway runs it; a failure, a container left as it was
   (palaia could not rebuild how it was started) or one not checked yet is
   never shown as enforced.
3. **A credential always matches its address.** It is stored with its
   address and found only through it, so no interrupted write, damaged file
   or restored backup can pair it with another one; the worst outcome is an
   address without a credential, which the owner enters again. Every change
   runs under one lock, from the first write to the add-ons being put on
   their route, rollback included, and goes on when its caller goes away;
   a shutdown waits for one that is being stored and begins no other:
   0. nothing is written yet: the text `config.yaml` would get is read with
      the loader that reads it at a start, and has to give the new settings.
      A file whose `network:` section is named twice, or that would read
      otherwise, is refused with what to do about it;
   1. one transaction of the secret store: the new address's row is written
      next to the old one's, the copy under the public name goes, and the
      change is marked open;
   2. `config.yaml` gets the new settings (one atomic replace) and is read
      back with the same loader; only when it gives exactly these does the
      change go on, otherwise it is undone and says so. A credential saved
      alone writes the settings in use the same way, when the file says
      something else;
   3. one transaction: the rows of other addresses go, the copy is written,
      the mark is removed.

   A process end before step 2 leaves the old address with its credential,
   one after it the new address with the new one; the next start finishes
   either. When step 2 fails, `config.yaml` is read again: with the old
   settings, step 1 is undone; when it cannot be read, the copy stays away
   and palaia finishes the change itself once it can.

**Earlier versions.** The public copy becomes a credential of the address in
`config.yaml` exactly once: at the first start of a version with the table,
on a home that never had one (an update from rc23). The transaction that
creates the tables takes it. When one of the two values cannot be read or is
held just then, nothing is taken and no table is created; the next start
does it. From then on the table alone counts, whatever its marks say:

- the copy is the value of the address's own row: nothing to do;
- the copy is another value: an earlier version saved it, for an address
  nobody can tell afterwards. It is never taken. The address has no
  credential, and the page asks for it (`proxy_password_asked`,
  `tailscale_auth_key_asked`) until the owner enters one or chooses none. A
  change made with rc23 after going back has to be entered again;
- there is no copy although the last change was finished: an earlier version
  removed the credential, and there is none from now on;
- there is no copy and a change is still open, or its mark is lost: palaia
  took the copy away itself. The row of the address counts and the copy is
  written again.

A home a test build of rc24 has written (`network-credentials.json`, ids in
the `network:` section, or a secret `<name>.staged` next to them) is never
taken over: the page asks again. The ids and the file are removed; a secret
named `<name>.staged` is never read, changed or deleted, it may be a person's
own.

An earlier version starts on a home this version has written and finds the
right password: the copy and the address are the ones in use.

**Backups.** An archive holds the two credentials only in the table, with
their address, never the public copy: the secret store and `config.yaml` are
read at different moments, and an earlier version would read a copy with
whatever address the archive has. This version writes the copy again from the
row at its first start after a restore; an earlier one finds no password and
the owner enters it. A home this version never started on has its credentials
nowhere else, and its archive keeps them as they are.

## Host helper (SPEC-701 amendment, helper 1.1.0)
- `detect`, `run`, `install` and `login` take a required `route` key:
  for `detect` an object `{tool: route|null|false}`, for the others
  `route|null`. A route is `{"proxy": "http://<user>:<password>@<host>:<port>",
  "no_proxy": "<comma list>"}`; `false` in `detect` means the tool's route
  cannot be used right now, so the helper starts none of that tool's
  programs and reports only whether it is installed. A hub talking to a 1.0
  helper (which refuses the key) retries without it only when every route
  in the request is `null`; a routed request fails with `route_unsupported`
  ("update palaia") and starts nothing.
- The confinement: TCP connect only to the route's port, palaia's own MCP
  port and port 53 (Landlock ABI 4, Linux 6.7); on ABI 10 and later also UDP
  only to port 53. Below ABI 4 the tool gets the proxy variables only and
  the dashboard says the route is not enforced. If the confinement cannot be
  built or applied, the process is not started.
- New op `route_check` `{"op": "route_check", "tool": t, "route": route|null}`:
  a short Python child under exactly the tool's environment and confinement
  tries a direct connection to the address service (must fail when the
  route is enforced) and a request through the route; answers
  `{"type": "route_check", "enforced": bool, "via_route": {"ok", "address",
  "error"}, "direct_blocked": bool|null}` (a frame of its own type, not
  `result`). `direct_blocked` is `null` when the direct attempt failed for a
  reason other than the confinement.
- `detect`'s `helper` object reports `route_enforcement`: `landlock` or
  `null`, with `route_enforcement_reason`.

## Verification (dashboard and `GET /api/network/status`)
Per component: the route in effect, whether it works, the egress address,
and whether the component's own traffic went through it.
- hub: a request to the address service through the hub's own transport.
- AI tool: `route_check` (route works under the tool's confinement; direct
  connection blocked) plus the gateway's count for that tool: a run since
  the route was applied that left no connection at the gateway means the
  tool **ignores the route**.
- add-on: applied (the supervisor confirmed its running container has the
  wanted route, and the gateway runs it) plus the gateway's count for the
  add-on: "uses the route (last …)" or "no traffic through the route yet".
  A catalog entry with `"network_route": "ignored"` is shown as ignoring
  the route.
- A helper too old for routes, or a kernel without Landlock network rules,
  is shown, never hidden.
- Settings › AI tools shows the same per tool (`GET /api/ai-tools`:
  `route_error`, `route_enforced`, `route_enforcement_reason`): why its
  route cannot be used now (none of its programs start), or for a tool on a
  route whether the helper holds it there, with a link to Settings ›
  Network route.
- A palaia command outside the running server (`palaia curator`, `palaia
  doctor`) has no route gateway: a component on `proxy` or `tailscale` is
  refused there with a plain reason, never started or sent directly; the
  doctor reports such a tool as on its route instead of checking it.

## Add-on catalog
- `network_route`: `"env"` (default: the proxy variables), `"settings"`
  (the add-on reads `ROUTE`, `PROXY_URL`, `PROXY_USERNAME`,
  `PROXY_PASSWORD`, the contract of palaia-browser 0.2: palaia sets
  `ROUTE=proxy` with the gateway as the proxy), `"ignored"` (known not to
  honour the variables). An update records the new version's value in its
  unfinished change, so a start that completes a cut-off update uses it.
  A record without the value (installed before this change) gets it from the
  listing at the start. While the catalog cannot be read nothing is written
  down: the browser entry takes the route as `settings`, any other add-on as
  `env`, and the next start asks again.
- The browser entry drops its six route fields from its settings form and
  declares `"network_route": "settings"`.
- Migration (once, at start): an installed browser add-on with `ROUTE`
  `proxy` or `tailscale` becomes the override `addon:<key>` with that
  route; its proxy URL, user name and exit node fill the server's (empty)
  proxy and exit-node fields; its proxy password and auth key move to
  `network-proxy-password` and `network-tailscale-auth-key`, stored for the
  add-on's own address. The six fields
  leave the add-on's own settings. The add-on's former Tailscale device can
  be removed in the Tailscale admin console. Route settings the network
  settings refuse stay with the add-on, which keeps using its own route
  (never direct); the next start tries again. An add-on that does not run
  is not started to move them: nothing of it changes until a start of
  palaia finds it running. A browser on its own `direct`
  route that still has a proxy password or auth key stored gets no
  override; its fields fill the server's empty ones and its credentials
  move as above.
- The add-on's own password and auth key are deleted only after their copy
  reads back unchanged from the route's secret (the secret store syncs every
  commit); a differing route secret keeps them, and so does a server route
  with another proxy address, user name or exit node than the add-on's, or an
  add-on credential without an address (they are not copied). The settings change that
  drops the fields records which secret names it keeps, so a start that
  completes a cut-off change deletes nothing else: at every step either the
  old or the new secrets are in the store.

## MCP (SPEC-703)
`palaia_settings_*` keys: `network_route`, `network_proxy_url`,
`network_proxy_username`, `network_tailscale_exit_node`,
`network_route_hub`, `network_route_claude`, `network_route_codex`,
`network_route_agy`, `network_route_grok`, `network_route_addon_<key>`
(override keys take `default`, `direct`, `proxy`, `tailscale`). Secrets with
`palaia_secret_set` under the two names above, for the address set now.
`palaia_settings_get` and `palaia_settings_set` answer the address keys with
the `revision` of the network settings; `palaia_secret_set` and
`palaia_secret_delete` need it for the two names, and the preview of a delete
names the address and its revision. An address key is refused while a
credential is stored for the present one; the answer says how:
`palaia_secret_delete`, then the new address, then `palaia_secret_set`.

## REST
- `GET /api/network` → the settings (secrets only as `*_set: bool` and
  `*_asked: bool`, see "Earlier versions") and the component list with each
  override and effective route, and their `revision`.
- `PUT /api/network` → replaces the settings and, when given, stores a new
  `proxy_password` / `tailscale_auth_key` in the same change (only once the
  settings are valid; see "Consistency"), applies. `no_proxy_password` /
  `no_tailscale_auth_key`: none from now on. `revision` is a required
  field: 422 without it, 409 when it is not the current one. Writing a
  credential needs what `PUT /api/secrets/<name>` needs for that name.
- `PUT /api/secrets/<name>` (`revision` in the body) and
  `DELETE /api/secrets/<name>?revision=` for the two names: 409 without the
  current revision.
- `GET /api/network/status`, `POST /api/network/check` → verification.

## Tests
Route applied per component kind (hub transport, add-on spec and network
topology, script step, helper env and confinement), `NO_PROXY` for local
and tailnet, secrets never in responses, logs or the gateway's status,
migration of the browser's old setting, "ignores the route" detection,
gateway credential and destination rules, dashboard. The consistency
invariant: a failed switch, a late supervisor answer, concurrent saves, a
save cut off or failing at every single write (and the start after it, also
on homes of rc23 and of the rc24 test builds, and of rc23 used in between), a
credential written or removed for an address that is no longer set, a
`config.yaml` that names the section twice or reads otherwise than written, an
archive taken across a change and read by rc23's rule, an add-on that cannot be
rebuilt, a
stopped add-on during the migration, and the owner check on both ways a
credential is written.
