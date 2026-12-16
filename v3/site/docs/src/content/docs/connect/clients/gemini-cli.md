---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Antigravity / Gemini CLI"
description: "Connect Antigravity / Gemini CLI to your shared memory."
---

Time: about one command · 1 min.

## Copy one line

Add the `palaia` entry to `~/.gemini/settings.json`, inside its `mcpServers` section (add that section if the file has none), then start Gemini CLI again.

```text
# add to ~/.gemini/settings.json under "mcpServers"
{"palaia": {"httpUrl": "http://palaia.local:8420/mcp/default", "headers": {"Authorization": "Bearer <paste-your-token>"}}}
```

Replace `<paste-your-token>` with the key the dashboard shows when you click **Create access key** on its **AI apps** page — it is shown once, so copy it then. Every request needs it; without it the hub turns the tool away. Replace `http://palaia.local:8420` with your hub's address, the one you open the dashboard at (often `http://palaia` after an install with `get.palaia.ai`). Or copy the line from the **AI apps** page, which has both filled in.

## Or just ask it

If you would rather not touch a terminal, paste this to the AI itself and let it set itself up:

```text
Please connect yourself to my palaia hub as an MCP server:
http://palaia.local:8420/mcp/default
Send the header "Authorization: Bearer <paste-your-token>" with every request.
Then run a test recall and tell me what you found.
```

Same here: replace `<paste-your-token>` with your key and the address with your hub's.

## Or save a file

This is a complete `~/.gemini/settings.json` with only palaia in it. Use it only if that file holds nothing else yet: saved there, it replaces everything in it. Otherwise add the entry above to the file you have.

```json
{
  "mcpServers": {
    "palaia": {
      "httpUrl": "http://palaia.local:8420/mcp/default",
      "headers": {
        "Authorization": "Bearer <paste-your-token>"
      }
    }
  }
}

```

Same here: replace `<paste-your-token>` with your key and the address with your hub's.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and a download (**Download ZIP** for the Claude apps, **Download SKILL.md** for the others); **More skills** has the others. Each release also carries them as ZIPs, and they are in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). An app that shows MCP prompts also finds the main one on palaia's memory connection, as the prompt `palaia-memory`.

Gemini CLI supports Agent Skills.

1. Save SKILL.md into a folder named after the skill.
2. Put that folder in the skills directory your Gemini CLI version reads (its docs name the path).
3. Start a new session to pick it up.

## Check it worked

Ask it to remember something, then ask a different connected AI whether it knows the same thing. If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) for the full walkthrough.
