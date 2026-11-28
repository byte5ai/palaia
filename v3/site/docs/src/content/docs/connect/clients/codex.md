---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT desktop / Codex"
description: "Connect Codex to your shared memory."
---

## Connect from the desktop app

On the computer running ChatGPT, open your palaia dashboard and choose **ChatGPT desktop / Codex**. Create an access key and copy the settings for your own hub.

1. In the desktop app, switch to Codex. In Settings › Configuration, select User config and open `config.toml`.
2. Paste these settings into that file and save it. If palaia is already listed there, replace only its server entry.
3. Restart the ChatGPT desktop app and start a chat that can use this computer. Use local Work when available, or choose Codex (including on Free and Go).

```toml
[mcp_servers.palaia]
url = "http://palaia.local:8420/mcp/default"
http_headers = { Authorization = "Bearer <paste-your-token>" }

```

Keep the key in your local settings. The test prompt is safe to paste into chat.

ChatGPT can reach your hub over your private network. For the cloud connection, see [ChatGPT on the web](/connect/clients/chatgpt/).

## Codex CLI

Paste this into a terminal where the tool is already set up. It adds the connection; nothing else changes.

```bash
export PALAIA_TOKEN=<paste-your-token>
codex mcp add palaia --url http://palaia.local:8420/mcp/default --bearer-token-env-var PALAIA_TOKEN
```

Replace `<paste-your-token>` with the token the dashboard shows when you click **Create access key** on its connect page — it is shown once, so copy it then. Every request needs it; without it the hub turns the tool away.

## Teach it to look things up and save things on its own

Codex reads Agent Skills from its own skills directory.

1. Save SKILL.md into a folder named after the skill.
2. Move that folder into the skills directory Codex reads (shared with ChatGPT plugins since July 2026 — your Codex version's docs name the exact path).
3. Start a new Codex session and the skill is available.

## Check it worked

```text
Save a test note in palaia with a unique title starting with "Palaia connection check" and a short unique phrase. Read the saved note from palaia and quote that phrase back to me.
```
