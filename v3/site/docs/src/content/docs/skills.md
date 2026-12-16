---
title: palaia's skill in your AI app
description: How each AI app gets palaia's skill, the short guide that makes it look things up and save what matters, and what you do in each.
---

Connecting an AI app gives it palaia's memory. palaia's **skill** teaches it
to use that memory on its own: look things up before it answers or decides,
and save decisions and corrections without being asked. The main skill is
called `palaia-memory`; a few more cover narrower jobs (saving only, working
alongside other AI sessions, bringing an old memory over).

Every app gets the same text. Where it comes from depends on the app.

## Every connected app: nothing to install

palaia offers `palaia-memory` on every memory connection, as an MCP
**prompt** named `palaia-memory` and as the file
`skill://palaia-memory/SKILL.md`. An app that shows MCP prompts lists it
there:

- **Claude Code**: type `/mcp__<server>__palaia-memory`, where `<server>` is
  the name you gave palaia when you added it (often `palaia`). The skill is
  loaded for that session.
- **Other apps** show prompts in a menu, as slash commands, or not at all.
  Look for `palaia-memory` where your app lists what a connection offers.

A prompt is loaded when you pick it, not on its own. For an app that should
always know the skill, install it as below.

## Claude Code: the plugin

palaia's repository is a Claude Code plugin marketplace. The plugin
`palaia` brings every palaia skill at once:

```text
/plugin marketplace add byte5ai/palaia
/plugin install palaia@palaia
```

Or in a terminal:

```bash
claude plugin marketplace add byte5ai/palaia && claude plugin install palaia@palaia
```

Start a new session afterwards. After a palaia release,
`/plugin marketplace update palaia` fetches the new versions.

The plugin also carries `palaia-install`, the step-by-step guide an AI
follows to set palaia up for you.

## Claude on the web, Claude Desktop, mobile

The Claude apps share one skills setting on your Claude account, and they
take a skill as a ZIP:

1. In palaia's dashboard, open **AI apps**, choose **Claude** or **Claude
   Desktop**, open **Install skill** and click **Download ZIP**.
2. In claude.ai, open **Customize → Skills**, click **+ → Create skill →
   Upload a skill**, and choose the ZIP.

The skill then applies everywhere you use that Claude account. Each palaia
release also carries the ZIPs, one per skill, on its
[release page](https://github.com/byte5ai/palaia/releases).

Claude Desktop's palaia extension (the `.mcpb` file) also declares
`palaia-memory` as a prompt.

## Codex, ChatGPT, Gemini CLI and other apps that read `SKILL.md`

These apps read a skill from a folder: one folder named like the skill, with
its `SKILL.md` inside. In palaia's dashboard, open **AI apps**, choose the
app, and use **Copy the skill** or **Download SKILL.md**; the steps for that
app are right next to them. [Connect your AI](/connect/) has the same steps
per app.

## Apps that cannot load a skill

Some apps (Grok, LM Studio) connect to palaia but have no place for a skill.
The memory still works there: ask the app to look something up or save it,
or put the guidance into the model's instructions.
