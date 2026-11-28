---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "ChatGPT"
description: "Connect ChatGPT to your shared memory."
---

ChatGPT on the web connects through your own hub's cloud address.

On the same private network as your hub, use [ChatGPT desktop / Codex](/connect/clients/codex/) for direct access. The steps below are for ChatGPT on the web.

## What has to be true first

- **Locked mode.** ChatGPT connects from the internet, so it needs cloud access. Turn it on in setup or in Settings › Access & sign-in; your dashboard stays on your private network.
- **Cloud mode or Open mode.** ChatGPT signs in to palaia with your account, and sign-in is not on yet. Finish turning on cloud access, then come back here. For the web connection, saving notes needs a ChatGPT Business, Enterprise or Edu workspace, where an admin may have to add palaia or allow you to. On Pro, ChatGPT can only look things up; OpenAI does not list Plus, Go or Free (OpenAI help center, checked 2026-11-28).

## Once sign-in is on

In ChatGPT, add a custom connector with this address. When it asks, sign in with your palaia account and allow access.

```text
https://palaia.example.com/mcp/default
```

## Teach it to look things up and save things on its own

Skills and connectors live in one plugin directory, shared with Codex.

1. Save SKILL.md into a folder named after the skill.
2. Add it to the plugin directory ChatGPT and Codex share.
3. Write access to the memory itself is plan-gated — see the connector note for this client.

## Check it worked

With write access, ask ChatGPT to save a test note and read it back. On Pro, ask it to search palaia and report the result, even when the search finds nothing.
