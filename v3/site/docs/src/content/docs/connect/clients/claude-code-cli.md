---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Code CLI"
description: "Connect Claude Code CLI to your shared memory."
---

Time: about one paste · 1 min.

## Sign in with your palaia account

Once cloud access is on, Claude Code CLI can sign in with your palaia account in the browser, with no key to copy. Paste this into a terminal and press Enter:

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia https://palaia.example.com/mcp/default/
claude mcp login palaia
```

The dashboard's **AI apps** page shows it with your hub's public address in place of `https://palaia.example.com`. A browser window opens: sign in and choose **Allow**. If none opens, the terminal shows the link to open yourself.

The **AI apps** page says "Waiting for Claude Code CLI …" until the sign-in is done, then **Connected** with the time Claude Code CLI signed in. From then on it offers **Connect again**, for another computer or after you removed palaia from Claude Code CLI, and **Sign out**.

Lines saying "No MCP server named palaia" are fine. No terminal open? In the Claude app's Code tab, choose Terminal (Ctrl+`). It says "command not found: claude"? Then install Claude Code for the terminal first: code.claude.com/docs/en/setup

Added palaia to Claude Code before, for one folder only? Paste this once in that folder too, or Claude Code keeps the old setup there.

## Or use an access key

Without cloud access, or if you would rather use a key, paste this into a terminal instead. Like the sign-in paste, it first removes an earlier palaia entry, so it works again for a new key. With cloud access on, the **AI apps** page has the key under **More options** › **Use an access key instead**.

```bash
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
```

Replace `<paste-your-token>` with the key the dashboard shows when you click **Create access key** on its **AI apps** page — it is shown once, so copy it then. Every request needs it; without it the hub turns the tool away. Replace `http://palaia.local:8420` with your hub's address, the one you open the dashboard at (often `http://palaia` after an install with `get.palaia.ai`). Or copy the line from the **AI apps** page, which has both filled in.

Lines saying "No MCP server named palaia" are fine. No terminal open? In the Claude app's Code tab, choose Terminal (Ctrl+`). It says "command not found: claude"? Then install Claude Code for the terminal first: code.claude.com/docs/en/setup

Added palaia to Claude Code before, for one folder only? Paste this once in that folder too, or Claude Code keeps the old setup there.

## Or just ask it

If you would rather not touch a terminal, paste this to the AI itself and let it set itself up:

```text
Please connect Claude Code to my palaia memory for all my folders. Run these commands in a terminal, one after the other (a "No MCP server named palaia" message is fine):
claude mcp remove --scope local palaia
claude mcp remove --scope user palaia
claude mcp add --transport http --scope user palaia http://palaia.local:8420/mcp/default/ --header "Authorization: Bearer <paste-your-token>"
claude mcp get palaia
Then tell me whether the last one says Connected.
```

Same here: replace `<paste-your-token>` with your key and the address with your hub's.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and **Download SKILL.md**; **More skills** has the others. They are also in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills).

Save the folder, or load the whole package for one session.

1. Create ~/.claude/skills/<name>/ and save SKILL.md into it — one folder per skill.
2. Start a new session; the skill is offered from then on, and loads itself when a task needs it.
3. Trying it out first: clone this repo and pass v3/clients as a plugin, which loads every skill in it for that session only.

```bash
claude --plugin-dir /path/to/palaia/v3/clients
```

## Check it worked

Ask it to remember something, then ask a different connected AI whether it knows the same thing. If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) for the full walkthrough.

## Talk to it from Telegram

A running Claude Code session can also get messages from a Telegram chat and answer there: route the chat to **A Claude Code session** and start Claude Code with the `palaia-channel` plugin. [Telegram](/telegram/#talk-to-a-claude-code-session) has the steps.

In an organisation on a claude.ai Team or Enterprise plan, or a Console organisation with managed settings, an admin can allow the plugin for everyone instead of the development flag: add it to `allowedChannelPlugins` in Claude Code's managed settings, with `channelsEnabled` on. That list replaces Anthropic's own, so keep the official channel plugins your members use on it.

```json
{
  "channelsEnabled": true,
  "allowedChannelPlugins": [
    { "marketplace": "palaia", "plugin": "palaia-channel" }
  ]
}
```

Members then start it with `claude --channels plugin:palaia-channel@palaia` ([Claude Code channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).
