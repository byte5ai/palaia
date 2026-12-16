---
# Generated from v3/web/src/lib/clients.ts and skills.ts by v3/site/docs/scripts/generate-connect-pages.mjs. Do not hand-edit —
# change the source and run `npm run gen:connect` from v3/site/docs.
title: "Claude Desktop"
description: "Connect Claude Desktop to your shared memory."
---

The Claude app on a computer in your private network — a one-click extension download

Only needed without cloud access. With cloud access on, use the [Claude](/connect/clients/claude-ai/) connector instead.

## Download and open it

1. Open your dashboard's **AI apps** page, choose Claude Desktop and click **Download extension**. It builds a file addressed to your own hub, so there is nothing to type or paste.
2. Open the downloaded file. The tool recognizes it and asks you to confirm the connection.
3. Confirm. Without sign-in, you are connected.
4. With palaia's sign-in on (it is whenever cloud access is on), the extension carries no key: the first time Claude Desktop uses palaia, a browser window opens. Sign in with your palaia account and choose **Allow**.

## Teach it to look things up and save things on its own

The skill files are in your palaia dashboard: open **AI apps** and choose the app. **Install skill** has the main one, with **Copy the skill** and a download (**Download ZIP** for the Claude apps, **Download SKILL.md** for the others); **More skills** has the others. Each release also carries them as ZIPs, and they are in the palaia repository, under [`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). An app that shows MCP prompts also finds the main one on palaia's memory connection, as the prompt `palaia-memory`.

Add it as a skill to your Claude account — Claude Desktop uses it too.

1. Download the skill's ZIP: Download ZIP next to it on palaia's AI apps page.
2. In claude.ai, open Customize → Skills, click + → Create skill → Upload a skill, and choose the ZIP.
3. Claude Desktop picks it up with the same account — the memory itself still needs the extension.

## Check it worked

Ask it to remember something, then ask a different connected AI whether it knows the same thing. If both answer the same way, the connection is live — see [Your first shared memory](/first-shared-memory/) for the full walkthrough.
