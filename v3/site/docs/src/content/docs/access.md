---
title: Tool sets & access
description: How far your memory reaches, who can sign in, and what each connected tool is actually allowed to do.
---

Three separate questions live under this page, and it helps to keep them
separate: **where** your hub can be reached from, **who** can sign in to
manage it, and **what** each individual connected tool is allowed to do
once it's in.

## Where your hub can be reached from

Set during the first-run setup, and changeable later in the dashboard under
**Settings › Access & sign-in**:

- **Private** — only devices on your own network or VPN. Nothing outside
  them can reach it, full stop. This is the safe default, and the right
  choice if every AI tool you use also runs on your own machine or network.
- **Cloud** — AI apps can connect from the internet; the dashboard stays
  private. For tools that connect from a company's own service rather than
  from your device — a phone app, a web-based assistant — which need an
  address they can actually reach. Sign-in turns on the moment this does;
  there is no way to expose your memory to the internet without it.
- **Public** — like Cloud, plus the management dashboard itself is
  reachable from the internet, not just your memory's connection point. A
  stricter checklist runs before this is allowed, and it's the right choice
  for fewer situations than Cloud — most people who want to reach their
  memory from the internet don't also need the dashboard exposed.

Whichever you pick, [Connect your AI](/connect/) tells you, per tool,
exactly what's needed for that specific tool to reach you — some need
nothing more than Private, others need Cloud turned on.

## Who can sign in

The dashboard itself — the screen where you browse your memory, approve
proposals, add tools, and change any of this — has its own sign-in,
separate from anything an AI tool uses to connect. One person is set up as
the administrator during first-run setup, right in the browser. palaia
keeps exactly one such account: to change its password later, run
`palaia oauth set-password --username <name>` where the hub runs (in
Docker, put `docker exec -it palaia` in front), or connect a sign-in
provider (GitHub, or your company's OpenID Connect) instead — then that
provider's allow-list decides who may sign in.

## What each connected tool can do

Every AI tool you connect gets its own named connection — "Claude Code on
my laptop," "the office assistant" — rather than one shared password
everyone uses. Each one can be limited to exactly what it needs:

- Which memory or memories it can see, if you keep more than one.
- Whether it can only look things up, or also save and change things.

![The AI apps page: three connected apps with their status and last request, and the apps you can still connect below](./images/access-apps.webp)

This matters most when a tool sits somewhere less trusted than your own
laptop — a shared service, something you're trying out — where you'd
rather it could look things up but never write anything. Revoking one
connection takes effect immediately and doesn't touch any of the others.

## Tool sets

A tool set decides what an AI app sees: which memories, which
[add-ons](/marketplace/), and whether it gets the scratchpad and Telegram
tools. Every app connects through one. An app that chose none uses the
**default** tool set, which includes every memory; most setups only need
that one.

To make another, open **Settings › Advanced › Tool sets** and click **New
tool set**. Its address name becomes part of the app's address (`…/mcp/`
followed by the name) and cannot be changed later. In the tool set you
tick:

- **Memories this tool set can see** and **Add-ons this tool set can use**.
- **Include scratchpad tools**, for short shared values.
- **Include Telegram tools**, so apps on this tool set can send through
  your bots, but only in the chats [Telegram](/telegram/) allows this tool
  set.
- Under **Hide single tools**, any tool you want gone from the app's list.

Other screens hand things out by tool set too: when you install an add-on
(**Tool sets that get it**, shown once you have more than one tool set),
and when you choose who may use a [credential](/credentials/) (**Who may use it › AI app connections**).
Changing a tool set makes the apps connected to it reconnect.

## Apps that sign in with your account

Apps that connect from the internet, such as Claude and ChatGPT, sign in
with your palaia account instead of using a key. Once cloud access is on,
Claude Code can do the same, through palaia's cloud address (see
[Claude Code CLI](/connect/clients/claude-code-cli/)). Such a sign-in has
no key to revoke. Each app that signed in counts as connected on the
**AI apps** page. Its panel there says when it signed in or last asked for
something and offers **Sign out**. After that, the app can no longer renew its
sign-in and stops reading and saving once the current one runs out,
within 15 minutes by default.

An app stays signed in only if it asked for that when it first connected,
or named no sign-in methods at all. Claude, Claude Code, Codex and the
Claude Desktop extension stay signed in. An app that did not ask signs in
again each time its access runs out, after 15 minutes by default.

## If something looks wrong

A tool's connection status is checked independently by that tool and by
your hub, and the two checks don't always agree at the exact moment you
sign in — a tool can briefly report "not connected" right before it
actually connects successfully. [Troubleshooting & FAQ](/troubleshooting/)
covers this and the other rough edges worth knowing about up front.
