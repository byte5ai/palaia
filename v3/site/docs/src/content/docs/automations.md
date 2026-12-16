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
   problem is found, an AI app connects for the first time, or anything
   at all.
2. **Only when** — an optional narrowing condition, so the rule only fires
   for the cases you actually care about. It checks what happened, where
   it came from, the memory it happened in, or one detail of the event:
   "only for the memory `work`", say.
3. **Then** — one of three actions: **Send me a notification** (shown in
   the dashboard), **Save a note in a memory**, or **Save a value in the
   scratchpad**. To send something to another system outside palaia, use
   a [webhook](#webhooks) instead.

<!-- screenshot: the automations editor, three cards (when / if / then)
     stacked in a rule -->

## A few to start from

The automations screen offers a handful of ready-made rules on an empty
list — "Notify me when palaia needs a review," for instance. Picking
one fills in the editor with it already built; nothing runs until you
review and save it yourself.

## Trying a rule before it's live

Every rule has a **Test it** button that runs it once, right now. The test
sends no real event data: a rule with a condition therefore usually shows
that its condition was not matched, and does nothing. A rule without a
condition really runs its action — it sends the notification, saves the
note or sets the value — so check what the "then" part does before you
test it. Every time a rule fires, live or as a test, it's logged with the
outcome, so you can tell at a glance whether a rule you set up a while ago
is still doing anything.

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
| `client.connected` | an AI app connects for the first time |

The full list, with what each event carries, is in the
[events reference](https://github.com/byte5ai/palaia/blob/main/v3/docs/events.md).
