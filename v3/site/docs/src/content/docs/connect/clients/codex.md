---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT desktop / Codex"
description: "Connect Codex to your shared memory."
---

## Connect from the desktop app

On the computer running ChatGPT, open your palaia dashboard and choose **ChatGPT desktop / Codex**. Copy the URL for the tool set you want to use.

1. Open **Settings › MCP servers** in ChatGPT and choose **Add server**. If palaia is already listed, edit its entry instead.
2. Name the server **palaia**, choose **Streamable HTTP** and paste the URL.
3. If the dashboard offers browser sign-in, choose **Save**, then **Restart**. Next to palaia, choose **Authenticate** and allow access in your browser. If you cancel, choose **Authenticate** again.
4. If the dashboard asks you to create an access key, do that first. Under **Headers**, choose **Add header**, enter `Authorization` as the name and paste the complete value, `Bearer ` included. Leave **Bearer token env var** empty. Choose **Save**, then **Restart**.

Open a new local Codex chat and run the [connection check](#check-it-worked). With read-only access, ask Codex to search palaia instead. If **MCP servers** is missing, update ChatGPT and check your workspace permissions.

## Set up the connection with the settings file

To set it up by hand, create an access key in palaia (where it offers browser sign-in, first choose **More options** › **Use an access key instead**), then open the **Settings file** tab.

1. In the desktop app, switch to Codex. In Settings › Configuration, select User config and open `config.toml`.
2. Paste these settings into that file and save it. If palaia is already listed there, replace only its server entry.
3. Restart ChatGPT and start a local Codex chat (including on Free and Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Keep the key in your local settings. The test prompt is safe to paste into chat.

ChatGPT can reach your hub over your private network. For the cloud connection, see [ChatGPT on the web](/connect/clients/chatgpt/).

## Codex CLI

Paste this into a terminal where the tool is already set up. It adds the connection.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Replace `<paste-your-token>` with the key the dashboard shows when you click **Create access key** on its **AI apps** page — it is shown once, so copy it then. Every request needs it; without it the hub turns the tool away. Replace `http://palaia.local:8420` with your hub's address, the one you open the dashboard at (often `http://palaia` after an install with `get.palaia.ai`). Or copy the line from the **AI apps** page, which has both filled in.

The export line sets the key only in this terminal, and Codex reads it whenever it starts. Add that line to your shell's startup file too (for example ~/.zshrc or ~/.bashrc), or Codex loses the connection in the next terminal.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and a download (**Download ZIP** for the Claude apps, **Download SKILL.md** for the others); **More skills** has the others. Each release also carries them as ZIPs, and they are in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). An app that shows MCP prompts also finds the main one on palaia's memory connection, as the prompt `palaia-memory`.

Codex reads Agent Skills from its own skills directory.

1. Save SKILL.md into a folder named after the skill.
2. Move that folder into the skills directory Codex reads (shared with ChatGPT plugins since July 2026 — your Codex version's docs name the exact path).
3. Start a new Codex session and the skill is available.

## Check it worked

```text
Save a test note in palaia with a unique title starting with "Palaia connection check" and a short unique phrase. Read the saved note from palaia and quote that phrase back to me.
```
