<!-- graphic: hero banner (logo/wordmark + tagline), light + dark, SVG preferred (issue #298 item 1). Goes directly above the <h1>. -->

<div align="center">

<pre>
             .__         .__        
___________  |  | _____  |__|____   
\____ \__  \ |  | \__  \ |  \__  \  
|  |_> > __ \|  |__/ __ \|  |/ __ \_
|   __(____  /____(____  /__(____  /
|__|       \/          \/        \/ 
</pre>

# Your AI tools finally share one memory.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/byte5ai/palaia?include_prereleases&label=release)](https://github.com/byte5ai/palaia/releases)
[![v3 CI](https://github.com/byte5ai/palaia/actions/workflows/v3-ci-batch.yml/badge.svg?branch=main)](https://github.com/byte5ai/palaia/actions/workflows/v3-ci-batch.yml)
[![Container image](https://img.shields.io/badge/image-ghcr.io%2Fbyte5ai%2Fpalaia--hub-blue?logo=docker&logoColor=white)](v3/deploy/README.md)

[Get started](#get-started-in-60-seconds) · [What it does](#what-it-does-for-you) · [Docs](v3/site/docs/src/content/docs/index.md) · [How it works](v3/docs/how-it-works.md) · [Coming from v2?](v3/docs/migrate-from-v2.md)

</div>

<!-- graphic: 30-second demo GIF (issue #298 item 2): the install command, the setup wizard, a memory saved from one AI tool and recalled from another. Goes here, before the first paragraph. -->

palaia is a hub you run yourself: on a server in your office, in your own cloud
account, or on a machine at home. Every AI tool you use connects to it
once: Claude, ChatGPT, Codex, Gemini, and any other tool that speaks MCP, the open
standard AI tools use to reach outside data and tools. From then on they share one
memory and one set of tools, and they can hand work to each other. Your data stays in
plain files on hardware you control.

Think Home Assistant, for your AI tools.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="v3/docs/assets/readme/architecture-dark.svg">
  <img src="v3/docs/assets/readme/architecture-light.svg" alt="Claude, Claude Code, ChatGPT, Codex, Gemini and any other MCP client connect to one palaia hub, which gives them one memory, shared tools and a way for agents to reach each other, stored as plain Markdown files on your own hardware.">
</picture>
</p>

> [!NOTE]
> **palaia v3 is a release candidate (`3.0.0-rc24`).** Everything below works and is
> tested. Try it, keep backups, and [tell us what breaks](https://github.com/byte5ai/palaia/issues).
> palaia v2 is [retired](#already-using-palaia-v2) and gets critical fixes only.

## What it does for you

- **Your AI tools remember, together.** Tell one assistant about a decision and the
  others know it too. Your memory is a folder of plain Markdown notes you can open in
  any editor (Obsidian opens it as-is), search, and back up like any other files.
- **Bring the memory you already have.** Tell any connected AI "bring my old memory
  into palaia". It brings notes and memories over from close to 40 tools, apps and
  memory services, such as Claude Code, ChatGPT, OpenClaw, Obsidian, Notion, Evernote,
  Apple Notes, Mem0 and Zep, and shows you what it would import before it does. Large
  imports run on your palaia server until they are done, also with the chat or browser
  closed ([how](v3/site/docs/src/content/docs/bring-your-memory.md)).
- **Filed by the AI you already pay for.** palaia files and tidies your memory with
  Claude Code, Codex, Antigravity or Grok Build signed in on your palaia server with
  your own plan, or with an API key and a monthly limit. It never sees those sign-ins
  ([how](v3/site/docs/src/content/docs/ai-tools.md)). Merging duplicates and filing
  imported notes happens only once you said so for that memory, as suggestions you
  approve or automatically, and every change can be undone
  ([how](v3/site/docs/src/content/docs/tidy-up.md)).
- **Set up a tool once, use it everywhere.** Install an add-on in palaia and every
  connected AI can use it. No more pasting the same configuration into five apps.
  palaia's own add-ons give them a real browser, signed in to your websites, which you
  watch and use on its screen in the dashboard, and Finance: prices and history for
  stocks, ETFs, currencies and crypto, with your portfolio kept on your server and
  read-only access to German bank accounts as a beta, and X: research posts and
  profiles, and publish posts you approve. Any other MCP server can be added by its
  address; for one that asks for your account instead of a key, you sign in
  once from the dashboard
  ([how](v3/site/docs/src/content/docs/marketplace.md)).
- **Your agents use your API keys without holding them.** Enter a key once under
  Settings › Credentials and choose which AI apps and computers may use it; palaia
  adds it to each request on its way out, so no agent, script or chat ever sees it.
  A computer signs in once with the small `palaia` command for Mac, Linux and
  Windows, and `palaia run` lets any script on it use the keys. This needs the
  dashboard sign-in turned on
  ([how](v3/site/docs/src/content/docs/credentials.md)).
- **Your AI can run palaia for you.** Allow an AI app to manage palaia, and it checks
  for and installs updates, changes settings and runs backups over the connection it
  already has; before a risky change it tells you what would happen
  ([how](v3/site/docs/src/content/docs/manage-palaia.md)). Or update yourself under
  Settings › Updates: one click where palaia has its updater, otherwise the one command
  for your kind of install, ready to copy.
- **Your agents can work as a team.** An AI session on your laptop can hand a task
  to one on your server, with the context attached, and find out who is already
  working on what. Write to a running Claude Code session from Telegram and it
  answers in the same chat; approve its tool use from there too, and messages from
  your other AI sessions reach it the moment they arrive
  ([how](v3/site/docs/src/content/docs/telegram.md#talk-to-a-claude-code-session)).
- **Your rules reach every agent.** Write the rules your AI agents must follow once,
  on palaia's Agent rules page, for every app or one, for every project or one. Each
  app gets them at the start of every session, and palaia keeps your `AGENTS.md`,
  `CLAUDE.md` and `GEMINI.md` the same on every computer, without touching what you
  wrote around its part ([how](v3/site/docs/src/content/docs/agent-rules.md)).
- **Hand work to agents outside palaia.** An automation or a Telegram chat can start
  a Claude Code routine, a Claude Managed Agent, a ChatGPT workspace agent or any web
  service such as n8n, set up once with its token kept in palaia; where the agent
  answers, the answer comes back into the chat
  ([how](v3/site/docs/src/content/docs/automations.md#agent-targets)).
- **Agents that work while you are away.** Ask your AI app for a small helper that
  runs on your palaia server: every morning, every hour, when a note changes, or when
  someone writes to it in Telegram. Each one has its own memory, only the tools you
  give it and limits on time, runs and spending, and it can never change palaia's
  settings. Your AI apps can write to an agent in palaia's messenger, and it answers
  them there ([how](v3/site/docs/src/content/docs/palaia-agents.md)).
- **Runs where you decide.** A server in your office, a machine in your cloud account,
  a NAS, or a Raspberry Pi. No account with us, no subscription, no data leaving your
  infrastructure unless you say so. Behind a company proxy, or to leave from a fixed
  address, send palaia, its add-ons and the AI tools on your server through a proxy or
  an exit node of your Tailscale network
  ([how](v3/site/docs/src/content/docs/network-route.md)).
- **Safe by default.** Your dashboard stays on your private network. ChatGPT and Claude
  reach only palaia's AI connection, over HTTPS, and sign in with your account. On a new
  server, the setup offers to secure it first: your own login with your key, password
  logins off, automatic security updates and a firewall
  ([how](v3/site/docs/src/content/docs/install.md#a-new-server)). Back everything up
  with one click, encrypted with a backup password if you set one
  ([how](v3/site/docs/src/content/docs/backup-restore.md)). A crash or power cut in the
  middle of an add-on install, a restore or a settings change leaves palaia as it was
  or finished, never half done.

## Get started in 60 seconds

You need [Docker](https://docs.docker.com/get-started/get-docker/). That is the whole
prerequisite list.

```bash
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:beta
docker run -d --name palaia-addons --entrypoint palaia --workdir / --user 0:0 --network none \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v palaia_addons_control:/run/palaia-addons \
  -e PALAIA_HUB_CONTAINER=palaia \
  --health-cmd "grep -qF /run/palaia-addons/supervisor.sock /proc/net/unix" \
  --health-interval 30s --health-timeout 5s --health-start-period 10s --health-retries 3 \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL --cap-add CHOWN \
  --read-only --tmpfs /tmp \
  ghcr.io/byte5ai/palaia:beta supervisor
```

The second command starts the add-on supervisor. It lets palaia run the add-ons you install from its store; it is the only palaia container with access to Docker, and it has no network.

Then open **`http://palaia.local:8420`** in a browser on any device on the same
network (or `http://<your-machine>:8420` if your network blocks the name). That is
the command for a Linux machine; with Docker Desktop on a Mac or Windows PC, replace
the `--network host …` line with `-p 8420:8420` and open `http://localhost:8420`
(the second command stays as it is).
palaia's setup opens by itself and takes it from there: your first memory, your
account, cloud access if you want it, your first AI app. No config files, and no
more commands after these two.

Once `3.0.0` is final, use `:stable` instead of `:beta`. When an update is out, the
dashboard shows the commands that install it, ready to copy.

**Other ways to install**

| You have… | Do this |
|---|---|
| A Synology NAS | Paste one file into Container Manager, no terminal: [step-by-step guide](v3/site/docs/src/content/docs/install-synology.md) |
| A Raspberry Pi | The command above works on 64-bit Raspberry Pi OS with Docker, the recommended way. A ready-to-flash [card image](v3/deploy/pi-image/) comes with every release, but it is experimental: it has never been started on a real Pi |
| A rented server (Hetzner, DigitalOcean, AWS, …) | Paste [`cloud-init.yaml`](v3/deploy/cloud-init.yaml) into your provider's user-data field. It installs everything, secures the new server and keeps the hub off the open internet |
| Claude Desktop and a Linux server | Install the palaia setup extension and ask Claude to set palaia up on your server, from an ordinary chat, no terminal ([how](v3/site/docs/src/content/docs/install.md#from-a-claude-chat-the-setup-extension)) |
| A Linux server you already use | Over SSH, run `curl -fsSL https://get.palaia.ai \| sh`. It shares Docker and Tailscale and leaves your other services running; `PALAIA_CHECK=1` before `sh` only shows what it would change ([details](v3/site/docs/src/content/docs/install.md#on-a-server-that-already-runs-other-things)) |
| Umbrel, CasaOS, Runtipi, TrueNAS SCALE | [Packages are ready](v3/deploy/stores/); until they are in the official catalogs, use the command above |
| Docker Compose or Portainer | [`docker-compose.yml`](v3/deploy/docker-compose.yml) |

<!-- rc-channel-note -->
> **Release candidate:** the files and packages in this table pin `ghcr.io/byte5ai/palaia:stable`,
> which does not exist until `3.0.0` is final. Until then, change `:stable` to `:beta` in whatever you use.

Stuck? See [Your first shared memory](v3/site/docs/src/content/docs/first-shared-memory.md)
for a walkthrough with screenshots, or [troubleshooting](v3/site/docs/src/content/docs/troubleshooting.md).

## Works with

Claude Code · Claude Desktop · claude.ai · ChatGPT · Codex · Gemini CLI · Grok ·
LM Studio · any other MCP-compatible tool

Each one has a short [connect guide](v3/site/docs/src/content/docs/connect/clients/).
Claude Desktop gets a one-click bundle: download, click, connected. ChatGPT desktop
connects through its own settings, guided step by step, with a browser sign-in where
palaia's sign-in runs on HTTPS. Every connected
app is offered palaia's skill, which teaches it to look things up and save what
matters; Claude Code installs all of palaia's skills as one plugin
([how](v3/site/docs/src/content/docs/skills.md)).

Everything is managed from a dashboard in your browser, in English, German, Spanish,
French or Italian; [the docs](v3/site/docs/src/content/docs/index.md) come in the same
five languages:

<table>
<tr>
<td width="50%">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="v3/docs/assets/readme/dashboard-overview-dark.png">
  <img src="v3/docs/assets/readme/dashboard-overview-light.png" alt="Overview: palaia is running, with its memories, connected AI apps, backups and live activity">
</picture>

<p align="center"><b>Overview</b></p>

</td>
<td width="50%">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="v3/docs/assets/readme/dashboard-memories-dark.png">
  <img src="v3/docs/assets/readme/dashboard-memories-light.png" alt="Memories: a note with its fields, links and history">
</picture>

<p align="center"><b>Memories</b></p>

</td>
</tr>
<tr>
<td width="50%">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="v3/docs/assets/readme/dashboard-apps-dark.png">
  <img src="v3/docs/assets/readme/dashboard-apps-light.png" alt="AI apps: connect Claude Code, Codex, ChatGPT and others, each with its own sign-in or access key">
</picture>

<p align="center"><b>AI apps</b></p>

</td>
<td width="50%">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="v3/docs/assets/readme/dashboard-add-ons-dark.png">
  <img src="v3/docs/assets/readme/dashboard-add-ons-light.png" alt="Add-ons: palaia's official add-ons and tools you add yourself, installed once for every AI app">
</picture>

<p align="center"><b>Add-ons</b></p>

</td>
</tr>
</table>

## Learn more

- **[Documentation](v3/site/docs/src/content/docs/index.md):** getting started, connecting each tool, backup and restore, troubleshooting.
- **[How it works](v3/docs/how-it-works.md):** the full feature list, the architecture, the test evidence behind the claims, and when palaia is not the right fit.
- **[Security](v3/SECURITY.md)** and the [threat model](v3/docs/security/threat-model.md).
- **[What is left before 3.0.0](v3/RELEASING.md)** and [what shipped](v3/CHANGELOG.md).
- **For contributors:** [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`v3/README.md`](v3/README.md) for the dev setup.

## Already using palaia v2?

palaia v2 is the Python package at the root of this repository. It is retired: it
gets no new features, v3 replaces it, and only a critical fix (security, data loss, a
broken release) can still land. It stays installable, and its
[documentation](docs/getting-started.md) is unchanged. When you are ready, one command imports
your v2 knowledge into v3, and the [migration guide](v3/docs/migrate-from-v2.md)
covers what changes and how to roll back.

## Community & support

- **Questions, bugs, ideas:** [open an issue](https://github.com/byte5ai/palaia/issues).
- **Security vulnerabilities:** please do not open a public issue. Use GitHub's
  [private vulnerability reporting](https://github.com/byte5ai/palaia/security/advisories/new)
  instead. Details in [`v3/SECURITY.md`](v3/SECURITY.md).

## License

[MIT](LICENSE) · © 2026 [byte5 GmbH](https://byte5.de)
