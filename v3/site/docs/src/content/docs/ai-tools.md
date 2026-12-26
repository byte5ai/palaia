---
title: Use the AI tools on your palaia server
description: Let palaia tidy up your memory with Claude Code, Codex, Antigravity or Grok Build signed in on your server with your own plan, or with an API key.
---

palaia can file new notes and tidy up your memory in the background. For
that it needs a model. The best way is an AI tool you already pay for,
signed in **on your palaia server** with your own plan. An API key works
too, but you then pay the provider for every run.

You choose under **Settings › Model**. Without a model, palaia simply
doesn't tidy up; everything else works as before. Until you choose a model or
answer "Don't tidy up", the Overview reminds you, and its **Set up** button
opens **Set up tidying**: the model, then when to tidy up each memory, then
what happens now. When the chosen AI tool is signed out or gone, or the API
key reached its monthly limit, the Overview warns you, and **Fix** leads
back to the model.

## Which tools

| Tool | Sign-in | Notes |
|---|---|---|
| Claude Code (Anthropic) | your Claude plan | asks for 4 GB of memory on the server |
| Codex (OpenAI) | your ChatGPT plan | needs device sign-in turned on, see below |
| Antigravity (Google) | your Google account | sign-out happens inside Antigravity itself |
| Grok Build (xAI) | your Grok plan | needs a newer Linux (glibc 2.28 or later) |

All four run on Linux servers with Intel/AMD (x86-64) or ARM (arm64)
processors, a Raspberry Pi included.

## Install and sign in from the dashboard

Open **Settings › AI tools**. Each tool has one row:

- **Not installed**: *Install* runs the tool's official installer on your
  server. You see its output while it runs.
- **Not signed in**: *Sign in* opens a small terminal window that runs
  only the tool's own sign-in. The tool prints a link and often a code.
  palaia turns the link into a button and shows the code large with a copy
  button: open the link, sign in with your account, enter the code. With
  Claude Code and Antigravity the browser then shows a code you paste back
  into the terminal window.
  The window closes when the sign-in is done, after 15 minutes at the
  latest.
- **Signed in**: the row shows your plan. *Sign out* runs the tool's own
  sign-out.
- **Sign-in not checked**: palaia couldn't check the sign-in just now, for
  example because the check took too long. It may well be signed in.
  *Check again* asks once more; until that check works, you can't choose
  the tool as palaia's model.
- **Checking**: palaia makes sure the tool can be limited before it is
  offered (see below). This runs after the first sign-in and after each
  tool update, and takes up to 5 minutes.
- **Check didn't finish**: the check stopped without a result, after its
  5 minutes or at the tool's usage limit. palaia tries again after 10
  minutes; *Check again* on the row starts it at once.
- **Can't be used**: the tool did something it was told not to do in the
  check. palaia does not offer it.

**Codex:** before you sign in, turn on *device code sign-in* in the
security settings of your ChatGPT account, or the sign-in is refused.

**Grok Build:** palaia keeps its own Grok sign-in apart from the one you
may already use on the server, because Grok can only be limited that way.
Sign in once from the dashboard, even if you already use Grok there: in
the sign-in window choose *Sign in with Grok* (arrow keys, then Enter) and
open the link; the page may say Cursor. An AI app cannot sign in Grok Build
for you, because of that choice.

**From your AI app:** an app you allowed to [manage palaia](/manage-palaia/)
can do the same for you. Ask it to sign in Claude Code, for example: it
gives you the link and the code, and for Claude Code and Antigravity it
asks for the code the browser shows you afterwards. It never sees your password or the
tool's sign-in data.

If a [network route](/network-route/) sends a tool through a proxy or an exit
node, its row says whether palaia can block every other way online. A tool
whose route does not work is not started.

The rows appear only when palaia was installed with the installer
(`get.palaia.ai`) or the Raspberry Pi image. With Docker Compose, Synology
or an app store there is nothing to sign in to on the server; use an API
key there.

## What palaia never touches

- **Your sign-ins.** Each tool keeps its own sign-in where it always does.
  palaia never asks for, reads, copies or stores a password, token or
  session of these tools, and nothing of the sign-in window is saved or
  logged.
- **Your files and settings.** Each run starts the tool in an empty folder
  with every built-in ability switched off: no commands, no file access,
  no web, none of your own settings, plugins or other connections. The
  only thing it can use is your palaia memory, through a pass that works
  for that one run and only for filing and tidying up.
- **Anything a tool won't keep to.** Before a tool version is used for the
  first time, palaia asks it to run a command and write a file. If
  anything happens, that tool is not offered. This check costs one small
  request on your plan per tool version.

A small helper on the server does this. The installer sets it up (skip it
with `PALAIA_NO_AI_TOOLS=1`; later runs and updates remember that). It runs as the user who installed palaia, so
it finds the tools that user has already signed in to; when you install as
`root`, it runs as its own user without special rights. On a server palaia
[secured](/install/#a-new-server) it always runs as its own user: tools you
had installed under your account are installed again for it, and the
Overview and this page name the ones to sign in to again, since your own
sign-ins stay with your account. It has no network port; only palaia can
talk to it.

## What runs cost

- **With your plan:** nothing extra. But every run counts against the
  same usage limits as your own use of the tool. If a limit is reached,
  palaia stops cleanly and tries again later.
- **With an API key:** the provider bills every run. palaia shows the cost
  of the current month, counted from what the provider reports, and stops
  when the monthly limit you set is reached. Supported: Anthropic, OpenAI,
  Google Gemini, xAI, and any service that speaks OpenAI's API (a model
  running on your own computer included). The key goes into palaia's
  encrypted secret store and is never shown again. If palaia can't read
  what the key has spent, it makes no runs with it until it can, and
  **Settings › Model** says so.

## If something doesn't work

- **No rows under Settings › AI tools:** this palaia has no helper. Run
  the installer again with `PALAIA_NO_AI_TOOLS=0`, or use an API key.
- **The sign-in link doesn't work:** sign-in links are short-lived. Close
  the window and start *Sign in* again.
- **The sign-in window stopped with a message about too much output:** a
  sign-in that prints far more than any sign-in does is stopped. Start
  *Sign in* again.
- **"Can't be used":** update the tool (*Install* again) and *Check
  again*. If it stays, use another tool or an API key.
