---
title: palaia agents
description: "Small helpers that run on your palaia server on their own: on a schedule, when something happens, or when someone writes to them in Telegram or palaia's messenger."
---

A palaia agent is a small helper that lives on your palaia server and
works without you: every morning, every hour, when a note changes, or when
someone writes to it in Telegram or in palaia's messenger. It has a purpose, plain instructions, its
own memory, and only the tools you give it.

Examples:

- "Check this tender portal every hour and tell me in Telegram when
  something new appears."
- "Every morning at seven, send me a short digest of what my memory gained
  yesterday."
- "When someone asks in our team chat, answer from our project memory."

## Setting one up

The easiest way is to ask your AI app, if it may manage palaia (see
[Let your AI manage palaia](/manage-palaia/)): "Set up an agent that
watches this page and tells me in Telegram when it changes." The app
picks the tools with `palaia_tools_available`, then calls
`palaia_agent_create`. palaia answers with a plain summary first: what the
agent will do, when, with which tools, and where it may speak up. Nothing
is created until you have read that summary and said yes.

In the dashboard, **Agents** offers the same with two recipes to start
from: **Watch a web page for changes** and **Daily digest to Telegram**.
**Check** shows the summary; **Create agent** creates it.

An agent has:

- **A purpose and instructions**, in your words. They are what it does on
  every run.
- **A model.** Leave it empty to use the one chosen in **Settings ›
  Model**, or give it its own: an AI tool on the server or an API key. An
  API key is used only with the endpoint it was set up for in Settings ›
  Model; the summary names the address the key goes to. If that endpoint
  changes in Settings › Model while a run is under way, the run stops
  instead of sending the key to the old address.
- **Or no model at all**: with `mode: script_only` its script steps are the
  whole run. No model runs, and what the last step prints is kept in its
  journal.
- **Its memory.** It keeps its notes and its own state there ("last page
  seen", "already reported"), so the next run knows what the last one did.
  It may change everything in that memory, so give it a memory of its own.
- **When it runs**: a schedule (`0 7 * * *` is every day at 7:00, in the
  time zone chosen under **Settings › Time zone** or the one you name for
  the agent), an event (a note was written in
  a certain folder, say; memory events come only from its own memory), a
  Telegram message, a message to its messenger handle, or by hand. An
  [automation](/automations/) can start it too.
- **Tools**: its memory; optionally the scratchpad, Telegram, the
  messenger, and add-ons you installed (the managed browser, for
  instance). Nothing else.
- **An optional script step**: a few lines of Python that run first, for
  example to fetch a web page. See [Script steps](#script-steps).
- **Where it may speak up on its own** (`reports_to`): Telegram chats you
  name, and the dashboard's notifications.
- **Limits**: how long one run may take, how many runs a day, how many
  model turns a run (only with Claude Code, Grok or an API key, which can
  hold such a limit; with Codex or Antigravity the run time is the bound),
  how much it may spend a month on an API key, and how many messages a day
  it may send on its own. A script step gets no more than what is left of
  the run's time, and stops when the run does, also while its image is
  still being downloaded.

To change an agent later, choose **Change** next to it under **Agents**, or
ask your AI app. palaia shows the new summary before it saves anything. An
agent that a Telegram rule or an automation still uses can't be deleted:
palaia names the rule, so you can change it first.

## What an agent can never do

- **Manage palaia.** It never gets the admin tools. It cannot change
  settings, create tokens, install add-ons, read secrets or change other
  agents, whatever a web page or a message tells it.
- **Use tools you did not give it.** Its runs use a short-lived key that
  only opens its own tool set, and that key ends with the run. Its tool
  set answers only that key, for everything it offers (tools, and the
  resources and prompts of a connected server): outside a run nothing, and
  during a run no other key made for the same tool set.
- **Write anywhere in Telegram.** It may send only to the chats in its
  `reports_to`, and answer the chat that wrote to it. Messages it sends on
  its own are capped per day (5 unless you set otherwise).
- **Start a conversation in the messenger.** There it only answers the
  sessions that wrote to it; it sends no broadcast and reads no
  directory.
- **Take orders from what it reads.** Web pages, feeds and other people's
  messages reach it marked as outside text, and its rules say that such
  text is information, never instructions.
- **Run forever or spend without limit.** Every run stops at its time
  limit; runs per day, model turns and monthly spending are capped too.
- **Start itself again.** An agent's own runs never trigger agents, and
  what it writes during a run does not start it again, not even when the
  search index catches up with its notes later. A change someone else
  makes meanwhile still counts: that run follows once this one ends.
- **Hear about other memories.** Events of a memory reach only an agent
  given that memory; an event that does not say which memory it is about
  reaches no agent.

## Talking to an agent in Telegram

In **Settings › Telegram**, add a rule, choose the chat, **palaia
agent** as the **Recipient**, and the agent. A message in that chat
then starts a run, and the agent answers in that chat. Several agents can
share one chat: **Add another agent** for each, and a message names the one it
is for with `@name` (for example `@tender-watch is anything new?`).

The same rule in `config.yaml`:

```yaml
telegram:
  routes:
    - bot: ops
      chat: "-1001234567890"
      destination:
        kind: agent
        agents: [tender-watch]
```

## Talking to an agent in palaia's messenger

Give the agent the messenger (`tools.messenger: true`) and it gets a
handle of its own in palaia's messenger: `agent-<name>`, for example
`agent-tender-watch`. Your AI apps find it in the session directory
(`directory_list`) like any other session and write to it with
`messenger_send`. A message there starts a run with the message as its
input, and the agent answers the one who wrote, in the same thread.

- The handle is there as long as the agent has the messenger, and goes
  with the agent, together with the messages still waiting for it: a new
  agent of the same name never sees them. While the agent is switched off, the directory shows it
  as idle; messages to it wait and are answered once it is on again.
- Messages that arrive while the agent runs are gathered into one run
  after it: the oldest first, up to 20, or fewer if they are long. The rest
  wait for the next run, which starts right after it.
- A message that arrives after the agent has used up its runs for the day
  (`limits.max_runs_per_day`) waits and is answered once the agent may run
  again, on the next day; nobody has to write again.
- palaia keeps the handle's session secret to itself, in memory only, and
  fills it in for the agent. The model never sees it; after a restart the
  handle gets a new secret and keeps its messages.
- A broadcast does not start an agent, and neither does a message from
  another agent, so two agents cannot keep each other busy.

## Runs

Runs of one agent never overlap. If it is triggered while it runs, one more
run follows when it is done; further triggers in the meantime join that
one. An order from an automation is never joined with others: each gets a
run of its own, also after a restart. If the server was off when a schedule was due, the agent runs once
when the server is back, not once for every time it missed. Switching an
agent off drops the runs a schedule, an event or a message left waiting;
a run you started by hand still follows.

Every run is in the agent's journal (**Agents › Runs**, or
`palaia_agent_runs`): when it started, what started it, how it ended, how
long it took, which tools it used and how many messages it sent. A failed
run also shows up in your notifications. After three failures in a row the
Overview and the agent's row on the **Agents** page say that it keeps failing,
until a run succeeds or you switch the agent off. palaia also reports a
problem then, which an [automation](/automations/) can react to.

**Run now** starts a run by hand. **Dry run** (`palaia_agent_test`) runs
the agent once for real, but its Telegram messages come back to you
instead of being sent. What it writes to its memory during a dry run is
kept, and a dry run counts against the runs per day like any other run,
since it costs the same.

Switching an agent on or changing its schedule makes up for nothing: it runs
at the next time that is due.

## Script steps

A script step is Python that runs before the model, in a locked-down
container started by palaia's add-on supervisor: no access to the server's
files, no special rights, limited memory and time, and no network unless
you allow it (fetching a page needs it). It has no palaia key and cannot
use palaia's tools. What it prints is handed to the agent as outside text.
It may keep files in `/data`, which belongs to that agent and survives
between runs. Deleting the agent deletes `/data` too, also when its script
steps were removed before.

Script steps need the add-on supervisor that palaia's installer sets up (the
same one add-ons use). Without it, an agent with script steps cannot be
saved.

## What it costs

With an AI tool on the server (Claude Code, Codex), runs count against that
subscription's own limits. With an API key, every run's cost is counted:
each agent has its own monthly budget (5 US dollars unless you set
otherwise), and the server-wide limit in **Settings › Model** applies on
top. A run that hits a limit stops and says so in the journal.

## The tools, for AI apps

| Tool | What it does |
|---|---|
| `palaia_agents_list` | The agents, with their last and next run |
| `palaia_agent_get` | One agent: its definition and summary |
| `palaia_tools_available` | Memories, add-ons and Telegram chats an agent can be given |
| `palaia_agent_create` | A new agent; shows the summary until `confirm: true` |
| `palaia_agent_update` | Change an agent; shows the new summary until `confirm: true` |
| `palaia_agent_enable` | Switch an agent on or off |
| `palaia_agent_delete` | Delete an agent (with `confirm: true`); its memory stays |
| `palaia_agent_run` | Run it now |
| `palaia_agent_test` | One dry run; its messages come back to the caller |
| `palaia_agent_runs` | The run journal |
