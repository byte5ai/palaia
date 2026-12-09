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
A named definition stored in the hub (`agents/<name>` in config, editable in
the dashboard and over MCP):

| Field | Meaning |
|---|---|
| `name`, `purpose` | shown everywhere; the purpose opens its instructions |
| `instructions` | what it does, in plain language (its system prompt) |
| `model` | a SPEC-701 runner: an AI tool on the host or an API key provider |
| `tools` | the palaia tools it may use, as a gateway profile (SPEC-301): its memory (one vault or a folder in one), stash, add-ons (e.g. the managed browser, #784), `telegram_send`/`telegram_reply` limited to its chats, messenger |
| `triggers` | any of: `schedule` (cron-style, hub time zone), `event` (a SPEC-201 bus event with a SPEC-307 condition), `message` (a Telegram chat or messenger handle routed to it), `manual` |
| `steps` | optional script steps before or instead of the model (below) |
| `reports_to` | where it may speak up on its own: a Telegram chat, the dashboard notification centre |
| `limits` | max run time, max runs per day, max model turns, monthly budget for API-key models |
| `enabled` | on/off |

## One run
1. A trigger fires (schedule, event, an incoming message, a click, an MCP
   call). Runs of one agent never overlap; a trigger during a run queues
   once (later ones collapse into it).
2. Optional **script steps** run first: deterministic work such as
   fetching a page, calling an API or parsing a feed. They run in a
   sandboxed add-on container through the add-on supervisor (ADR-008: no
   host paths, no privileges, memory/pid limits, own volume), never on the
   host itself, and reach palaia only through MCP with the agent's token.
   Their output is handed to the model step as input.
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
A Telegram routing rule gets a new destination kind `agent` (docs/telegram.md
§4): messages in that chat start a run with the message as input, and the
agent answers with `telegram_reply`. One bot can serve several agents in
different chats; a group chat names the agent with `@<name>` when more than
one is routed there.

## Set up over MCP
- Through SPEC-703's admin tools (`hub:admin`), with an agent family:
  `palaia_agent_list`, `palaia_agent_get`, `palaia_agent_create`,
  `palaia_agent_update`, `palaia_agent_delete` (confirm),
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
- [ ] e2e with a scripted fake model and a fake site: an agent created over
      MCP with a schedule fetches the site (script step), writes findings
      to its memory and sends one Telegram message (fake Bot API) — and a
      second run with no change sends none
- [ ] a Telegram message routed to an agent starts a run with the message
      as input; the reply goes to that chat only
- [ ] an agent's token cannot call admin tools, tools outside its profile,
      or send to a chat outside `reports_to` + the asking chat (test)
- [ ] runs of one agent never overlap; limits stop a run; the daily cap
      stops proactive messages
- [ ] script steps run only through the supervisor's sandbox posture
      (test against ADR-008's policy)
- [ ] `palaia_agent_create` without `confirm` returns the summary and
      creates nothing
- [ ] real smoke run behind an env flag with a real AI tool and the browser
      add-on, excluded from CI

## Non-goals (this SPEC)
Agents that change palaia's own settings; agents running other agents'
definitions; a visual workflow builder; channels other than Telegram and
the dashboard (more via spec change).
