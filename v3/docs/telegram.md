# palaia Telegram connector — setup, routing and permissions

> A hub-side channel between the people who own it and the agents that work
> for them. One hub serves several bots; each bot's traffic is routed by
> *where it came from* to one of the hub's existing surfaces; agents send
> back through MCP tools, fenced per profile. The design decision behind
> "there is no tool that reads Telegram" is
> [ADR-006](../decisions/006-telegram-reading-surface.md).
>
> Status: first cut (issue #411), running in the hub since issue #439, and
> set up from the dashboard since issue #463: the **Telegram** screen adds,
> changes and removes bots, routing rules and send permissions, stores a
> bot's token, and applies every change to the running hub — no restart,
> no hand-editing `config.yaml` (§8). The hub starts one long-poll task per
> polling bot, mounts the webhook route and gives `telegram: true` profiles
> the tools. Text messages only — media is recorded as a *reference* and
> not downloaded. Since issue #494 a chat can also be routed to a running
> **Claude Code session** (§11).

## 1. What it does, in one picture

```
        a person, on their phone
                  │
           Telegram bot "support"
                  │  long poll (default) or webhook
                  ▼
   ┌──────────────────────────────┐
   │  normalise → route → deliver │      routing key: (bot, chat)
   └──────────────────────────────┘
        │             │           │            │
   messenger      vault inbox/   hub event    Claude Code
   envelope        capture       (→ automations)  session (§11)
```

A route can also hand a message to a palaia agent or to an agent target
(§4).

and back the other way:

```
   agent  ──telegram_send/telegram_reply──▶  grant check  ──▶  Telegram
                                            (per MCP profile,
                                             default-deny)
```

## 2. Setup

Everything in this section is done on the dashboard's **Telegram** screen
(§8). The configuration it writes is shown in §3, for reference and for
anyone who prefers the file.

### 2.1 Create the bot and store its token

Talk to [@BotFather](https://t.me/botfather) in Telegram, create a bot, copy
the token it gives you. On the **Telegram** screen, **Add a bot**: give it a
short name on the hub (`support` — what rules and agents call it), and paste
the token into **Bot token**. The token goes into the hub's encrypted secret
store — **never into `config.yaml`**, which only names the secret it is
filed under (`telegram_<name>` unless you choose another). Then **Check
connection**: Telegram answers with the bot's `@username`, or with why it
refused the token.

Without the dashboard, the same two steps are the secret store's write-only
route and the `telegram:` section of §3:

```
PUT /api/secrets/telegram_support      {"value": "123456789:AA…"}
```

The token lives encrypted under `<home>/secrets.sqlite3`.

### 2.2 Let the bot see messages

By default a bot in a group only receives messages that mention it. To have
it receive everything in a group or channel, turn **Group Privacy** off in
BotFather (`/setprivacy`) and add the bot to the chat. For a channel, add it
as an administrator.

### 2.3 Find the chat id

Send one message to the chat, then open the dashboard's **Telegram** screen:
under *Recent messages* the message shows as "No rule matched", followed by
the exact `chat:` values a route could use — the numeric chat id first (the
same keys are in the hub's `telegram.message.dropped` event). Click one and
the rule editor opens with the bot and that chat filled in: pick where its
messages go and save, and the next message follows the rule. Group and
channel ids are negative — `-1001234567890` — which is normal.

## 3. Configuration

This is the `telegram:` section the dashboard writes (§8) — or that you can
write by hand:

```yaml
telegram:
  bots:
    - key: support                      # the hub's own name for this bot
      token_secret: telegram_support    # a secret NAME, never the token
      label: Support bot
      transport: polling                # polling (default) | webhook
    - key: personal
      token_secret: telegram_personal

  routes:
    # everything through "support" in the ops channel → an agent's inbox
    - bot: support
      chat: "-1001234567890"
      destination:
        kind: messenger
        to: ops-agent                   # a session handle, or a broadcast query
        message_type: inform            # request|inform|question|handoff|broadcast
        urgency: normal
    # anything else through "support" → a note in the work vault's inbox/
    - bot: support
      chat: "*"
      destination:
        kind: inbox
        vault: work
    # the personal bot's direct chat → a hub event, which automations see
    - bot: personal
      chat: "987654321"
      destination:
        kind: event
        label: personal-dm
    # a second personal chat → the Claude Code session listening as "laptop" (§11)
    - bot: personal
      chat: "123456789"
      destination:
        kind: session
        session: laptop
        profile: default              # the tool set whose session receives
    # a support group → the agent target "support" (Managed Agents, docs/targets.md)
    - bot: support
      chat: "-1009876543210"
      destination:
        kind: target
        target: support
        max_calls_per_hour: 20        # this rule's own limit (default 20)

  grants:
    # which MCP profile may send, through which bots, to which chats
    - profile: default
      bots: [support, personal]
      chats: ["-1001234567890", "123456789"]

  poll_timeout_seconds: 30
```

And on the profile that should get the tools:

```yaml
gateway:
  profiles:
    - path: default
      vaults: [work]
      telegram: true
```

A cross-reference that does not resolve — a route naming a bot that is not
configured — is refused when the hub loads the file, not silently ignored.
A rule that can never match is the worst thing a routing table can contain.

**Changes made on the dashboard apply at once; hand edits on restart.** The
Settings › Telegram page writes each change to this section and hands it to the
running connector in the same step (§8): a new polling bot starts polling, a
removed or switched-off one stops, and the next message meets the new rules.
Editing `config.yaml` by hand is still possible, but the hub reads the file
once, when it starts — a hand edit applies after a restart. A vault created
or deleted later counts at once for an `inbox` route. For every part of the section it can already tell will not work —
an `inbox` route to a vault it does not have, a `messenger` route on a hub
with no messenger, a `target` or `agent` route to one that does not exist, a
webhook bot on a `locked` hub — the hub logs a warning
at startup, and the dashboard shows the same list after every save; the
rest runs.

A hub with no `telegram:` section at all runs an empty connector: no bot, so
nothing polls, every webhook address answers `404`, and a `telegram: true`
profile's tools list no chat and can send nowhere. The section appears the
first time a bot is added on the dashboard.

## 4. The routing table

The key is `(bot, chat)`. For each inbound message three chat keys are tried,
**most specific first**:

1. the numeric chat id (`-1001234567890`)
2. the chat's public `@name`, when it has one (case-insensitive)
3. `*` — every chat this bot receives from

The first rule that exists wins. **Order in `config.yaml` does not matter**:
an operator who appends a catch-all to the bottom of the file and one who
puts it at the top get the same delivery.

A public name can move to somebody else, who would then get the messages. So
the dashboard and `/api/telegram/routes` save a rule by the numeric id: an
`@name` given there is looked up (Telegram knows groups and channels, the last
message knows a person) and refused when nobody can say which chat has it. A
rule saved with an `@name` before, or written into `config.yaml` by hand, keeps
working and gets the id the next time it is saved.

A wildcard is a wildcard over *chats within one bot*. It never reaches across
bots — that is the whole point of the `(bot, chat)` key, and it is what lets
the same chat id mean different things through two different bots.

Nothing matched? The message is dropped, a `telegram.message.dropped` event
fires naming the three keys that *would* have matched, and the poll offset
advances anyway. Dropped is a normal outcome, not an error.

### Only some people (`senders`)

A rule can name the people whose messages it delivers, by Telegram user id
(issue #1083). The dashboard's rule editor calls it **Only these people**:

```yaml
- bot: personal
  chat: "-1001234567890"
  senders: [123456789, 987654321]
  destination: {kind: session, profile: default, session: laptop}
```

A message from anyone else — and one with no sender, like a post in a
channel — is not delivered, whatever the destination. The recent list on
the dashboard shows it as not delivered, with the sender's id in the
reason, so adding someone is a matter of copying that id into the rule.
Ids, not `@names`: a username can change hands, an id cannot. Without
`senders`, a rule delivers every message in its chat, as before. On a
`session` rule the list also decides who may answer Claude Code's tool
approvals from Telegram (§11) — so on such a rule, adding, changing or
removing the list, moving the rule to another chat or channel, or changing
the bot it uses (its token, transport or webhook secret) needs the
signed-in owner, also in the `locked` posture where anyone on the network
may otherwise use the dashboard. The same holds for adding or removing a
rule for one chat of a bot, when a rule of that bot for every chat (or for a
public `@name`) names people: it changes whether that chat falls under it.
An admin key (`hub:admin`) may do all this too.

### Destinations

| `kind` | Lands in | Needs |
|---|---|---|
| `messenger` | A [messenger](messenger.md) envelope, sent **as the owner** to `to`: `app:<name>` or `project:<words>` for the open session of an AI app or a project, `*` with `message_type: broadcast` for all, or one handle, which works until that session ends | `to` |
| `inbox` | A capture in that vault's `inbox/`, for the curator | `vault` |
| `event` | A `telegram.routed` event on the hub's bus | — (optional `label`) |
| `agent` | A run of a [palaia agent](../specs/SPEC-704-palaia-agents.md) (SPEC-704), which answers in this chat | `agents` (one or more agent names; with several, a message names its agent with `@name`) |
| `session` | The Claude Code session of that MCP profile listening on that channel name, live (§11) | `session`, `profile` |
| `target` | An [agent target](targets.md): a Claude Code routine, Claude Managed Agents, a ChatGPT workspace agent or an HTTP service. Where the target can answer (Managed Agents), its answer comes back into this chat as a reply to the message | `target` (optional `max_calls_per_hour`, default 20) |

A `target` route hands the message on in the background, labelled as
untrusted content from a Telegram chat ([targets.md §3](targets.md)), and
returns at once: a Managed Agents turn can take minutes, and the next
message must not wait for it. A target that cannot answer through its API
(a routine, a ChatGPT workspace agent, an HTTP service) gets the bot, chat
and message id with the message, so an agent connected to palaia can answer
with `telegram_reply`. Nothing is kept on disk: a call that is still
retrying when the hub stops is lost (ADR-006). palaia remembers only the
update's id and whether a call of it may have reached the target: Telegram's
redelivery of an update is handed over once, except when no attempt before
could have reached the target (no connection, or refused before the call);
then it is handed over again under the same retry key and hourly slot. The route's
`max_calls_per_hour` and the target's own limit both apply; a message over
either limit is not handed on, and a `target.failed` event says so. Whether
the target takes the message (it exists, is switched on and has calls left)
is decided before the route returns, so the webhook answer, the dashboard's
recent list and `telegram.message.handled` report a refused message as not
delivered, with the reason. A call that fails for good later changes the
entry in the recent list to not delivered, sends `telegram.message.handled`
again, answers in the chat, and posts one notification until the target
takes a message again.

An `agent` route works the same way: a deleted or switched-off agent, one
that has done its runs for the day, or a message that names none of several
agents is reported as not delivered with the reason, and palaia says so in
the chat, at most once in ten minutes for the same reason.

There is no `kind: automation`. Automations fire off hub events, so
`kind: event` *is* how a Telegram message triggers one.

An `agent` route also widens that agent's outbound rule for the run it
starts: the agent may answer the chat that wrote to it, in addition to its
own `reports_to` chats. Agent profiles never need, and cannot get, an
outbound grant: `palaia_hub.agents.runtime.AgentTelegramFence` decides for
them (see `site/docs/src/content/docs/palaia-agents.md`).

Why "as the owner" for a messenger route: the person who typed the message
is the hub's owner or someone talking to them, and neither has a session
handle to speak from. The envelope's `from` is `owner`, which no agent
handle can collide with. Read it as "relayed by the owner's routing rule",
not "written by the owner": in a group the words may be anyone's, which is
why the body opens with who wrote them.

## 5. Sending: the tools, and what they may do

| Tool | Does | Scope |
|---|---|---|
| `telegram_list_chats` | Every `(bot, chat)` this profile can see, where its inbound traffic goes, and whether this profile may send there | `telegram:read` |
| `telegram_send` | Send text | `telegram:send` |
| `telegram_reply` | Send text threaded under an existing message | `telegram:send` |
| `telegram_edit` | Replace the text of a message *this profile* sent | `telegram:send` |
| `telegram_delete` | Delete a message *this profile* sent | `telegram:send` |
| `telegram_channel_open` | Start listening as a Claude Code session on a channel name (§11) | `telegram:read` |
| `telegram_channel_wait` | Wait for the next messages routed to that session (§11) | `telegram:read` |
| `telegram_channel_close` | Stop listening (§11) | `telegram:read` |
| `telegram_channel_info` | Whether a rule pointing at a channel name names its senders (§11) | `telegram:read` |
| `telegram_channel_prompt` | Send the session's tool approval prompt to the chats people the rule names wrote from (§11) | `telegram:send` |

There is deliberately **no tool that reads inbound messages** — see
[ADR-006](../decisions/006-telegram-reading-surface.md). The channel
tools are not one: they hand over only what a `session` route delivers, live,
to the session the route names, and only for chats the profile may answer
(§11, and the ADR's addendum).

**Two independent fences, and both must pass.**

1. The **scope** on the client's token (`telegram:read` / `telegram:send`)
   says whether this client may use the connector at all. A token the
   dashboard issues for a `telegram: true` profile carries both, the same
   way it carries a vault's read/write pair.
2. The **grant** (`telegram.grants`) says which bots and chats this *profile*
   may address. It is **default-deny**: a profile with the tools mounted, a
   valid token and no grant entry sends nothing, and is refused by name.

The deny is at the level of the entry, not the fields. `- profile: default`
on its own means "every configured bot, every chat" — that is what an
operator who named the profile and nothing else meant. Narrow by listing
(`bots: [support]`, `chats: ["-1001234567890"]`); an explicit empty list
(`chats: []`) denies everything, which is how a profile is switched off
without deleting its entry.

The profile is fixed when the tool server is built — it is not a tool
argument and cannot be supplied by a caller.

**Edit and delete are fenced to this hub's own messages.** Telegram would let
a bot that administrates a group delete a member's message; that is group
moderation, which this connector does not do. A message sent before the hub
last restarted is also no longer tracked (the ledger is in memory and
bounded) and gets the same refusal, with the reason stated.

**The curator profile can never carry these tools.** It runs a model over
your notes unattended; a channel to people outside the hub is an
exfiltration path with a delivery receipt. Refused in the schema and again
at mount time.

## 6. Transports

**Long polling (the default).** An outbound HTTPS request that Telegram
holds open. Works behind NAT, works in `locked` mode, needs no public URL
and no certificate. A failed poll backs off (1s, doubling, capped at 60s)
and retries — the loop does not end.

**Webhook (opt-in, `cloud`/`open` hubs).** Telegram pushes to
`POST /telegram/webhook/<bot key>`. A webhook bot on a `locked` hub can never
receive anything — Telegram has no public URL to push to — so the hub logs a
warning for it at startup; use polling there. Set up:

1. Store a random value as a secret, e.g. `telegram_support_hook`.
2. Name it in the bot's `webhook_secret`, and set `transport: webhook`.
3. Call Telegram's `setWebhook` with `url` = your public hub URL +
   `/telegram/webhook/support` and `secret_token` = **the same value**.

Telegram then echoes that value in an `X-Telegram-Bot-Api-Secret-Token`
header on every delivery, and the hub compares it in constant time. The URL
is *not* a secret — it contains the bot key, which appears in `config.yaml`,
logs and the dashboard — so that header is the endpoint's only credential.
A webhook bot with no `webhook_secret` is refused by the config schema, and
one whose secret store entry is empty answers `503` rather than accepting an
unverified update.

Reaching the route from the internet:

- **The packaged image** proxies `/telegram/webhook` to the hub, next to
  `/api`, `/mcp` and `/oauth` — the dashboard's static files never answer
  it. `/telegram` itself is a dashboard address (it opens Settings ›
  Telegram), so only the webhook path is proxied.
- **`cloud` mode** keeps everything but the MCP endpoint and its sign-in
  pages off the tunnel. Once `config.yaml` has an enabled webhook bot, the
  exposure wizard's tunnel guidance (Tailscale and cloudflared) forwards
  `/telegram/webhook` as well; without one it does not. In `open` mode the
  whole hub is public already.
- **Guessing the secret is throttled** in `cloud`/`open`: every `401` from
  this route counts against the caller in one bucket shared by all bot
  keys, like a guessed sign-in, and after 10 in a minute that caller gets
  `429`. Telegram's own deliveries succeed, never count, and are never
  slowed by somebody else's guessing.

Both transports run the same code after the update arrives. An update that
was received but could not be delivered still answers `200`: Telegram retries
anything else, and a hub-side failure must not become a redelivery loop.

## 7. Events

| Event | Carries | Note |
|---|---|---|
| `telegram.message.received` | Message metadata | Every inbound message, routed or not. **No text.** |
| `telegram.message.dropped` | Message metadata + the chat keys that would have matched | No route claimed it |
| `telegram.message.sent` | Bot, chat, message id, sending profile | **No text.** |
| `telegram.routed` | Message metadata **+ the text** | Only from a `kind: event` route |
| `telegram.message.handled` | Message metadata + routed, destination, delivered | After delivery, once the outcome is recorded for the dashboard. **No text.** |
| `telegram.bot.state` | Bot, `ok` or `failing`, the error line | A polling bot's first answer or first failure, then each time it starts failing or recovers — once per change, not per poll. **No token.** |
| `telegram.config.updated` | What changed (`bot`, `route` or `grant`), how, and its key | After every change saved on the dashboard (§8). **No token, no secret name.** |

The rule and its one exception: a human's words do not go on the event bus,
because the bus feeds every SSE listener and every outbound webhook this hub
is configured with — the same reason SPEC-403 keeps message bodies off it.
`telegram.routed` breaks that rule on purpose, because an operator who wrote
`kind: event` asked for exactly this. If you want a message to trigger an
automation without putting its text on the bus, route it to `inbox` or
`messenger` and have the automation trigger on
`telegram.message.received` instead.

## 8. The dashboard

The dashboard's **Telegram** screen (under *Settings*) is where the owner
sets the connector up and sees it at work — a dashboard screen, not
something an agent can read or change (ADR-006, and MASTERPLAN §4 rule 8:
this is administration):

- **Bots** — per bot: *Connected*, *Failing* (with the last error),
  *Not checked yet*, *Disabled* or *Token missing*; when it last received a
  message; and a **Check connection** button, which asks Telegram whether
  the token works (`getMe`) and is the only thing on the screen that calls
  Telegram at all. **Add a bot**, **Edit** (display name, how messages
  reach the hub, switched on or off, a new token or delivery secret) and
  **Remove**. A bot's name on the hub cannot change — rules, grants and
  agents address it by that name. A bot still named by a rule or a grant
  cannot be removed until those are; switching it off keeps them. Its
  stored token stays in the secret store.
- **Where messages go** — the routing table (§4), in plain words, with
  **Add a rule**, **Edit** and **Remove**.
- **Who can send** — the grants of §5: which tool sets may send,
  through which bots, to which chats. A tool set with no entry sends
  nothing. The curator cannot be given one. **Settings › Advanced › Tool
  sets** has the matching switch, **Include Telegram tools**, that gives a
  tool set the tools in the first place.
- **Recent messages** — the last 50 across every bot, newest first: which
  bot, which chat, how long, and whether it was delivered, failed (with the
  kind of error — the hub log has the rest, since an error can quote the
  message), or matched no rule (with the `chat:` values a rule could use —
  click one to write that rule, see §2.3).

Every save is checked the way the hub checks `config.yaml` when it loads —
a rule naming a bot that does not exist is refused, and so is a webhook bot
without its delivery secret — then written to `config.yaml` (only the
`telegram:` section is rewritten; the rest of the file, comments included,
is left as it was), then applied to the running hub. The token never passes
through any of it: the screen stores it with the secret store's write-only
`PUT /api/secrets/<name>`, and storing one wakes a bot that was waiting for
it instead of leaving it to retry up to a minute later.

It keeps **metadata only, in memory**: no message text is ever stored or
shown, and everything on the screen starts over when the hub restarts. It
updates live off the `telegram.*` events in §7 — `telegram.message.handled`
once each outcome is recorded, and `telegram.bot.state`, which is how a bot
turns green on its first answer or red when it starts failing, without a
reload. Behind it: `GET /api/telegram/status`,
`POST /api/telegram/bots/<key>/check`, and the editor's
`POST /api/telegram/bots`, `PATCH`/`DELETE /api/telegram/bots/<key>`,
`POST /api/telegram/routes`, `PUT`/`DELETE /api/telegram/routes/<bot>/<chat>`
and `PUT`/`DELETE /api/telegram/grants/<profile>` — each answering with the
new status — owner-only like the rest of `/api/`.

## 9. The token, and where it is not

- Not in `config.yaml`: a bot names a *secret*, and the model has no field a
  token could be written into (an extra key is refused).
- Not in logs: a Telegram token travels in the URL *path*
  (`/bot<token>/sendMessage`), which the hub's other redaction patterns do
  not look at. `palaia_hub.logging` matches its shape, and the Bot API client
  scrubs it again before raising — an API error names the *method*, never the
  URL.
- Not in tool output: no result model has a field for it.
- Not in the dashboard's editor: no request to `/api/telegram` has a field
  for it — one that tries is refused, not silently dropped — and no answer
  or `telegram.config.updated` event carries it.

## 10. Not in this first cut

- **Media**: attachments are recorded as references (`file_id`, name, size)
  and passed into the destination as text. Nothing is downloaded or uploaded.
- **Telegram login** for hub access: out of scope — the hub's own sign-in is
  unchanged.
- **Group administration**: out of scope, and actively fenced off (§5).

## 11. Talk to a Claude Code session

A route of kind `session` sends a chat's messages into a running Claude Code
session, and the session answers in the same chat. It uses Claude Code's
**channels** (research preview): a channel is a small MCP server that Claude
Code starts as a local process and that pushes messages into the session.
Claude Code requires that process to run on the same computer, over stdio
(code.claude.com/docs/en/channels-reference), so the hub cannot be the
channel itself. The **palaia-channel** plugin in this repository's plugin
marketplace (`v3/clients/channel`) is that local process: it holds no bot
token and no state, and only relays between Claude Code and the hub.

```
 Telegram ─▶ hub: route (bot, chat) → kind: session, profile: default, session: laptop
                         │  delivered live to default's listener on "laptop"
                         ▼
     palaia-channel (local, started by Claude Code)  ─▶  notifications/claude/channel
                         ▲                                        │
                         └──── reply / edit_message ◀── Claude ───┘
                               (→ telegram_send / telegram_reply / telegram_edit,
                                  checked against the profile's grant)
```

The same plugin also brings messenger messages that other agents send this
session, and sends Claude's answers to them (*Messages from other agents*,
below).

**Setup.**

1. On the dashboard's **Telegram** screen, add a rule for the chat and pick
   **A Claude Code session** as its destination. Choose the **tool set**
   (MCP profile) whose session receives: only a session connected with an
   access key for that tool set gets the messages. The channel name
   (default `claude-code`) is what a session listens on; one name per
   computer or project is a good fit. Each tool set has its own names: a
   session of another tool set opening the same name neither receives this
   rule's messages nor displaces the session that does.
2. Give the profile the plugin uses a send permission for that chat (§5).
   The same grant is what lets the session *receive* from the chat: a
   session never sees messages from a chat it could not answer.
3. Create an access key for a `telegram: true` profile, then write the
   plugin's settings into `~/.claude/channels/palaia/.env`:

   ```text
   PALAIA_HUB_URL=https://palaia.example.org/mcp/default/
   PALAIA_TOKEN=<the access key>
   PALAIA_CHANNEL=laptop
   ```

   The hub address and its credentials come from one place: with
   `PALAIA_HUB_URL` set in the environment, the address, key and sign-in
   settings in the file are not used, so a key is never sent to a hub it
   was not saved for; a key in the environment without an address there is
   refused. `PALAIA_CHANNEL` may come from either, the environment winning.
   Instead of a key, the plugin can sign in with the same variables as the
   desktop bundle (`PALAIA_OAUTH`, `PALAIA_ISSUER`, `PALAIA_PROFILE`).
4. Install the plugin (it needs Node.js 18 or later) from palaia's plugin
   marketplace, then start Claude Code with it as a channel:

   ```text
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Channels that are not on Anthropic's allowlist load only with this flag,
   only in an interactive session, and Claude Code asks once to confirm.

**For an organisation: allow the plugin instead of the flag.** On claude.ai
Team and Enterprise plans, and for Console organisations that deploy managed
settings, an admin can put `palaia-channel` on the organisation's own channel
allowlist ("Restrict which channel plugins can run",
code.claude.com/docs/en/channels). Both keys go into Claude Code's
[managed settings](https://code.claude.com/docs/en/settings), which members
cannot override:

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

- `channelsEnabled` must be `true` for any channel to deliver; on Team and
  Enterprise an Owner can also switch it on under **Organization settings ›
  Claude Code › Channels**.
- `allowedChannelPlugins` *replaces* Anthropic's list. Add the official
  plugins your members already use (for example
  `{ "marketplace": "claude-plugins-official", "plugin": "telegram" }`), or
  they stop registering.
- `marketplace` is the name in the repository's
  `.claude-plugin/marketplace.json` (`palaia`), which is the name the plugin
  is installed under.

Members then start the session without the development flag:

```text
claude --channels plugin:palaia-channel@palaia
```

A plugin that is not on the list still starts, but its channel does not
register, and Claude Code says so at startup. Anthropic documents this
list for Team, Enterprise and Console admins; on Pro, Max and Ultra plans,
use the development flag.

The dashboard's rule editor then says *Listening now on &lt;computer&gt;,
through the tool set &lt;name&gt;* while the session runs, and *No session is
listening on this name right now* when it does not.

**Only the session started as a channel listens.** An installed plugin
also runs as an ordinary MCP server in Claude Code sessions started
without the channel flag. There it offers its tools but does not open the
channel, so it never takes the name from the session that listens. It tells
from the command line that started it (`--channels plugin:palaia-channel@…`
or `--dangerously-load-development-channels plugin:palaia-channel@…`), since
Claude Code does not tell a channel server whether it registered it.

A session counts as listening from its first request for messages, not
from the moment it opened the channel: a plugin that opened the channel and
exited at once never shows as listening, and nothing is handed to it.

**What happens on a restart, and with a second session.** Each start of the
plugin opens a fresh listener on the channel name. A session that has
stopped listening — it exited, or the computer slept — is replaced by the
next one that opens the name, so a restarted session gets its messages back
on its own. While a session of the same tool set *is* listening, a second
one on the same name does not take over: Claude Code may have started that
second plugin without registering it as a channel (for example when the
organisation's allowlist lacks it), and the plugin cannot tell. The second
session waits and takes over once the first ends; Claude sees a short note
from palaia about it in that session, and when you ask it to, it calls the
plugin's `take_over_channel` tool to take the name over at once. The
session that was replaced then receives nothing more until it is asked to
take the name back. When the hub restarts, the plugin reconnects on its own
and the same session keeps the name. The session directory records which
tool set opened a channel session and under which name, so after a restart
no other tool set can take the session over, and `telegram_channel_close`
cannot sign out a session that is not a channel.

**What it deliberately does not do.**

- **No store.** Delivery is live. A message that arrives while no session
  listens on the name is not kept: the dashboard's list of recent messages
  shows it as not delivered, with the reason, and the hub logs a warning.
  Use an `inbox` or `messenger` route for a chat where nothing may be lost.
  A message waiting between two of the plugin's calls is handed over only
  if the tool set may still answer in its chat.
- **No permission relay without named senders.** A rule open to everyone
  in its chat cannot vouch for *who* wrote, so a session that only such
  rules reach keeps its tool approvals in the terminal.
- **Text only.** Attachments arrive as references, as everywhere in this
  connector (§10).
- **Not with `claude -p`** or the Agent SDK: Claude Code ignores channels
  there.

**Approve tool use from Telegram.** When a `session` rule pointing at the
channel names its senders (§4, *Only these people*), the plugin offers
Claude Code its permission relay (`claude/channel/permission`,
code.claude.com/docs/en/channels-reference): when Claude wants to run a
tool that needs your approval, the hub also sends the prompt
(`telegram_channel_prompt`) to the chats people on that list wrote from in
this session (the last five), with the tool, Claude's description and a
preview of its input, and a short code:

```text
Claude wants to use Bash: Deploy the site

{"command": "make deploy"}

Reply "yes abcde" to allow it or "no abcde" to deny it.
```

The terminal dialog stays open; whichever answer comes first counts. Only
an answer from someone on the list counts: the hub marks each message from
a named sender, and the plugin ignores the same words from anyone else
(another rule open to everyone may reach the same channel). It counts once,
for a prompt that is still open (at most an hour), from a chat the prompt
went to, and only when written after the prompt there; a second answer, an
old message with the same code or an answer from another chat changes
nothing. The hub checks the rules each time it sends a prompt: a person
taken off the list, or a rule moved to another channel, gets no more
prompts, and a session another one took the channel from sends none. The
plugin asks the hub when Claude Code starts it (`telegram_channel_info`),
so a list added later takes effect with the next session. Until someone on the list
has written in the session, prompts stay in the terminal only. Anyone you
put on the list can approve or deny tool use in your session: name only
people you would hand your keyboard to.

**Messages from other agents (messenger).** A listening session is a
session like any other in palaia's session directory, so other agents can
send it [messenger](messenger.md) messages: they find it by its capability
`telegram-channel:<name>` and write to its handle. When the tool set has the
messenger on, the plugin pushes such a message into the session the moment
it arrives, as a `<channel kind="messenger">` event with `envelope_id`,
`from`, `message_type` and `thread` (the first message of the
conversation), and Claude answers it with the plugin's `answer_message`
tool, which sends a messenger reply to its sender in the same thread.
Telegram messages carry `kind="telegram"`. The messenger's own rules apply
unchanged: a message is at most 4096 bytes, and it counts as delivered when
the plugin collects it. It counts as handled (acknowledged) only once Claude
acts on it: answering it with `answer_message` does that, and for a message
that needs no answer Claude calls the plugin's `acknowledge_message`. The
plugin cannot do it on its own when it pushes the message: Claude Code does
not confirm a channel event, and where it did not register the plugin as a
channel (for example an organisation allowlist without it) it drops the
event silently (code.claude.com/docs/en/channels-reference). The sender
therefore sees a message as delivered, not handled, until Claude has
acted on it, also when the session ends first (issue #1125). A message the
plugin collected but could not push (the connection broke) comes again and
is pushed once. A message
sent to a session that never listens stays in the messenger, unread, until
it expires. Without the messenger on the tool set, the channel carries
Telegram messages only, and the messenger leaves the session's messages
alone.

**Tool sets with semantic tool routing.** A tool set that offers its
tools through `find_tool` and `invoke_tool` only (SPEC-305) works too: the
plugin sees that when it connects and calls the channel and Telegram tools
through `invoke_tool`.

**A lost answer is not a second message.** If the connection to the hub
breaks after a `reply` reached it, the plugin does not send it again — the
message may already be in the chat — and tells Claude that the outcome is
unknown, so it can check before it repeats anything. The desktop bundle's
proxy behaves the same way for every tool call.

Treat a chat routed to a session like a terminal: whoever can write in that
chat can ask the session to act. Route only chats where every member is
someone you would hand your keyboard to.
