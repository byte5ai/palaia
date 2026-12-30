# palaia Event Schema — v1

> **Normative.** This document defines the public event envelope every
> palaia hub subsystem emits, and the v1 event vocabulary. Implemented by
> [SPEC-201](../specs/SPEC-201-events-hooks.md) as
> `palaia_hub.events` (schema, bus, SSE, the vault bridge) and
> `palaia_hub.hooks` (outbound webhooks). MASTERPLAN §5.6 — "every palaia
> subsystem emits events; hooks are a platform property, not a memory
> feature."

## 1. One bus, three consumers

Before this SPEC, palaia had two parallel event mechanisms: the vault
engine's internal `ChangeEvent` vocabulary
(`palaia_hub.vault.events` — `NoteCreated`/`NoteModified`/`NoteMoved`/
`NoteDeleted`/`EntityRenamed`, vault-scoped, consumed by the index) and the
dashboard's own ad hoc `{"type", "data", "ts"}` SSE frames backed by a
raw filesystem watcher. Those are unified here onto **one public schema**,
carried by **one bus** (`palaia_hub.events.bus.EventBus`), reaching exactly
three kinds of consumer:

1. **In-process subscription** — `EventBus.on(callback)`, a plain
   synchronous callback. The webhook dispatcher
   (`palaia_hub.hooks.delivery.HookDispatcher`) is one such consumer; the
   curator (SPEC-206) is designed to be another.
2. **Server-Sent Events** — `GET /api/events`, one frame per envelope.
3. **Outbound webhooks** — a signed HTTP POST per configured hook per
   matching event (§4 below).

The vault engine's own `ChangeEvent` vocabulary is **not retired**: it stays
the index's incremental-update contract (richer, per-note, typed). What
changed is that the vault registry's `ChangeEvent` bus is now *also*
bridged, once, onto the public bus (`palaia_hub.events.bridge`) — so a
note write anywhere produces exactly one public `memory.entry.*` event, and
the SSE stream and every webhook observe the *same* event for the *same*
write.

## 2. Envelope shape

```json
{
  "event": "memory.entry.created",
  "ts": 1755999999.123,
  "vault": "work",
  "permalink": "projects/palaia-v3",
  "origin": "vault",
  "data": { "path": "projects/palaia-v3.md", "checksum": "…", "external": false },
  "id": "3f9c2e1a4b5d4f6a8b9c0d1e2f3a4b5c",
  "schema_version": 1
}
```

| Field | Type | Meaning |
|---|---|---|
| `event` | string | One of the v1 names (§3), or a future additive name. |
| `ts` | number | Unix timestamp (seconds, float) when the envelope was built. |
| `vault` | string \| null | The vault this event concerns, when there is one. |
| `permalink` | string \| null | The entry this event concerns, when there is one. |
| `origin` | string | Which subsystem published it: `vault`, `hub`, `auth`, `inbox`, `index`, `gateway`, `curator`, `stash`, `market`, `directory`, `messenger`, `telegram`, `admin`, `credentials`, `backup`, `devices`, `agents`, `consolidation`, `targets`, `agent_rules`, `dashboard`, `automations`, `automations_test`. New subsystems add new values here — a consumer must not treat this as a closed set. |
| `data` | object | Event-specific payload (§3). May also repeat `vault`/`permalink` for a consumer reading only `data`. |
| `id` | string | Stable idempotency key for this occurrence — unchanged across webhook retries of the same delivery. |
| `schema_version` | integer | Currently `1`. See §5. |

On the wire, SSE frames carry this exact JSON as the `data:` line, with the
SSE `event:` field set to the same string as the envelope's own `event`
field — a browser `EventSource.addEventListener(envelope.event, ...)` and an
in-process/webhook subscriber are looking at the same name. Webhook
deliveries carry the same JSON as the POST body (§4).

## 3. v1 event vocabulary

| Event | Origin | `data` fields | Fired when |
|---|---|---|---|
| `hub.started` | `hub` | `version`, `mode` | The hub's ASGI app finishes starting up. |
| `hub.mode_changed` | `hub` | `from_mode`, `to_mode`, `restart_required`, `changed_keys` | The `POST /api/mode` exposure wizard endpoint (SPEC-205) accepts and persists an operating-mode/exposure change. `restart_required` is `true` whenever the change needs a hub restart to actually take effect (a mode/host/auth change) — a pure `exposure.public_url`/`exposure.tunnel` update needs none. |
| `hub.restarting` | `hub` | (empty) | The owner asks the dashboard to restart the hub, just before it shuts down. |
| `client.connected` | `auth` | Access key: `token_id`, `client_name`, `profile`. Owner-account (OAuth) sign-in: `client_id`, `client_name`, `profile`, `auth_method` (`oauth`) | The *first* successful verification of an access key, or of a signed-in client, since the hub started. It fires again after every restart. |
| `memory.entry.created` | `vault` | `path`, `checksum`, `external`, `kind`, `actor` | A new note lands in a vault (including a rename target, and a `capture` call's underlying write — see also `inbox.captured` below). |
| `memory.entry.updated` | `vault` | `path`, `checksum`, `previous_checksum`, `external`, `kind`, `actor` (also carries an `EntityRenamed`'s `previous_permalink`/`title`/`previous_title`/`rewritten_links` when the update was a rename) | A note's content or identity changes in place. |
| `memory.entry.deleted` | `vault` | `path`, `external`, `kind`, `actor` | A note is removed from a vault. |
| `memory.entry.moved` | `vault` | `path`, `previous_path`, `checksum`, `external`, `kind`, `actor` | A note changes path while keeping its identity — including watcher-observed external renames. |
| `memory.vault.created` | `dashboard` | `key`, `purpose` | A new memory is created (dashboard or `POST /api/vaults`). |
| `inbox.captured` | `inbox` | `permalink`, `capture_id`, `title`, `source`, `duplicate`, plus `actor` (the app or agent that saved it, where known) and `automation` (the id of the automation that saved it) | A `capture` tool call or an automation's "save a note" lands (or acknowledges a duplicate of) an `inbox/` note. Fires *in addition to* the `memory.entry.created` the underlying write itself produces — this event is the semantic "something was captured" signal; the other is the general "a file changed" signal. |
| `index.reindexed` | `index` | `count` | A vault's index finishes a full rebuild from files. |
| `index.embed_backlog_drained` | `index` | `embedded`, `actors` | The embed backlog reaches zero after a batch of work (not fired on every batch — only once the backlog is actually caught up). `actors` names who made the changes it embedded (a palaia agent is never started by the indexing of its own notes). |
| `doctor.finding` | `index`, `curator`, `consolidation`, `agents` | `code`, `severity` and `detail` (what is wrong, in one or two sentences; `consolidation` and `agents` repeat it as `message`, the name the 3.0 release candidates used), plus: from `index` and `consolidation` `vault`; from `curator` `vault`, `fix` and, for one note, `permalink`; from `agents` (`agent.failing`) `agent` | One problem found: one `verify()` finding (once per finding, not once per `verify()` call), or one of the failures named in §3.1, §3.14 and §3.15. |

`actor` on a `memory.entry.*` event is the AI app whose call made the change, as its access key names it ("Claude Code CLI"). It is absent for palaia's own writes, for an external edit, and for a connection that signed in with the owner's account instead of an access key.

### 3.1 Curator events (SPEC-206, additive)

`origin` is `curator` for all of them. Added after v1 shipped, which is
exactly what the evolution rule in §5 is for: a consumer that has never heard
of them ignores them.

| Event | `data` | Fires when |
|---|---|---|
| `curator.capture.ingested` | the capture record: `capture_id`, `permalink`, `outcome`, `targets`, `attempts`, `reason`, `self_reported`, `duration_seconds`, `vault`, `retired` | A real vault note is verified to carry a capture's provenance line — the capture is filed and its `inbox/` entry removed. |
| `curator.capture.needs_review` | same shape | Only a `review/` proposal carries it: a human decision is pending, and the capture is done. |
| `curator.capture.unverified` | same shape | Nothing in the vault carries it. The capture stays, with a `- [curation-failed]` line appended. Also raises a `doctor.finding`. |
| `curator.capture.retired` | same shape (`retired: true`) | The retry cap is reached; the capture is stamped `status: curation-failed` and will not be retried. |
| `curator.run.finished` | `vault`, `pending`, `sessions`, `records`, `limit_hit`, `not_started`, `summary` | One curation pass over one vault ends (including a pass that found an empty inbox). |
| `curator.run.limit_reached` | `vault`, `reason` | The model's usage or spending limit stops a pass. Also raises a `doctor.finding` (`model-limit-reached`). |
| `curator.run.not_started` | `vault`, `reason` | No session with the chosen model could be started. Also raises a `doctor.finding` (`model-session-not-started`). |
| `curator.proposal.applied` | `vault`, `permalink`, `status`, `operations`, `applied`, `reason` | An approved proposal's plan ran to completion. |
| `curator.proposal.apply_failed` | same shape | An operation failed mid-plan; the proposal is stamped `apply-failed` and a `doctor.finding` is raised. |
| `curator.proposal.manual` | same shape | The proposal carries no executable plan (or an unparseable one) — a human has to apply it. |

### 3.2 Marketplace event (SPEC-303, additive)

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `market.index.updated` | `market` | `generated_at`, `entry_count`, `stale`, `warning`, `catalog_source` | The catalog of palaia's official add-ons and the curated add-on index (`palaia_hub.market.curated.CuratedIndexClient`) are (re)fetched; `catalog_source` says where the official add-ons come from now (`online`, `saved` or `bundled`, issue #409) — on a fresh, verified document `stale` is `false` and `warning` empty; on a refused/tampered document or an offline network, `stale` is `true` and `warning` names the exact reason (the same reason logged as a WARNING), and `generated_at`/`entry_count` describe whichever copy (last-verified, or none) was served instead. |

### 3.3 Gateway profile events (SPEC-301, additive)

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `gateway.profile.created` | `gateway` | `path`, `vaults`, `stash` | `POST /api/gateway/profiles` creates a new MCP profile. |
| `gateway.profile.updated` | `gateway` | `path`, `vaults`, `stash` | `PATCH /api/gateway/profiles/{path}` changes an existing profile's label, mounted vaults, or stash flag. |
| `gateway.profile.deleted` | `gateway` | `path` | `DELETE /api/gateway/profiles/{path}` removes a profile. |
| `gateway.vault.updated` | `gateway` | `key`, `name`, `tool_renames` | A memory's gateway name or tool names are changed. |

### 3.4 External MCP server events (SPEC-302, additive)

Reachability is reported only when it **changes** — a healthy external server
is silent, so these are safe to route to a phone. No event here ever carries a
credential: an upstream's stored secrets are referenced by name and never
included in `data` at all.

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `gateway.upstream.up` | `gateway` | `upstream`, `display_name`, `namespace`, `kind`, `detail`, `tool_count` | A probe (periodic or `POST /api/gateway/upstreams/{key}/probe`) reaches an external server that was previously unreachable or never checked. `detail` is the same one-line status the REST surface shows. |
| `gateway.upstream.down` | `gateway` | same shape (`tool_count` is `0`) | A probe cannot reach a server that was up, or the first check of a server fails. `detail` says why, in plain language. |
| `gateway.upstream.connected` | `gateway` | `upstream`, `display_name`, `kind`, `namespace`, `profiles` | `POST /api/gateway/upstreams` connects a new external server. |
| `gateway.upstream.updated` | `gateway` | `upstream`, `display_name`, `enabled`, `profiles` (and `sign_in_removed: true` when a new address dropped the stored sign-in) | `PATCH /api/gateway/upstreams/{key}` changes one (including switching it off). |
| `gateway.upstream.disconnected` | `gateway` | `upstream` | `DELETE /api/gateway/upstreams/{key}` removes one; every profile that mounted it is rebuilt without it. |

### 3.5 Marketplace install/lifecycle events (SPEC-304, additive)

Emitted by `palaia_hub.market.install.InstallService` — every one of these
is on top of an ordinary `gateway.upstream.*` event above (an install
connects an upstream the same way `POST /api/gateway/upstreams` does), so a
webhook filtering on the marketplace names below sees the add-on's own
lifecycle without also having to parse the generic upstream events.

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `addon.installed` | `market` | `entry_id`, `upstream_key`, `kind`, `name` | `POST /api/market/entry/{id}/install` succeeds. |
| `addon.updated` | `market` | `entry_id`, `upstream_key`, `installed_ref` | `POST /api/market/installed/{key}/update` succeeds (containers only — see the SPEC's non-goals: no auto-update). |
| `addon.settings_changed` | `market` | `entry_id`, `upstream_key`, `settings` (the changed field names, never a value) | `POST /api/market/installed/{key}/settings` changes an installed add-on's settings (#844). |
| `addon.uninstalled` | `market` | `entry_id`, `upstream_key` | `DELETE /api/market/installed/{key}` removes an installed add-on. |
| `addon.update_available` | `market` | `entry_id`, `upstream_key`, `installed_ref`, `available_ref` | The curated index refreshes (`market.index.updated`) and an installed container's recorded image no longer matches the entry's current one — the dashboard badge this SPEC's deliverable #4 asks for. |

### 3.6 Session directory events (SPEC-402, additive)

Emitted by `palaia_hub.directory.DirectoryService`. `data` never carries a
session secret — only the public fields also returned by
`directory_list`/`directory_query`.

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `session.registered` | `directory` | `handle`, `scope`, `host`, `platform`, `agent_kind`, `model`, `status`, `capabilities` | `directory_register` mints a new session. |
| `session.updated` | `directory` | same shape | `directory_update` changes `scope`/`capabilities` (or sets `status` to `active`). |
| `session.idle` | `directory` | same shape | `directory_update` sets `status` to `idle` — fired instead of `session.updated` for that call. |
| `session.stale` | `directory` | `handle` | A session's *computed* status (never self-reported) first crosses into `stale` — checked lazily on the next directory call after its TTL elapses, and fired exactly once per staleness spell (a heartbeat resets the mark, so going stale twice fires this twice). |
| `session.deregistered` | `directory` | `handle` | `directory_deregister` removes a session, or (SPEC-405) the owner does the same with no secret via `POST /api/directory/{handle}/deregister` — the same event either way; a repeat call on an already-gone handle does not re-fire this. |

### 3.7 Messenger events (SPEC-403, additive)

Emitted by `palaia_hub.messenger.MessengerService`. **`data` never carries a
message body** — not on any of the three. It is always a dump of
`palaia_hub.messenger.models.EnvelopeMetadata`, a class that has no `body`
field at all, so this is a property of the code rather than a rule each
call site remembers: `id`, `type`, `from`, `to`, `recipient`, `subject`,
`urgency`, `expects_reply`, `refs`, `reply_to`, `created_at`, `expires_at`,
`state`, `body_bytes`.

`to` is the address as *written* (a handle, or the directory query for a
broadcast); `recipient` is whose inbox this copy is in. `body_bytes` is the
honest substitute for the body: how much there is to read, without reading
it.

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `message.sent` | `messenger` | the envelope metadata above | `messenger_send` mints an envelope — once per envelope, so a broadcast fires this once per resolved recipient. (SPEC-405) The owner's `POST /api/messenger/send` mints one the same way, with `from: "owner"`. |
| `message.received` | `messenger` | same shape (`state: delivered`) | `messenger_check` — or a Claude Code channel's wait call (`docs/messenger.md` §8) — hands an envelope to its recipient. Fires exactly once per envelope, when it is first handed over (or acknowledged without a check first). An envelope that was never acknowledged is handed over again by a later check, without a second event. |
| `message.expired` | `messenger` | same shape | The TTL sweep deletes an envelope past its `expires_at` (default 24h, per-message override up to 7 days), or (SPEC-405) the owner ends a conversation via `POST /api/messenger/threads/{id}/end`, which expires only that thread's still-`pending` copies. Either way: the row and its body are gone; this event is all that is left of it. |

Bodies reach exactly two places: the recipient, through `messenger_check`'s
own result, and the operator, through `GET /api/messenger/envelopes/{id}`
behind the admin-session gate (`palaia_hub.admin_session`). The other
`/api/messenger` routes — the flows feed, `outbox/{handle}` and
`threads/{id}` — are metadata-only, like these events.

`health` also travels the same bus and wire format (SSE only; it is not a
webhook-filterable v1 name — see §6) — it is the dashboard's periodic
liveness snapshot, carried over unchanged from before this SPEC.

### 3.8 Team observability: owner controls and the two MCP Apps (SPEC-405)

No new event names — §3.6/§3.7's tables above already say where the two
owner-only writes land. What SPEC-405 actually adds:

* **Three owner REST writes**, all behind
  `palaia_hub.admin_session`'s sign-in-and-CSRF gate: `POST
  /api/directory/{handle}/deregister` (no session secret — the owner's
  signed-in session is the stronger proof) and `POST /api/messenger/send`
  (compose and send as the owner; `POST /api/messenger/threads/{id}/end`
  ends a conversation). An AI app allowed to manage palaia (`hub:admin`) can
  do the same three through the admin tools `palaia_session_remove`,
  `palaia_message_send` and `palaia_conversation_end`.
* **The dashboard's Live sessions tab** (AI apps), reading the directory and message
  flows live off this same SSE bus (`session.*`/`message.*` — no polling
  loop) and driving the three writes above.
* **Two MCP Apps** on the SPEC-208 shell: the session-monitor app
  (`/mcp/team`, mounted when both `directory_service` and
  `messenger_service` are wired) — read-only directory + flows, plus a
  compose form that calls the *same* `messenger_send` tool a session would
  call directly (never the owner routes above); and the stash browser app
  (a `stash_browse` tool added to the existing `/mcp/stash` mount) —
  namespace/key/size/expiry, never a stored value. Both deep-link to this
  dashboard for anything destructive, same pattern as the marketplace
  app's "Install" link (SPEC-304).

### 3.9 Backup target events (issue #297, additive)

`origin` is `backup`. Both names fire once per run of one configured
destination through the running hub — `POST /api/backup/targets/{name}/run`
or the backup schedule (issue #438, `backup.interval_hours`), both through
`palaia_hub.backup_targets.run_target`. The owner decision behind them:
*backup failures surface as events/notifications, never silently* — and the
success event is what makes "my backups quietly stopped" visible at all.
Neither carries a path from inside the archive or anything about its
contents. Both carry `trigger` — `manual` for the dashboard's run action,
`schedule` for the timer — so an automation can route "the nightly backup
failed" differently from "the one I just clicked failed".

`palaia backup --target` runs the same code in a one-shot process with
no bus attached, so it publishes nothing; it reports the same outcome on
stdout/stderr and exits non-zero on a failure, which is what a `cron` entry
or a `systemd` timer around it reads.

| Event | `data` fields | Fires when |
|---|---|---|
| `backup.target.succeeded` | `target`, `kind`, `destination`, `artifact`, `bytes_written`, `pruned`, `duration_seconds`, `trigger` | A destination received a complete archive. `pruned` names the older archives that destination's retention deleted. |
| `backup.target.failed` | `target`, `kind`, `destination`, `reason`, `trigger` | The run did not complete — an unmounted share, a full disk, a destination refused by the secret-safety rule. `reason` is the same plain-language message the CLI prints and the REST route returns. |
| `backup.vault_remote.pushed` | `vault`, `url`, `branch`, `commit`, `trigger` | A vault was pushed to the git repository the owner configured (issue #438). `commit` is the vault's HEAD that is now on that branch. The envelope names the vault too. |
| `backup.vault_remote.failed` | `vault`, `url`, `branch`, `reason`, `trigger` | The push did not happen: the repository refused the token, has commits the vault does not have, or could not be reached. `reason` is scrubbed of the token; the token is never on the bus. |
| `backup.password_set` | `change` (`set`, `changed` or `replaced`) | The backup password was set, changed with the current one, or replaced by a new key pair after it was lost (SPEC-705). Never the password, never a key. |

### 3.10 Telegram connector events (issue #411, additive)

Emitted by `palaia_hub.telegram.TelegramService` (and, for
`telegram.bot.state`, by each bot's long poller through it). Every message
event but `telegram.routed` carries **metadata only, never the message text** — a dump of
`palaia_hub.telegram.models.InboundMessage.metadata()`, a method that has no
`text` key at all, for the same reason §3.7's envelopes have no `body`: this
bus feeds every SSE listener and every outbound webhook the hub is configured
with, and a human's words are more sensitive there than an agent's, not less.
`text_chars` is the honest substitute.

| Event | Origin | `data` fields | Fires when |
|---|---|---|---|
| `telegram.message.received` | `telegram` | `bot`, `chat_id`, `chat_type`, `chat_username`, `message_id`, `sender_id`, `sender_username`, `text_chars`, `attachments` (kinds only), `reply_to_message_id`, `edited`, `date` | Any inbound message is normalised — **before** routing, so it fires whether or not a rule claims it |
| `telegram.message.dropped` | `telegram` | the same, plus `candidates`: the three chat keys a rule could have used | No route claimed the message. A normal outcome; the `candidates` list is what an operator copies into `config.yaml` to fix it |
| `telegram.message.sent` | `telegram` | `bot`, `chat_id`, `message_id`, `reply_to_message_id`, `text_chars`, `profile` | An agent sends through `telegram_send`/`telegram_reply`. `profile` is the MCP profile that sent it |
| `telegram.routed` | `telegram` | the received shape, plus `label` **and `text`** | A route configured with `kind: event` delivered a message |
| `telegram.message.handled` | `telegram` | the received shape, plus `routed`, `destination` and `delivered` — never the text, never an exception's words | A message's outcome was recorded for the dashboard's recent list (issue #439) — **after** delivery, however slow, so the Telegram panel refetching on it sees the new entry. It fires a second time with `delivered: false` when the external agent or the palaia agent turns the message down later |
| `telegram.bot.state` | `telegram` | `bot`, `state` (`ok` or `failing`), `detail` (the error line, token scrubbed; empty when `ok`) | A polling bot's state becomes known — its first answered poll, or its first failure — and each time it later starts failing or recovers: once per transition, never once per poll (issue #439). It is what lets the dashboard's Telegram panel show a bot as connected or failing without polling the hub |
| `telegram.config.updated` | `telegram` | `subject` (`bot`, `route` or `grant`), `action` (`created`, `updated` or `deleted`), `key` (the bot key, the `bot/chat` pair, or the profile path) | The dashboard's Telegram editor saved a change and the running connector now follows it (issue #463). Never a token, never a secret's name |

`telegram.routed` is the one event in this vocabulary that carries the
message text, and it is not an oversight: it exists because an operator wrote
`kind: event` in the routing table, which is precisely a request to put the
message on this bus. It is also how a Telegram message triggers an automation
(§7 — automations match on event names, so there is no `kind: automation`
destination). To trigger an automation *without* the text leaving for every
webhook receiver, route the message to `inbox` or `messenger` and match the
automation on `telegram.message.received` instead.

Full setup, routing and permissions: [`docs/telegram.md`](telegram.md).

### 3.11 Admin tool events (SPEC-703, additive)

An AI app allowed to manage palaia (scope `hub:admin`) calls an admin tool.
One event per call, written to the admin journal first (the dashboard's
Settings › Activity), so the event and the journal always agree.

| Event | `origin` | `data` keys | Fires when |
|---|---|---|---|
| `admin.action` | `admin` | `id`, `at`, `tool`, `connection` (`kind`, `id`, `name`, `profile`, `via_cloud_entry`), `arguments` (secrets, and an outside server's plain headers and environment values, replaced by `[hidden]`), `outcome` (`done`, `preview` or `failed`), `message` | An admin tool call finished: it changed something (`done`), only described what it would do because `confirm: true` was missing (`preview`), or was refused or failed (`failed`). A call from a connection without `hub:admin` never reaches a tool, so it fires nothing |

### 3.12 Device events (SPEC-705, additive)

A device (a computer that runs `palaia run`) signs in to the credential
gateway once, after the owner confirms it in the dashboard, and can be
signed out again at any time.

| Event | `origin` | `data` keys | Fires when |
|---|---|---|---|
| `device.signed_in` | `devices` | `device` (its id, `dev_…`), `name`, `platform` | The device picked up its key after the owner approved its sign-in. A denied or expired sign-in fires nothing |
| `device.revoked` | `devices` | `device`, `name`, `platform`, `by` (`owner` or `device`) | The owner signed the device out on the dashboard's Devices screen, or the device ran `palaia signout`. Its key is refused from the next request on |

Neither event ever carries a device key or a sign-in code.

### 3.13 Credential gateway events (SPEC-705, additive)

Emitted by `palaia_hub.credentials.engine.GatewayEngine`, one per request
the gateway handled. **Metadata only, never a value**: no credential value,
no header, no body and no query string — the same fields as the journal
entry on the dashboard's Credentials screen. Automations can notify on
refusals or unusual volume.

| Event | Origin | Data | Fired when |
|---|---|---|---|
| `credential.used` | `credentials` | `credential`, `caller_kind` (`device` or `profile`), `caller_id`, `caller_name`, `method`, `host`, `path`, `status`, `outcome` (`used`, or `failed` when the response broke off), `reason`, `bytes_sent`, `bytes_received`, `via` (`device` or `mcp`) | A request went out with the credential and its response ended (written when the response body is done, so the sizes are final) |
| `credential.refused` | `credentials` | the same, with `status: null`, `outcome` `refused` (or `failed` for `upstream_unreachable`/`upstream_tls`) and the refusal code in `reason`; for a request without a valid device key only `credential` (empty), `reason: unauthenticated`, `method`, `host` | The gateway refused or could not complete a request — see the codes in [credential-gateway.md](credential-gateway.md) |

### 3.14 Agent events (SPEC-704, additive)

Emitted by `palaia_hub.agents.service.AgentService`. No event carries a
message's text, a prompt or what the agent wrote: only names, counts and
outcomes. **Agents never run on these events** (an agent cannot even be
given an `agent.*` trigger), so one agent's run cannot start another's in a
loop.

| Event | Origin | Data | Fired when |
|---|---|---|---|
| `agent.saved` | `agents` | `agent` | An agent was created or changed (dashboard, `/api/agents` or `palaia_agent_create`/`palaia_agent_update`) |
| `agent.deleted` | `agents` | `agent` | An agent was deleted |
| `agent.run.started` | `agents` | `agent`, `run`, `trigger` (`schedule`, `event`, `message`, `manual` or `test`) | A run started |
| `agent.run.finished` | `agents` | `agent`, `run`, `trigger`, `outcome` (`ok`), `duration_seconds`, `messages_sent`, `test` | A run finished well |
| `agent.run.failed` | `agents` | the same, with `outcome` `failed`, `timeout` or `limit`, and `detail` (why, at most 300 characters) | A run failed, ran out of time or hit a model limit. A run skipped because the agent had used up its runs for the day publishes no event. Three failed runs in a row also raise a `doctor.finding` with `code: agent.failing` |

### 3.15 Consolidation events (SPEC-702, additive)

Emitted by `palaia_hub.consolidation.service.ConsolidationService`, one
pair per run over one memory. A run that keeps failing also raises a
`doctor.finding` with the code `consolidation-failing`; a change a stop
interrupted that cannot be rolled back at the next start (a note was edited
since) raises one with the code `consolidation-interrupted`.

| Event | Origin | Data | Fired when |
|---|---|---|---|
| `consolidation.run.started` | `consolidation` | `vault`, `run` (its id), `trigger` (`manual`, `schedule` or `import`), `mode` (`suggest` or `auto`), `state`, `summary`, `error` | A run starts |
| `consolidation.run.finished` | `consolidation` | the same, with the final `state` (`finished` or `stopped`) and `summary` (e.g. `2 merged, 1 moved`); an undo carries `undone` (the change numbers) | A run ends, or a run's changes were undone |
| `consolidation.run.failed` | `consolidation` | the same, `state: failed`, `error` says why | A run could not finish (no model, the model failed three times, a write failed) |

### 3.16 Agent target events (issue #1103, additive)

| Event | Fires when | `data` |
|---|---|---|
| `target.called` | a call to an agent target succeeded | `target`, `kind`, `rule`, `test`, `replied` |
| `target.failed` | a call failed or was stopped by a limit | `target`, `kind`, `rule`, `test`, `error` |

`origin: "targets"`. `rule` is `automation:<id>`, `telegram:<bot>/<chat>` or
`test:<name>`. Neither event carries the content of the call or a secret.
See [targets.md](targets.md).

### 3.17 Agent rules events (SPEC-710, additive)

Emitted by `palaia_hub.agent_rules`. Neither event carries a rule's text, an
agent text, a hook's command or a file's content: only what changed and where.

| Event | `origin` | `data` keys | Fires when |
|---|---|---|---|
| `agent_rules.changed` | `agent_rules` | `what` (`rule`, `project`, `text`, `hook`, `settings` or `device`), `id`, `change` (`created`, `edited`, `removed`, `restored`, `stopped` or `resumed`), `by`, `revision` | The owner changed a rule, a project, an agent text, a hook or a setting, or stopped or resumed a computer, on the dashboard or with an admin tool. A refused change fires nothing |
| `agent_rules.device_conflict` | `agent_rules` | `device`, `slot`, `path`, `state` (`changed`, `removed` or `damaged`) | A computer reported that palaia's block in one of its instruction files was edited by hand, removed or broken, the first time it reports that state for that file. palaia left the file as it was |

### 3.18 Stash events (SPEC-202, additive)

`origin` is `stash`. No event carries a stored value.

| Event | `data` | Fires when |
|---|---|---|
| `stash.set` | `namespace`, `key`, `size_bytes`, `evicted` | A value is written |
| `stash.get` | `namespace`, `key`, `found` | A value is read, found or not |
| `stash.del` | `namespace`, `key`, `deleted` | A delete is asked for |
| `stash.evicted` | `namespace`, `key` | A write pushed this entry out to make room |

## 4. Outbound webhooks

Configured per hook: a target `url`, an event-name filter (`["*"]` for
every event except the `health` heartbeat — name it to receive it — or an
explicit list of event names), and a secret minted at creation time and
never shown again. Every event whose name matches a hook's filter is
delivered:

- **Signed.** `X-Palaia-Signature: sha256=<hex hmac>` over the raw JSON
  body, keyed by the hook's secret (`palaia_hub.hooks.signing`).
- **Idempotent.** `X-Palaia-Event-Id` carries the envelope's `id` — the same
  value on every retry of the same delivery, so a receiver that already
  processed it can safely no-op.
- **At-least-once, durable.** Enqueuing a delivery commits a SQLite row
  (`palaia_hub.hooks.outbox`, one hub-level database — not per-vault)
  *before* any HTTP call is attempted; a hub crash or restart between
  "event happened" and "delivery succeeded" loses nothing.
- **Retried with backoff**, capped, and **dead-lettered** after a fixed
  number of attempts — a dead letter stays queryable via
  `GET /api/hooks/{id}/dead_letters`. An event still waiting when its hook is
  switched off is listed there too, but does not mark the hook as failing.
- **Never logged.** A hook's secret is stored in `hooks.yaml` (plain text —
  unlike a client token, HMAC signing needs the raw key back, so it cannot
  be hashed at rest) and appears in no log line anywhere in
  `palaia_hub.hooks`.

Management: `POST/GET/PATCH/DELETE /api/hooks`, opt-in on the running hub
(mounted when a `HookStore` is given to `create_app`), plus a minimal
dashboard list (create / enable / disable / delete). The trigger →
condition → action automation *editor* — everything beyond a webhook — is
§7 below (SPEC-307).

## 5. Evolution rule

`schema_version` bumps only on a **breaking** change to the envelope shape
itself — a field renamed or removed. Everything else is additive and MUST
NOT bump it:

- A new event name.
- A new optional envelope field.
- A new key inside `data` for an existing event.

A consumer written against v1 MUST ignore any event name or field it does
not recognize rather than fail closed — this is what "unknown-event-version
consumers get a stable envelope" means in practice: the envelope's shape
(the fields listed in §2) is guaranteed not to disappear or change meaning
out from under an existing consumer; new information only ever arrives
alongside it.

## 6. Notes on scope

- `health` is a hub-internal heartbeat, not part of the v1 vocabulary a
  webhook or automation means by "every event": a `"*"` filter or trigger
  does **not** match it (it fires every 15 seconds and describes nothing
  that happened — a wildcard hook used to bank ~5,760 outbox rows a day on
  it). A filter or trigger naming `health` explicitly still receives it.
- Inbound webhooks remain out of scope (SPEC-201/307 Non-goals). The
  session and messenger events that SPEC-201 listed as "later phases" have
  since arrived — `session.*` with SPEC-402 (§3.6) and `message.*` with
  SPEC-403 (§3.7) — as ordinary additive names on this same bus, which is
  what lets SPEC-307's automation actions notify or webhook on them with no
  new automation machinery.

## 7. Automations (SPEC-307)

The trigger → condition → action editor `docs/events.md §4` pointed at as
future work: pick one event name (or `"*"`), an optional AND-combined
condition, and one action. Implemented as `palaia_hub.automations` — its
own store/outbox/dispatcher, deliberately separate from the hooks package
above (see that package's docstring for why a webhook's secret makes a
shared model the wrong shape).

### 7.1 Trigger

Any v1 event name (§3), including the curator's and stash's, or `"*"` for
every event except the `health` heartbeat (§6). **Never** an `automation.*`
event (§7.4) — refused at create time with a plain-language error.

### 7.2 Condition grammar

A **fixed, closed vocabulary — not a general expression language.** A
condition is a list of clauses, **AND-combined**; an empty list always
matches. Each clause is `{field, op, value}`:

- `field`: `event`, `origin`, `vault`, or `data.<key>` — a path into the
  envelope's `data` object. A `data.<key>` clause never matches when the
  key is absent (never raises).
- `op`: `equals`, `contains`, or `prefix` — plain substring/prefix string
  comparison. No regex, no numeric/boolean coercion beyond stringifying
  the envelope's value, no nesting, and nothing here ever calls `eval`.
- `value`: a plain string.

A condition naming an unrecognized field, or an operator outside the three
above, is rejected at create/update time with an error naming exactly what
is wrong — never a bare stack trace.

### 7.3 Templating

`{{event}}`, `{{origin}}`, `{{vault}}`, `{{permalink}}`, `{{data.<key>}}`, and
`{{data}}` alone for the whole `data` object as JSON (issue #1103) —
substituted into an action's template fields at match time (the *rendered*
result, not the template, is what the durable outbox persists — a retry
replays the original render, it does not re-read the envelope). A
placeholder naming a missing key renders empty and logs once per render
call; a bad template **never fails delivery**.

### 7.4 Action kinds

| Kind | Config | Effect |
|---|---|---|
| `webhook` | see §4 above | unchanged — configured through the hooks surface, not this one |
| `memory_write` | `vault`, plus templates for `what_it_concerns`/`why_keep`/`content`/(optional) `source` | Lands a format-spec §7 capture in the named vault's inbox — the same shape a real `capture` tool call produces. |
| `stash_set` | `namespace`, plus templates for `key`/`value` | Sets one stash entry (`palaia_hub.stash`). |
| `notification` | templates for `title`/(optional) `body` | Posts one entry to the dashboard notification center (`GET/POST /api/notifications/*`) — no email/push in v1. |
| `target` | `target` (a target's name), template `text_template` (default `palaia event {{event}}` and `{{data}}`), `max_calls_per_hour` (default 20) | Hands the rendered text, labelled as untrusted, to an agent target: a Claude Code routine, Claude Managed Agents, a ChatGPT workspace agent or any HTTP service (issue #1103, [targets.md](targets.md)). Retried only as the target's kind allows; a routine that may have started is never fired twice. |
| `agent` | `agent` (a palaia agent's name), template `text_template` | Starts a run of the palaia agent with the text as its untrusted input (issue #1103). |
| `messenger` | `to`, `message_type`, `urgency`, templates for `subject`/`body` | Sends a messenger message as the owner (issue #1103); any MCP client picks it up, including claude.ai and ChatGPT. |

Delivery is durable and retried with the exact backoff/dead-letter policy
§4 describes for webhooks (`palaia_hub.automations.outbox`, a separate
hub-level SQLite database from the hooks one) — an event match commits a
row before the action ever runs, so a crash between "matched" and
"executed" loses nothing. A hub stopped between "executed" and "noted as
delivered" hands the delivery over again after the restart, under the same
delivery id. Everything palaia receives itself then acts once: the
messenger (all copies of a broadcast together), the notification center,
the stash and a palaia agent keep the id in the same transaction as what
they store, and a capture carries it as its `origin.session` and in the
commit that adds it. So a message that was read, an entry an agent took
and deleted, or a capture the curator has filed does not come back. Those
receipts stay for at least 30 days, and always as long as the outbox still
holds the delivery. A receiver outside palaia (a webhook, a `target`)
follows its own rule: §4 and [targets.md](targets.md) §4. A delivery whose action kind has no backing
service configured on this hub (no vault registry for `memory_write`, no
stash for `stash_set`) fails with a plain-language error rather than
crashing the worker.

### 7.5 Automation events, and the loop guard

Every delivery outcome fires `automation.fired` (delivered) or
`automation.failed` (dead-lettered), `origin: "automations"` — additive to
the v1 vocabulary, same as the curator's own events. An event whose
automation was removed, or stayed off for more than 7 days, also ends with
`automation.failed`. Its status in the history is `not_run`, and it does not
mark the automation as failing.

The first failure after a success also posts one notification to the
notification center, and `GET /api/automations` carries the reason as
`failure` until a delivery (or a test) works again. Webhooks do the same
under `GET /api/hooks`. The dashboard shows both on the row, with the reason
of every failed run in the history.

**Fixed rule, enforced twice:** an automation never triggers on its own
kind of event. A create/update call is refused outright if the trigger
event starts with `automation.`; independently, the dispatcher's runtime
match never fires on an `automation.*` event even for a `"*"` trigger.
Both are tested.

**And its actions' consequences never feed back.** A `memory_write` lands
a note, which publishes `memory.entry.created`; a `stash_set` publishes
`stash.set`. Those events are caused by an automation, and no automation
fires on them — not the one that acted, not another one with a `"*"` or
matching trigger — so a "log every note" recipe cannot write a note about
its own note forever. The dispatcher knows which automation is acting
while its action runs and skips whatever the action publishes.

Two rules cover what comes back later, outside the action itself. The
curator is not woken by a note an automation or a palaia agent saved; its
next regular pass (every 15 minutes) files it. So a rule that saves a note
on `curator.run.finished` does not keep the curator running. And an
automation never starts the palaia agent whose own run caused the event,
the same rule that holds for an agent's own event triggers.

One exception: `target.failed` from an automation's call to an agent
target reaches the other automations, so a rule that reports failed calls
also hears about this one. It never reaches an automation whose own action
led to it, directly or through other automations, so rules that react to
each other's failed calls stop after each has acted once. A test fire's
failure reaches no automation.

**Ceiling.** On top of both guards, one automation fires at most 60 times
per minute; further matches within that minute are dropped with one
warning in the log. Hitting it means the trigger or condition is too
broad for what a person set up.

**Retention.** The per-automation delivery log keeps resolved rows
(delivered, dead, test-fired) for 30 days and at most the newest 1000 per
automation; pending rows are never pruned. `GET
/api/automations/{id}/deliveries` returns one page, newest first —
`?limit=` (default 100, max 500) and `?before=<id>` (the last id of the
previous page) walk further back. Webhook outboxes prune the same way.

### 7.6 Test-fire

`POST /api/automations/{id}/test_fire` builds one synthetic envelope from
caller-supplied sample data and runs it through the *same* match →
condition → render → execute code every real event goes through — real
vault write, real stash set, real notification — scoped to the one
automation being tested (it does not also fire every other automation
subscribed to the same trigger) and resolved synchronously. Its delivery
log entry carries `test: true`, same shape as every other row, distinct in
the per-automation log (`GET /api/automations/{id}/deliveries`) from real
traffic.
