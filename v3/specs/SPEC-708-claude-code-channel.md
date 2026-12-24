---
id: SPEC-708
title: Telegram to a Claude Code session — channel destination and relay plugin
phase: 7
depends_on: [SPEC-402, SPEC-404, SPEC-306]
model: opus-5
effort: high
status: in-progress
---

# SPEC-708: Telegram to a Claude Code session

## Goal
Issue #494: a person writes to a bot in Telegram, a Claude Code session on
their computer gets the message while it runs, and its answer lands in the
same chat. palaia's Telegram connector (`docs/telegram.md`) already owns the
bots, the `(bot, chat)` routing and the per-profile send grants; this spec
adds the session as a routed destination and the small local program Claude
Code needs to receive it. It is SPEC-404 deliverable 4's "`claude/channel`"
path, built now that the protocol is documented.

## Protocol facts (checked 2026-12-15)
Sources: code.claude.com/docs/en/channels, /channels-reference, /mcp ("Push
messages with channels"), and Anthropic's own Telegram, Discord and
iMessage channel plugins (github.com/anthropics/claude-plugins-official,
`external_plugins/`).

- A channel is an MCP server that declares
  `capabilities.experimental["claude/channel"]` and sends
  `notifications/claude/channel` with `{content, meta}`; `meta` keys must be
  identifiers (letters, digits, underscore), others are dropped.
- Claude Code starts a channel itself, as a **local stdio process**. A
  remote HTTP server cannot be a channel.
- A channel outside Anthropic's allowlist loads only with
  `--dangerously-load-development-channels plugin:<name>@<marketplace>`, in
  an interactive session, after a confirmation; never with `-p` or the
  Agent SDK. An organisation can allow a plugin with
  `allowedChannelPlugins`.
- On Claude Code's newer MCP runtime, a channel that negotiates protocol
  revision 2026-07-28 is not registered; it must answer an older one.
- Notifications are not acknowledged. The optional permission relay
  (`claude/channel/permission`) forwards tool approvals and is meant for
  channels that authenticate the *sender*.

## Fixed design points (do not weaken)
- **A route names a profile and a channel, not a session.**
  `destination: {kind: session, profile: <profile>, session: <name>}`; the
  name matches the route-key pattern. A session handle is minted per
  registration and cannot live in `config.yaml`. Names are per profile: a
  session of another profile opening the same name neither receives nor
  displaces anything.
- **Newest opening wins, within the profile — over a listener only when
  asked.** Opening a name registers a fresh SPEC-402 session (platform
  `claude-code`, agent kind `telegram-channel`, capability
  `telegram-channel:<name>`). An older session of the same profile on the
  same name that is no longer listening is superseded. One that *is*
  listening is superseded only by an opening with `takeover` set; any
  other opening is refused (`reason: busy`) and registers nothing
  (issue #1094: a plugin Claude Code started without registering it as a
  channel — say, the organisation allowlist lacks it — cannot tell, and
  must not displace the session that listens). The plugin retries a busy
  name every 10 s, so a restart still gets its route back once the old
  listener's grace ends, and its `take_over_channel` tool sets `takeover`
  on the person's request. A superseded listener is told so once its
  queue is empty, and stops until it is asked to take the name back.
- **Listening starts with the first wait.** A session that opened a name
  but never called `wait` is not listening; the 20 s grace counts from the
  end of a real wait (issue #1094).
- **The directory records the binding.** The registration stores the
  opening profile and the channel name in the directory's
  `channel_binding` table, in the same transaction and out of reach of any
  MCP tool. `wait` and `close` check it: after a hub restart it, not the
  caller, decides the session's profile and name, and a handle without a
  binding is no channel session (close cannot sign out an ordinary one).
- **Live only, no store** (ADR-006). A message is handed over only while a
  wait is in flight or ended less than 20 s ago; otherwise delivery fails
  with "nobody is listening" on the dashboard's recent list and in the hub
  log. The per-session queue bridges the gap between waits only and holds
  at most 100 messages.
- **Receiving needs the send grant.** The listening profile's
  `telegram.grants` must cover the chat (by id or `@name`) when a message
  is queued and again when it is handed over. Replies use the existing
  `telegram_reply`, `telegram_send` and `telegram_edit`, and so the same
  grant; a grant naming a group's `@name` also covers a reply by the
  numeric id Telegram reported for that name.
- **The relay is thin.** `palaia-channel` holds no bot token and no state.
  It speaks MCP to Claude Code over stdio and to the hub over the profile's
  ordinary MCP endpoint (the desktop bundle's `HubConnection`, vendored
  byte-identically), and only translates. On a profile with semantic tool
  routing it calls every hub tool through `invoke_tool` (issue #1094).
- **A tool call is never sent twice.** The vendored connection retries a
  `tools/call` only when the connection to the hub never came up (each
  goes over a fresh connection, so that is certain); once the hub may have
  read it, a lost answer is reported as "outcome unknown" instead
  (issue #1094).
- **A public `@name` is confirmed before it is relied on.** A grant that
  covers a numeric chat id only through the `@name` Telegram reported for
  it is checked with `getChat` before a send, edit or delete; a name that
  moved to another chat refuses the send and drops the old mapping, and
  learning a name for one chat forgets any other chat remembered under it
  (issue #1094).
- **Only an activated channel listens.** The plugin opens the hub channel
  only when the command that started it names it after `--channels` or
  `--dangerously-load-development-channels`; Claude Code sends a channel
  server no signal of its own. Otherwise it offers its tools only.
- **Target and credentials travel together.** The hub address and the key
  or sign-in settings come from the environment or from the settings file,
  never mixed.
- **Permission relay only behind named senders (issue #1083).** A route
  may name its `senders` (Telegram user ids); a message from anyone else
  is not delivered, for any destination kind. The plugin declares
  `claude/channel/permission` only when it was started as a channel and
  `telegram_channel_info` reports that a `session` route pointing at its
  name (for its profile) names senders. The hub marks each handed-over
  message `approver` when its route is a `session` rule pointing at that
  session's profile and channel, names senders and the sender is one
  (checked again at hand-over, where a queued message keeps at most the
  flag it had at delivery, issue #1166), and the session remembers the chats
  approvers wrote from (at most five; a takeover starts empty). The plugin
  sends a `permission_request` prompt through `telegram_channel_prompt`
  (`telegram:send`): the hub sends it, under the profile's grant, only from
  the session that holds the channel and only to those chats whose rule
  still points at the channel and still names the approver — checked
  before every part, with the chat's public name confirmed with Telegram
  wherever the rule does not name the chat by its id (issue #1192) — and
  returns each chat reached with the last part's message id. Each prompt
  carries an answer code of the plugin's own, never shown twice in a
  session, in place of Claude Code's request id (issue #1191). The plugin
  keeps the request open (at most an hour, at most 20) and turns an
  approver's `yes|no <code>` into `notifications/claude/channel/permission`
  with Claude Code's request id only for an open request, from a chat the
  prompt reached, written after it there, and only once; an answer that
  arrives before the hub said where the prompt went is held and checked
  once it has (issue #1197). It ignores the same words from anyone else
  and drops any other answer. Changing who may approve — a `session` rule
  with senders added, changed, moved or removed, its bot's token, transport
  or webhook secret, or a more specific rule of that bot added or removed
  where the rule is the bot's wildcard or a public `@name` (issue #1190) —
  needs the signed-in owner on the dashboard (rc19 review). Field names as documented in
  code.claude.com/docs/en/channels-reference ("Relay permission prompts"),
  checked 2026-12-17.
- **Messenger envelopes ride the same wait (issue #1084).** A channel
  session is a SPEC-402 session, so SPEC-403 envelopes can be addressed to
  its handle. `telegram_channel_wait` collects them through the messenger
  itself (`MessengerService.check` with the session's handle and secret),
  so delivery state, redelivery of what is not acked, the body cap and
  expiry are the messenger's, and the envelopes stay in its store. They
  come under the messenger's scopes: collected only on a profile with
  `messenger: true`, and for a token with `messenger:read`. The messenger tells the channels when an envelope
  lands (`MessengerService.watch`), so a wait in flight returns at once.
  The batch marks each item by `kind` (`telegram` or `messenger`, the
  latter with `thread`, the conversation's first envelope id). The plugin
  pushes an envelope once, as `notifications/claude/channel` with meta
  `kind=messenger`, `envelope_id`, `from`, `message_type` and `thread`,
  and answers through `answer_message` (`messenger_send` from the
  session's handle, with `reply_to`). A superseded session is handed every
  envelope the plugin does not name as pushed before it is told it was
  superseded (issue #1167); while some are held back because it has 500
  open ones, the wait stays open for room, the batch says `superseded`, and
  only `take_over_channel` ends that early (issue #1260). A tool prompt is
  sent only if the session still holds the channel right before each part
  goes out, after every lookup at Telegram (issue #1260). A wait in flight asks whether the profile
  still has the messenger on before every inbox read (issue #1193).
- **An envelope is acknowledged only when Claude acts on it (issue
  #1125).** Claude Code does not acknowledge a channel notification and
  drops it silently where it did not register the plugin as a channel
  (channels-reference, "Notification format", checked 2026-12-17), so a
  push is no delivery to Claude. The plugin calls `messenger_ack` — in the
  inbox of the session the envelope reached, so `messenger:send` — only
  when Claude answers with `answer_message` or calls
  `acknowledge_message`; neither wait nor close acknowledges anything.
  Until then the envelope stays `delivered`, the messenger's state for
  "handed over, not confirmed", and the sender sees exactly that. The
  wait's `pushed` names the envelopes the plugin pushed and Claude has not
  acted on (at most 500); the hub leaves them out of the batch and hands
  over new ones only while the open ones leave room for 500 (issue #1168),
  and the plugin forgets only ones that are no longer open: acknowledged,
  or named in the batch's `closed`, the pushed ids the inbox no longer
  holds open (expired, or acknowledged elsewhere). It names ones past their
  expiry last, so they never crowd out an open one (issue #1260). Only news — a Telegram
  message or an envelope not handed over before — ends a wait early, so an
  unacknowledged envelope neither returns on every wait nor makes the
  plugin poll in a loop.

## Deliverables
1. `palaia_hub.telegram.models`: `kind: session` with a validated
   `session` name, refused on other kinds.
2. `palaia_hub.telegram.channels.SessionChannels`: open, wait (long wait,
   default 25 s, at most 50 s), close, deliver, and the session list for
   the dashboard. Each call is authenticated by the SPEC-402 handle and
   session secret and refused for another profile; after a hub restart a
   wait re-attaches the still-registered session to its name.
3. `TelegramService` routes `kind: session` through it; the hub passes the
   directory in; a session route on a hub without one is a startup warning.
4. Gateway tools `telegram_channel_open`, `telegram_channel_wait`,
   `telegram_channel_close` and `telegram_channel_info` (issue #1083) on
   `telegram: true` profiles, under the `telegram:read` scope, and
   `telegram_channel_prompt` (issue #1083) under `telegram:send`;
   `telegram_channel_wait` also carries the session's messenger envelopes
   on a profile with the messenger on, under the messenger's scopes
   (issue #1084).
5. `v3/clients/channel/`: the `palaia-channel` plugin (Node 18 or later):
   `plugin.json`, `.mcp.json`, `palaia-channel.mjs` and the vendored
   proxy. Tools `reply` (split at Telegram's 4096-character limit, the
   first part threaded, never inside a character), `edit_message`,
   `take_over_channel`, `answer_message` (issue #1084) and
   `acknowledge_message` (issue #1125). Settings from the environment
   or `~/.claude/channels/palaia/.env`: `PALAIA_HUB_URL`, `PALAIA_TOKEN` or
   the bundle's OAuth variables, `PALAIA_CHANNEL` (default `claude-code`).
   Listed in the repository's root `.claude-plugin/marketplace.json`.
6. Dashboard: the Telegram rule editor offers **A Claude Code session**
   with a channel-name field; a rule shows who is listening, or that
   nobody is. English and German catalogs.
7. Docs: `docs/telegram.md` §11, `docs/messenger.md` §8, the site's Telegram page, the Claude Code
   connect page, and the ADR-006 addendum.

## Acceptance criteria
- [x] a routed message reaches the listening session; with no listener,
      a superseded listener or a chat outside the grant it is refused with
      the reason (`tests/telegram/test_channels.py`)
- [x] end to end over a real hub and the real plugin as a Node subprocess:
      handshake with the channel capability, the 2026-07-28 fallback, the
      notification and its meta, a split reply, a refused chat, and a clean
      exit that deregisters (`tests/telegram/test_channel_plugin.py`)
- [x] a messenger envelope to the listening session arrives as a channel
      event, and `answer_message` answers it in its thread; delivery state
      and redelivery as for a polled envelope
      (`tests/telegram/test_channel_envelopes.py`,
      `tests/telegram/test_channel_plugin.py`)
- [x] a pushed envelope stays `delivered` — through later waits and the
      close — until Claude answers it or calls `acknowledge_message`; an
      envelope already pushed neither ends a wait early nor keeps a
      superseded session going (issue #1125, same files)
- [x] the vendored proxy is byte-identical to the bundle's; the plugin
      validates with `claude plugin validate`
- [ ] a real Claude Code session accepts the channel with the
      development flag (needs an interactive, signed-in session; not
      verifiable in CI)

## Non-goals
Media in either direction; Discord or iMessage bots on the
hub (their official channel plugins use the same contract, so a hub-side
connector for them would reuse this destination); Codex or other clients
(no equivalent push channel is documented for them); a message store.
