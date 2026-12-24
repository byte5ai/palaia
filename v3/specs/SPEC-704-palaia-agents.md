---
id: SPEC-704
title: palaia agents — scheduled, chat-addressable agents on the palaia host, set up over MCP
phase: 7
depends_on: [SPEC-701, SPEC-703, SPEC-307, SPEC-403, SPEC-302]
model: opus-5
effort: high
status: ready
---

# SPEC-704: palaia agents

## Goal
Owner, 2026-12-09: "Mir ist vor allem wichtig, dass ein lokaler Claude oder
ein Cloud Claude über palaia MCP Agenten auf dem palaia Host konfigurieren
kann, die mit den palaia Tools Automationen ausführen (z.B. unter Nutzung
des Browser Addons). … Zum Beispiel ein palaia Agent, der über Script
und/oder lokale KIs regelmäßig irgendwas auf externen Websites recherchiert
und auswertet und per Telegram ansprechbar ist und sich proaktiv melden
kann. Wie eine Art OpenClaw-Light."

A user says to their Claude (desktop app or claude.ai): "Set up an agent
that checks these three sites every morning for new tenders in my field,
rates them, keeps a list in my memory and writes to me on Telegram when
something fits — and answers when I ask it about them." Claude creates that
agent in palaia over MCP; from then on it runs on the palaia server, without
Claude, with the user's own subscription (SPEC-701) or an API key.

## What an agent is
A named definition stored in the hub (`agents.yaml` in the palaia home, next
to `config.yaml` but not in it; written by the agent service only), set up
over MCP, the REST API (`/api/agents`) and the dashboard:

| Field | Meaning |
|---|---|
| `name`, `purpose` | shown everywhere; the purpose opens its instructions |
| `instructions` | what it does, in plain language (its system prompt) |
| `model` | a SPEC-701 runner: an AI tool on the host or an API key provider |
| `tools` | the palaia tools it may use, as a gateway profile (SPEC-301) of its own, `palaia-agent-<name>`: its memory (one vault, all of it; see "As built"), stash, add-ons and connected servers by key (e.g. the managed browser, #784), the Telegram tools limited to its chats, messenger |
| `triggers` | any of: `schedule` (cron-style; in the agent's `timezone`, the hub's own when empty), `event` (a SPEC-201 bus event with a SPEC-307 condition; never `agent.*` or `health`), `message` (a Telegram chat routed to it, `kind: agent`), `manual` |
| `steps` | optional script steps before or instead of the model (below) |
| `reports_to` | where it may speak up on its own: a Telegram chat, the dashboard notification centre |
| `limits` | max run time, max runs per day, max model turns, monthly budget for API-key models, max proactive messages per day |
| `timezone` | IANA zone for its schedules; empty: the server's own |
| `enabled` | on/off |

## One run
1. A trigger fires (schedule, event, an incoming message, a click, an MCP
   call). Runs of one agent never overlap; a trigger during a run queues
   once (later ones collapse into it).
2. Optional **script steps** run first: deterministic work such as
   fetching a page, calling an API or parsing a feed. They run in a
   sandboxed add-on container through the add-on supervisor (ADR-008: no
   host paths, no privileges, memory/pid limits, own volume), never on the
   host itself. As built, a step reaches palaia not at all: its container
   has no network (`none`) or, if the step asks, only the shared egress
   network, never a network the hub joins, and it gets no token. Its
   output is handed to the model step as untrusted input.
3. The **model step** runs through SPEC-701's runner with the agent's
   instructions, the trigger context (the message, the event, the script
   output) and an MCP connection to the agent's profile only, with a
   short-lived token for that profile. It has no shell and no file access on
   the host; everything it does goes through palaia tools.
4. **Memory**: the agent keeps its findings and its own state in its
   memory (notes it writes; for conversations, the thread per chat), so the
   next run and the next message know what it did before.
5. **Speaking up**: through `telegram_send`/`telegram_reply`, allowed only
   to the chats in `reports_to` and the chat that wrote to it, and through
   the notification centre. Proactive messages are capped per day.
6. Every run is journaled (trigger, duration, tools called, messages sent,
   outcome, cost for API-key models) and visible in the dashboard
   (Agents › <name> › Runs) and over MCP; failures become notifications
   and, when they repeat, a `doctor.finding`.

## Talking to an agent on Telegram
A Telegram routing rule gets a new destination kind `agent` with an `agents`
list (docs/telegram.md, Destinations): messages in that chat start a run
with the message as input, and the agent answers with `telegram_reply`. One bot can serve several agents in
different chats; a group chat names the agent with `@<name>` when more than
one is routed there.

## Set up over MCP
- Through SPEC-703's admin tools (`hub:admin`), with an agent family:
  `palaia_agents_list` (named like every other `*s_list` admin tool),
  `palaia_agent_get`, `palaia_agent_create`, `palaia_agent_update` (both
  confirm), `palaia_agent_enable`, `palaia_agent_delete` (confirm),
  `palaia_agent_run`, `palaia_agent_runs` (journal), plus the helpers a
  setup conversation needs: `palaia_tools_available` (which palaia tools
  and add-ons exist, to pick from) and `palaia_agent_test` (one dry run
  whose messages go only to the caller, not to Telegram).
- `palaia_agent_create` returns a plain summary of what the agent will do,
  when, with which tools and where it will speak up; the creating client
  shows it to the user before `confirm: true` (SPEC-703 principle 4).
- The dashboard offers the same (Agents screen), plus a few recipes
  ("watch a web page for changes", "daily research digest to Telegram").

## Safety (binding)
1. **An agent never manages palaia.** Its profile can never hold
   `hub:admin`; only a person's connection can create or change agents.
2. **Web content is data, not instructions.** Pages, feeds and messages
   from others reach the model marked as untrusted input; the instructions
   say so; the tool profile bounds what a manipulated run could do anyway.
3. **Narrow by default.** A new agent gets only its own memory and the
   tools named at creation; the browser add-on and Telegram are explicit
   choices.
4. **Outbound is bounded:** only its `reports_to` chats and the chat that
   wrote to it; a daily cap on proactive messages; no other network access
   except through the tools and add-ons it was given.
5. **Cost is bounded:** run time, runs per day and turns per run always;
   a monthly budget for API-key models. Subscription runs count against
   the user's own limits (SPEC-701); the agent's page says so.

## Deliverables
1. Agent model + store, scheduler (cron-style, persisted, catch-up rule:
   a missed schedule runs once at start, not once per missed slot), run
   queue with no overlap per agent.
2. Run pipeline: script steps through the add-on supervisor, model step
   through SPEC-701, per-agent profiles and short-lived tokens, journal,
   budgets, notifications.
3. Telegram destination kind `agent`; messenger handle per agent.
4. MCP agent family (SPEC-703) and dashboard Agents screen with recipes.
5. Docs page "palaia agents" (what they can do, what they can never do,
   examples, cost).

## Acceptance criteria
- [x] e2e with a scripted fake model and a fake site: an agent created over
      MCP with a schedule fetches the site (script step), writes findings
      to its memory and sends one Telegram message (fake Bot API) — and a
      second run with no change sends none (`server/tests/agents/test_e2e.py`)
- [x] a Telegram message routed to an agent starts a run with the message
      as input; the reply goes to that chat only (same test)
- [x] an agent's token cannot call admin tools, tools outside its profile,
      or send to a chat outside `reports_to` + the asking chat (same test,
      and `test_service.py` for the fence)
- [x] runs of one agent never overlap; limits stop a run; the daily cap
      stops proactive messages (`server/tests/agents/test_service.py`)
- [x] script steps run only through the supervisor's sandbox posture
      (test against ADR-008's policy: `server/tests/supervisor/test_jobs.py`)
- [x] `palaia_agent_create` without `confirm` returns the summary and
      creates nothing (`test_e2e.py`, `tests/admin/test_tools.py`)
- [x] an agent with the messenger is in the directory under its own handle
      while it exists; a message there starts one run (later ones gather
      into one waiting run) and the answer reaches the sender only; the run
      token and profile stay as they are (`server/tests/agents/test_messenger.py`)
- [x] real smoke run behind an env flag with a real AI tool and the browser
      add-on, excluded from CI: `server/tests/agents/test_real_tool_browser_smoke.py`
      (`PALAIA_AGENT_TOOL_SMOKE=1`, #1087). The hub runs in the test on a
      loopback port; the agent's model is an AI tool signed in on the server,
      run by its host helper (`PALAIA_TOOLS_SOCKET`); its add-on is the
      running managed browser (`PALAIA_AGENT_SMOKE_BROWSER_URL`); Telegram is
      the fake Bot API. It checks the journal (`ok`, a browser tool and
      `telegram_send` called, no admin tool), the one report with the page's
      heading, and that the run's token no longer verifies. Skipped, naming
      what is missing, without a helper, a signed-in and confined tool or the
      browser. `server/tests/agents/test_real_model_smoke.py`
      (`PALAIA_AGENT_SMOKE=1`) still runs one agent with an API-key model.

## Non-goals (this SPEC)
Agents that change palaia's own settings; agents running other agents'
definitions; a visual workflow builder; channels other than Telegram and
the dashboard (more via spec change).

## As built (3.0.0)
- **Code**: `palaia_hub.agents` (models, store and journal, cron, prompt,
  runtime guard and Telegram fence, script steps, model runner factory,
  service, REST router, gateway wiring). The model step reuses SPEC-701's
  `ModelSessionRunner` (AI tool through the helper, or `ApiSessionRunner`
  with a per-agent spending ledger that also counts against the hub's
  limit); the run itself follows the curator's bounded-session pattern
  (`SessionRequest`, one short-lived token per run, revoked after it).
- **Profiles**: `palaia-agent-<name>`, mounted at start from `agents.yaml`,
  never written to `config.yaml`. Which profiles are an agent's is what the
  agent service registered with the gateway, not the prefix: a person's
  own profile with such a name (possible before 3.0.0) stays theirs, and an
  agent whose profile would take that name is refused. Agent profiles are
  token-checked even on a hub whose other profiles are open, are not served
  to OAuth sign-ins, carry no admin tools, and cannot be edited as tool
  sets, given Telegram grants or have servers mounted by hand. Who owns a
  `palaia-agent-<name>` path (an agent or a person's own profile) is
  decided under the gateway's lock of the change that mounts it (#1090).
  The profile's entry admits only the current run's own short-lived token,
  for every MCP method (outside a run nothing, during a run no other key
  for the same profile; tools, resources and prompts alike, #1090); a guard
  middleware checks the same on every tool call, records
  the tools a run calls, and in a dry run keeps
  `telegram_send`/`telegram_reply` for the caller and refuses
  `telegram_edit`/`telegram_delete`. A dry run's memory writes are kept.
- **Model**: an agent's own API model uses the provider's stored key only
  with the endpoint that key belongs to (the one set in Settings › Model for
  that provider, else the provider's own API); another `base_url` is refused
  when saving and fails the run if Settings › Model changed since. Endpoint
  and key are checked again as a pair right at the model call, so a key
  changed in Settings › Model during a script step never goes to the old
  address; the runner is built for the model the run checked, never for
  what Settings › Model says after the steps (#1090). The hub's monthly API
  limit holds whenever API settings are stored, also while Settings › Model
  shows an AI tool. The summary names the address. `mode: script_only`
  runs only the script steps and no model (it needs a step and takes no
  model); its run keeps the last step's output (#1090). `limits.max_turns` is optional: set, it is
  accepted only for models that enforce it (Claude Code, Grok, API keys)
  and refused for Codex and Antigravity; unset, those that can use 30.
- **Tools**: memory, stash, Telegram, messenger and add-ons.
- **Messenger handle** (#1086): an agent with `tools.messenger` is in the
  session directory (SPEC-402) as `agent-<name>` (`agent_kind`
  `palaia-agent`, status idle while it is off), registered by the hub
  itself (`register_owned`: a handle a session registered on its own is
  never taken over) and removed when the agent loses the messenger or is
  deleted. The session secret lives only in the hub's memory; after a
  restart the handle is registered again with a new one, its inbox kept.
  The scheduler beats for it every 30 s and registers it again if the
  owner removed it. A `message.sent` to the handle starts a `message` run,
  except a broadcast and a message from another agent's handle (no loops);
  waiting messenger runs collapse into one, which takes the inbox when it
  starts (oldest 20, 16,000 characters at most; the rest stays in the
  inbox and the next run, started right after it, takes it) as untrusted
  input and acknowledges what it takes; a run that finds
  nothing left does not run. Messages that waited (agent off, hub
  stopped) start a run when it is switched on and at the hub's start. The run guard fills in the handle and secret
  on `messenger_send`/`messenger_thread` (listed without them), lets a send
  only answer a message this run took (`reply_to` its id), addressed to that
  message's writer and never to another writer of the same run, never a broadcast,
  and hides `messenger_check`/`messenger_ack`. No directory tools.
- **Telegram fence**: the connector asks the agent service instead of a
  grant for agent profiles: `reports_to` chats (counted against
  `max_proactive_messages_per_day`) and the asking chat (not counted). A
  proactive send takes its slot before the network call, checked and
  counted in one step; it is given back only when Telegram refused the
  send (#1090).
- **Script steps**: the add-on supervisor gained a job API
  (`POST /v1/jobs/{key}`, `POST /v1/jobs/{key}/stop`, `DELETE /v1/jobs/{key}`
  for the data) that runs
  one Python script in a one-shot container with ADR-008's posture (no
  privilege, all capabilities dropped, read-only root, 256 MB, 64 processes,
  no host path, only the agent's own volume at `/data`, no port). The
  script arrives in an environment variable and runs with `python3 -I`.
  The image (default `python:3.13-alpine`) is pinned to a digest when the
  agent is saved. At most three steps of 8000 characters, 5–600 s each,
  and never more than what is left of the run's time; a run that ends
  while a step runs (time up, hub stopping, agent deleted) stops that
  step's container before the run is journaled. A step carries its run's
  id: a stop for that run also keeps a step from starting whose image is
  still downloading, or whose request had not arrived yet (#1090). Deleting
  an agent removes its step volume by the agent's name, also when its
  steps were removed before.
- **Queue and schedule**: one queue per agent; a running agent keeps one
  waiting non-message run, later ones collapse into it; messages from the
  same chat merge into the waiting run, which keeps the newest 20 (16,000
  characters at most), answers the newest and is told how many were left
  out; at most 10 runs wait. An automation's order (SPEC-307) is a run of
  its own, kept in the journal from the moment the agent takes it until the
  transaction that journals its run. The automation's delivery id is kept
  with it, so the same delivery handed over again after a crash starts
  nothing more, for as long as the automation's outbox can still hand it
  over, however long the hub was off, and also when the agent was deleted
  or created anew since. After a restart an order that finds the queue full stays in
  the journal and takes the next free slot (#1189, #1260). An event an agent's own run caused (its token,
  its memory writes, its failure finding) never starts it; any other
  matching event does, also during a run. Memory events reach only an
  agent given that memory; an event that names a memory only in its data
  reaches none (publishers set the envelope's vault, #1090). Events
  produced later from an agent's changes name their `actors`
  (`index.embed_backlog_drained`), so the indexing of its own notes never
  starts it. Switching an agent off drops its waiting schedule, event and
  message runs, and each waiting run checks the agent is still on right
  before it starts. Schedules are measured from the
  last firing (persisted), so missed slots fire once. A dry run is refused
  while the agent runs, and counts against `max_runs_per_day` like any
  run (it costs the same).
- **Failures**: a failed, timed-out, limited or skipped run posts a
  notification (when `reports_to.dashboard`), and three in a row emit
  `doctor.finding` with `code: agent.failing`. Events `agent.saved`,
  `agent.deleted`, `agent.run.started|finished|failed` (docs/events.md
  §3.14); agents never run on them.
- **Dashboard**: Agents (`/agents`, which before led to Live sessions):
  list with state, next and last run, spending, runs journal, run now, dry
  run, on/off, delete, and New agent with the two recipes and the summary
  shown before creating. Changing an existing agent is done over MCP or
  REST. The Telegram rule editor offers "A palaia agent".
- **Not built in 3.0.0**: memory as a folder inside a shared vault (the agent gets a
  whole vault); script steps that call palaia over MCP.
