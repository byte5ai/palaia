---
title: Automations
description: "When this happens, do that — small rules that react to what's going on in your memory, no typing required."
---

An automation is a plain "when this happens, then do that" rule, set up
from a form in the dashboard — nothing here requires writing code.

## The shape of a rule

Every automation has the same three parts:

1. **When** — something that happened: a note is created, changed or
   captured, palaia needs your review, palaia finishes sorting notes, a
   problem is found, an AI app connects for the first time since palaia
   started, or anything at all.
2. **Only when** — an optional narrowing condition, so the rule only fires
   for the cases you actually care about. It checks what happened, where
   it came from, the memory it happened in, or one detail of the event:
   "only for the memory `work`", say.
3. **Then** — what happens: **Send me a notification** (shown in the
   dashboard), **Save a note in a memory** (with the new notes
   palaia sorts), **Save a value in the scratchpad**, **Start one of my palaia agents**, **Send a message through
   palaia's messenger** (to an AI session, a Claude Code session too), or
   **Hand it to an outside agent (agent target)**, see
   [Agent targets](#agent-targets). To send every event to another system,
   use a [webhook](#webhooks).

What palaia does itself for a rule happens once per event. If palaia stops
right in the middle, it finishes the rule after the restart, without a
second message, notification, note or agent run.

Rules do not run in circles. A note a rule saves starts no other rule, and
a rule never starts a palaia agent because of something that agent did
itself. palaia sorts the notes that rules and agents save on its next regular
pass, usually within 15 minutes.

![The form for a new automation: a name, When a problem is found, an optional condition, Then send me a notification](./images/automations-editor.webp)

## A few to start from

The automations screen offers a handful of ready-made rules on an empty
list — "Notify me when palaia needs a review," for instance. Picking
one fills in the editor with it already built; nothing runs until you
review and save it yourself.

## Trying a rule before it's live

Every rule has a **Test it** button that runs it once, right now. The test
sends no real event data: a rule with a condition therefore usually shows
**Condition not met**, and does nothing. A rule without a
condition really runs its action — it sends the notification, saves the
note or sets the value — so check what the "then" part does before you
test it. Every time a rule fires, live or as a test, it's logged with the
outcome, so you can tell at a glance whether a rule you set up a while ago
is still doing anything.

When a rule fails, the list marks it **Failing** and says why, and palaia
sends you one notification. It does not repeat that with every further
failure. The mark goes away as soon as the rule works again.
[Webhooks](#webhooks) show it the same way.

## Agent targets

An agent target is an outside agent or service palaia can hand work to.
Set it up once under **Automations › Agent targets** with **Add agent
target**, then pick it in an automation's *Then* or in a
[Telegram rule](/telegram/#decide-where-messages-go). There are four kinds:

- **Claude routine**: a saved Claude Code routine, started through its API
  trigger. Every call starts a new session, and the routine's saved prompt
  has to say what to do with the text palaia sends.
- **Claude Managed Agent**: an agent you host with Claude Managed Agents.
  palaia keeps one session per automation or Telegram chat, and the
  agent's answer comes back into the Telegram chat.
- **ChatGPT workspace agent**: a ChatGPT workspace agent (Business or
  Enterprise), started through its API channel.
- **Web service**: any service that takes a web request, such as your own
  server, Zapier or n8n.

Tokens and keys go straight into palaia's secret store; palaia never shows
them again. What palaia passes on is marked as coming from outside, so the
agent treats it as information and not as your instructions. Because a
target decides where a stored key is sent, adding or changing one needs
dashboard sign-in (Settings › Access & sign-in).

Each target and each automation has a limit of calls per hour (20 unless
you change it). When a call fails, palaia tries again only where that
cannot start the agent twice: a Claude routine, or a message to a Managed
Agent, that may have arrived is not sent again. If palaia stops in the
middle of such a call from an automation, the automation's log shows the
delivery as **Unclear**, and palaia does not send it again after the
restart either. **Test it** sends a short
test message as a real call. The details for each kind are in the
[agent targets reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/targets.md).

## Webhooks

To have palaia tell another system what happens, open
**Automations › Webhooks** and choose **Add address**:

- **Address** — the full `https://` (or `http://`) address of your server
  that should receive the events.
- **Events** — optional. Leave it empty for all events, or list the ones
  you want, separated by commas, for example
  `memory.entry.created, doctor.finding`.

When you add the address, palaia shows its **signing key** once. Copy it
then: palaia can't show it again. For every matching event, palaia sends
a `POST` request with the event as JSON, signed with that key:

| Header | What it holds |
|---|---|
| `X-Palaia-Signature` | `sha256=` and the HMAC-SHA256 of the raw request body, keyed with the signing key |
| `X-Palaia-Event` | the event's name, for example `memory.entry.created` |
| `X-Palaia-Event-Id` | the event's ID, the same on every retry, so you can skip one you already handled |
| `X-Palaia-Delivery-Attempt` | `1` on the first try, counting up on each retry |

Your server should check the signature and answer with a `2xx` status. If
it doesn't answer or answers with an error, palaia tries again a few times
with growing pauses, up to five tries in all. Each address has a switch
to pause it, and you can delete it.

Some of the events you can pick, for an automation or a webhook:

| Event | When it happens |
|---|---|
| `memory.entry.created` | a note is created |
| `memory.entry.updated` | a note is changed |
| `memory.entry.deleted` | a note is deleted |
| `inbox.captured` | a note is captured |
| `curator.capture.needs_review` | palaia needs your review |
| `curator.run.finished` | palaia finishes sorting notes |
| `consolidation.run.finished` | palaia finishes tidying up a memory |
| `doctor.finding` | a problem is found |
| `client.connected` | an AI app connects for the first time since palaia started |

The full list, with what each event carries, is in the
[events reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
