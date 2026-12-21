---
id: SPEC-703
title: palaia administered over MCP — every setting and action, for a connection the user allows
phase: 7
depends_on: [SPEC-203, SPEC-301, SPEC-501, SPEC-604]
model: opus-5
effort: high
status: ready
---

# SPEC-703: palaia administered over MCP

## Goal
Owner, 2026-12-09: "Es wäre lächerlich, wenn palaia als MCP-Hub alle
möglichen Tools steuern lässt, außer sich selbst. Ich will auch meinem
lokalen Claude sagen können, dass er ein Update installieren können soll,
oder eine andere Einstellung oder Aktion in palaia auslösen."

An AI client connected to palaia can do everything the dashboard can do:
read and change every setting, and start every action (update, backup,
restart, consolidation, imports, add-ons, connections, …) — when the user
has allowed that connection to manage palaia.

## Principles (binding)
1. **Parity.** Every setting the dashboard can change and every action it
   can start has an MCP tool that does the same through the same service
   code (no second implementation). A test enumerates the hub's mutating
   HTTP routes and fails when one has no tool and is not on a short,
   justified exception list (e.g. the browser-only sign-in callbacks).
   A tool keeps apart what its route keeps apart: the item a route changes
   (its path) and what that item becomes (its body) are separate
   arguments, so a tool can change an item's identity wherever the
   dashboard can (a Telegram rule's bot and chat).
2. **A separate permission.** Managing palaia needs the new scope
   `hub:admin`. It is never granted implicitly: not with vault `write`, not
   by default on a new connection. The user grants it per connection — on
   the OAuth consent page (a separate, unticked "Let this app manage palaia:
   updates, settings, backups, connections" box), when creating a token in
   the dashboard, or later in Clients. The dashboard lists which connections
   hold it and can take it back.
3. **On the connection the client already has.** The admin tools appear in
   the tool list of the profile the client is connected to (`/mcp/<profile>`)
   only when its token holds `hub:admin`; without it they are not listed and
   calls are refused. Nothing new to configure in the client.
4. **Say what happens before it happens.** A tool whose action is hard to
   undo or interrupts service (install an update, restart, change the
   operating mode or exposure, restore a backup, delete a memory, revoke a
   connection, remove an add-on, create an access key that holds
   `hub:admin`, whether asked for with `manage_palaia` or by naming the
   scope) does nothing when called without
   `confirm: true`; it returns what it would do, in plain words, so the
   agent can ask the user. With `confirm: true` it runs.
5. **No lock-out by accident.** A change that would cut the calling
   connection's own access (revoke its token or its admin scope, switch to a
   mode it cannot reach) says so in the preview; it still runs after
   `confirm: true`, and the dashboard can always undo it.
6. **Journal.** Every admin tool call (who, which connection, which tool,
   arguments without secrets, outcome) goes to an admin journal shown in
   the dashboard (Settings › Activity) and to the event bus
   (`admin.action`). Secrets (API keys, passwords) can be set through a tool
   but are never returned by one. Values meant to be non-secret that a
   caller can still fill with a credential (an outside server's plain
   headers and environment) are hidden in the journal and the event as
   well; the tool tells the agent that credentials go into the secret
   store, named by `auth` or `env_secrets`.

## Tool families (first set)
Names follow the gateway's naming rules (`palaia_` prefix, SPEC-301).

| Family | Tools |
|---|---|
| Status | `palaia_status` (version, update channel, update state, mode, memories, connections, add-ons, last backup, doctor findings) |
| Updates | `palaia_update_check`, `palaia_update_install` (confirm), `palaia_update_status`, setting `update_channel` via settings |
| Settings | `palaia_settings_list` (every setting with its type, allowed values, current value and where the dashboard shows it), `palaia_settings_get`, `palaia_settings_set` (confirm for the risky ones) |
| Lifecycle | `palaia_restart` (confirm), `palaia_doctor_run` |
| Backups | `palaia_backup_run`, `palaia_backup_list`, `palaia_backup_restore` (confirm) |
| Memories | create, close, promote, delete (confirm); consolidation run/undo (SPEC-702); import jobs (#782) |
| Connections | list clients and tokens, create a token (returned once; confirm when it holds `hub:admin`), revoke (confirm), grant/revoke `hub:admin` (confirm) |
| Add-ons and gateway | install/update/start/stop/remove add-ons (remove: confirm), profiles and upstreams CRUD, secrets set/delete |
| Exposure | mode, tunnel, self-test (mode/tunnel changes: confirm) |
| AI tools | SPEC-701's detect, install, sign-in (the sign-in tool returns the link and device code for the agent to hand to the user) |
| Messaging, automations, hooks | the same CRUD the dashboard offers |
| Network route | settings `network_route`, `network_proxy_url`, `network_proxy_username`, `network_tailscale_exit_node` and one `network_route_<component>` per component via settings; the proxy password and the Tailscale auth key via secrets set; `palaia_network_status`, `palaia_network_check` (SPEC-709, issue #1242) |

The parity test (principle 1) keeps this table complete as the dashboard
grows.

## Deliverables
1. Scope `hub:admin`: token model, OAuth consent box, dashboard token
   creation and Clients view (grant, show, revoke).
2. Admin tool families above, built on the existing service layer, listed
   only for tokens with the scope.
3. Confirm/preview mechanics, lock-out warnings, admin journal + events.
4. Parity test over the hub's mutating routes.
5. Docs page "Let your AI manage palaia" (what it can do, how to allow and
   revoke it); the install skill and the migration guide mention it.

## Acceptance criteria
- [ ] a token without `hub:admin` sees none of the admin tools and every
      call is refused (test over all admin tools)
- [ ] `hub:admin` is granted only by an explicit user choice (consent page,
      token creation, Clients); no default, no implicit grant (test)
- [ ] parity test: every mutating route has a tool or a listed exception;
      adding a route without one turns the test red
- [ ] every confirm-tool returns a preview and changes nothing without
      `confirm: true` (table-driven test)
- [ ] e2e: a client with `hub:admin` switches `update_channel` to `beta`,
      runs `palaia_update_check`, and `palaia_update_install` with confirm
      writes the updater request (SPEC-501 amendment); journal shows all
      three calls
- [ ] no admin tool returns a stored secret (test)
- [ ] cross-provider security review before the first test build that
      contains it

## Non-goals
Shell access to the host through palaia; anything the dashboard cannot do.
