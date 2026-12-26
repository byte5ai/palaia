---
title: Let your AI manage palaia
description: Allow one AI app to change palaia's settings and start its actions — install an update, run a backup, connect a tool — by asking it in plain words.
---

palaia connects your AI apps to your memory and your tools. It can also let
one of those apps manage palaia itself: you tell Claude "install the palaia
update" or "switch palaia to test versions", and it does, through the same
connection it already uses.

This is off for every app until you turn it on for that app.

## What an allowed app can do

Nearly everything the dashboard can change or start (what stays with you
is listed [below](#only-you-in-the-dashboard)):

- **Status and updates** — how palaia is doing, check for an update,
  install it, choose between releases only and test versions too. Installing
  works where the dashboard has the **Update now** button. Where it has none,
  the app hands you the one command that installs the update instead, the
  same one Settings › Updates shows (see
  [Later: updating](/install/#later-updating)).
- **Settings** — read and change every setting under **Settings › Access &
  sign-in**, **Settings › Network route** and **Settings › Updates**, and
  restart palaia.
- **Backups** — list backup destinations, run one now, and set up, run or
  stop **Copy notes to Git** for a memory.
- **Memories** — create one, close a temporary one, copy notes into a
  lasting one, decide on review proposals, import notes, set up, run and
  undo tidying up.
- **Connections** — list connected apps, create an access key, revoke one,
  and allow or take back this very permission for another app.
- **Add-ons and tools** — install, update, change the settings of, switch on
  or off and remove add-ons, change tool sets, connect outside servers,
  store secrets, delete the data a removed add-on kept.
- **AI tools and model** — install an AI tool on your server, sign it in
  to your account (the app hands you the link and the code), sign it out,
  and choose which model files and tidies up your memories. See
  [AI tools on your server](/ai-tools/).
- **Agents and agent rules** — create [palaia agents](/palaia-agents/) and
  run them, and change the [rules](/agent-rules/) your coding agents get.
- **Messages, Telegram, automations and webhooks** — the same as their
  dashboard pages.

What the dashboard cannot do, an app cannot do either: there is no way to
reach the server's command line through palaia. A backup is restored on the
server, as [Back up & restore](/backup-restore/) describes.

## Only you, in the dashboard

Some things no app can do, not even one allowed to manage palaia. You do
them yourself in the dashboard:

- **The backup password** — setting, changing or replacing it.
- **Credentials** — typing a key, where it may be sent, who may use it, its
  rules, pausing and deleting it. An app can only prepare a credential and
  hand you the link to the form where you type the key (see
  [Credentials](/credentials/)).
- **Computers** — letting a computer use your credentials when it asks,
  and signing one out, under **Settings › Devices**.
- **Signing in to tools that ask for your account** — signing palaia in,
  entering a client you registered, and signing out, on the **Add-ons**
  page (see [Tools you sign in to](/marketplace/#tools-you-sign-in-to)).
  Removing such a tool or changing its address ends the sign-in, so that
  is yours too.
- **Answering a sign-in** — the page where you click **Allow** when an app
  connects with your palaia account.

## It says what happens before it happens

Some changes are hard to undo or interrupt palaia for a moment, for example:
installing an update, restarting, changing who can reach palaia, installing,
updating or removing an add-on or changing its settings, installing or
signing out an AI tool, switching to a paid API key, closing a memory,
importing notes, stopping a git copy, revoking a connection, deleting a tool
set, a secret, an automation or a webhook, removing a Telegram bot, rule or
sending permission, disconnecting an outside server, changing or deleting a
palaia agent, changing agent rules, creating an access key that may manage
palaia, or letting another app manage it. For these the app first gets a
plain description of what would happen — "Nothing was changed yet. This
would: …" — and is asked to check with you. Only when it calls again with
your agreement does palaia do it.

If a change would cut off the app's own connection — revoking its own key,
taking back its own permission, deleting the tool set it uses — the
description says so too. You can always undo it in the dashboard.

## Allow an app

Pick one of three places:

- **When an app signs in with your palaia account.** The page where you
  click **Allow** has a separate box, *Let this app manage palaia: updates,
  settings, backups, connections*. It is never ticked for you, even when the
  app asks for it.
- **When you create an access key** under **AI apps**, open **More
  options** and tick *Let … manage palaia*.
- **Later**, under **AI apps › Manage palaia**: every connected app is
  listed with its last request and **Allow** or **Take back**.

Allowing an app needs you signed in to the dashboard, in every mode (taking
the permission back does not): on a
palaia whose dashboard asks for no sign-in, turn it on under **Settings ›
Access & sign-in** first.

Only allow this for an app you trust like yourself. An app signed in with
your account receives the permission the next time it renews its sign-in,
within 15 minutes.

## See what it did

**Settings › Activity** lists every call: which app, which action, with
which values, and how it ended — done, asked first, or not done. Secrets
such as API keys are shown as `[hidden]`, and so are the extra headers and
environment settings of an outside server the app connects, in case a key
was put there; no action ever hands a stored secret back to an app. An app
is told to keep such keys in palaia's secret store instead.

## Take it back

Under **AI apps › Manage palaia**, click **Take back**. It applies to the
app's very next call. Revoking the app's access key, or signing the app
out, ends the permission as well.

## Things to know

- **Over the internet.** In Cloud and Public mode an app connects to palaia
  from wherever it runs. An app you allowed to manage palaia can do so from
  there too, so allow it only for apps whose account you protect well.
- **Backups need dashboard sign-in.** A backup holds every key palaia keeps.
  On a palaia whose dashboard asks for no sign-in, backup destinations are
  refused — to the dashboard and to apps alike. Turn on sign-in under
  **Settings › Access & sign-in** first.
- **Changing a memory or tool set reconnects apps.** Creating a memory or
  changing a tool set restarts that tool set, so apps connected to it,
  including the one that asked, reconnect right afterwards.
- **For the technically curious**, the permission is the scope
  `hub:admin`, and every call is also published as the event
  `admin.action`.
