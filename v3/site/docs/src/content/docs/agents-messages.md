---
title: Agents & messages
description: See which AI sessions are active right now, and let them hand work to each other through your memory.
---

Your memory isn't only a place things get saved — connected AI sessions can
also see each other and pass work along, with you able to watch, join in,
or shut any of it down at any point. This page covers both halves.

## Who's active right now

The dashboard's **AI apps › Live sessions** tab lists every AI session that
has checked in, with the columns **Session**, **Working on** (the task the
session reported), **App**, **Last seen** and **Status**. A session that's
gone quiet for a while shows as **Inactive** rather than left looking active
forever.

![Live sessions under AI apps: three sessions with what each is working on, and the messages between them below](./images/agents-sessions.webp)

## Letting sessions hand work to each other

A session can look for another active one that matches what it needs — "an
assistant already working on the release" rather than a name it was told in
advance — and send it a short message: a question, a status update, an
actual handoff of work. Long content never travels inside the message
itself; instead the message points at where the detail already lives in
your memory, so the receiving session reads the full thing from the one
place it's kept rather than from a copy that can drift out of date. A message
is kept for 24 hours (the sender can ask for up to seven days) and is then
deleted, read or not.

A Claude Code session started with palaia's channel plugin (see
[Telegram](/telegram/#talk-to-a-claude-code-session)) gets such a message
the moment it arrives, without checking for it, and Claude can answer it
right there.

You see this traffic on the same Live sessions tab under **Messages**, one
row per message (sender, recipient, subject), headline first and the full
text when you open the row — this is an administrator-only view; the sessions
themselves don't see each other's full history, only what was actually
addressed to them.

## What you can do about it

Three controls, always available from the same screen:

- **End conversation** (open a message first) — messages in that
  conversation that nobody has read yet are deleted and won't be delivered.
  It does not block the conversation: a message sent on it afterwards still
  goes through.
- **Remove** (the trash button) a session from the list. Its ID stops working: it can no longer
  check in or read what was sent to it. If it is still running, it can register
  again and then appears with a new ID. Removing takes no access away — to do that, revoke the app's access key or
  sign-in under **AI apps** (**Revoke access**).
- **Send a message** yourself, as the administrator, to one session (its ID
  from the list) or to every session (`*`) — the same short-form message a
  session would send, filled out through a form rather than typed as
  commands. A message to every session is refused if more than 20 would get
  it.

An app you allowed to [manage palaia](/manage-palaia/) can do these three
for you too. A version of the same view is also available from inside a chat
client that supports it: it shows the sessions and the message headlines, and
a session can send a message from it. Ending a conversation or removing a
session is not possible there; it leads you to the dashboard.
