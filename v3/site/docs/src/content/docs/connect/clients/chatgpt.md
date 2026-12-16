---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Connect ChatGPT to your shared memory."
---

ChatGPT on the web connects through your own hub's cloud address.

On the same private network as your hub, use [ChatGPT desktop / Codex](/connect/clients/codex/) for direct access. The steps below are for ChatGPT on the web.

## What has to be true first

- **If your palaia is Private:** ChatGPT connects from the internet, so it needs cloud access. Turn it on in setup or in Settings › Access & sign-in; your dashboard stays on your private network.
- **If your palaia is Cloud or Public:** ChatGPT signs in to palaia with your account, so palaia's sign-in has to be on. If it is not on yet, finish turning on cloud access in Settings › Access & sign-in. For the web connection, saving notes needs a ChatGPT Business, Enterprise or Edu workspace, where an admin may have to add palaia or allow you to. On Pro, ChatGPT can only look things up; OpenAI does not list Plus, Go or Free (OpenAI help center, checked 2026-11-28).

## Once sign-in is on

In ChatGPT, add a custom connector with this address. When it asks, sign in with your palaia account and allow access.

```text
https://palaia.example.com/mcp/default
```

“default” in the address is palaia's default tool set, not a memory. It includes all your memories, unless you change that under Settings › Advanced.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and a download (**Download ZIP** for the Claude apps, **Download SKILL.md** for the others); **More skills** has the others. Each release also carries them as ZIPs, and they are in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). An app that shows MCP prompts also finds the main one on palaia's memory connection, as the prompt `palaia-memory`.

Skills and connectors live in one plugin directory, shared with Codex.

1. Save SKILL.md into a folder named after the skill.
2. Add it to the plugin directory ChatGPT and Codex share.
3. The memory itself still needs the connector, and saving notes through it depends on your ChatGPT plan.

## Check it worked

With write access, ask ChatGPT to save a test note and read it back. On Pro, ask it to search palaia and report the result, even when the search finds nothing.
