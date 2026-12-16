---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude"
description: "Connect Claude to your shared memory."
---

The Claude app on Mac, Windows and phones, and claude.ai — a custom connector

## What has to be true first

- **If your palaia is Private:** Claude connects from the internet, so it needs cloud access. Turn it on in setup or in Settings › Access & sign-in; your dashboard stays on your private network.
- **If your palaia is Cloud or Public:** Claude signs in to palaia with your account, so palaia's sign-in has to be on. If it is not on yet, finish turning on cloud access in Settings › Access & sign-in. Every plan (including Free) can add palaia as a custom connector.

## Once sign-in is on

In Claude on the web or in the desktop app, open Customize → Connectors, click Add, then Add custom connector (or Custom → Web), and add this address. When it asks, sign in with your palaia account and allow access.

```text
https://palaia.example.com/mcp/default
```

“default” in the address is palaia's default tool set, not a memory. It includes all your memories, unless you change that under Settings › Advanced.

In palaia's dashboard, the **Add to Claude** button opens Claude's Add custom connector dialog with the name and this address already filled in. Check both and confirm; Claude adds nothing before you do. The button appears once cloud access is on.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and a download (**Download ZIP** for the Claude apps, **Download SKILL.md** for the others); **More skills** has the others. Each release also carries them as ZIPs, and they are in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). An app that shows MCP prompts also finds the main one on palaia's memory connection, as the prompt `palaia-memory`.

Add it as a skill to your Claude account.

1. Download the skill's ZIP: Download ZIP next to it on palaia's AI apps page.
2. In claude.ai, open Customize → Skills, click + → Create skill → Upload a skill, and choose the ZIP.
3. It then applies to web, desktop, mobile and Cowork — the memory itself still needs the connector.

## Check it worked

Ask it to remember something, then ask a different connected AI whether it knows the same thing. If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) for the full walkthrough.
