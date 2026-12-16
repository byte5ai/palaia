---
id: SPEC-306
title: MCPB bundle + one-click client bundles
phase: 3
depends_on: [SPEC-203, SPEC-205]
model: sonnet-5
effort: high
status: ready
---

# SPEC-306: One-click client bundles

## Goal
The §6 matrix's Claude Desktop row: a signed MCPB bundle containing a thin
stdio→hub proxy, downloaded from the connect page — double-click installs,
Claude renders the config UI from the manifest. Plus the same "hand the
user one artifact" treatment for the other config-file clients.

## Deliverables
1. `palaia-proxy`: a minimal stdio MCP server that forwards to the hub's
   streamable-HTTP endpoint (URL + token/OAuth from its config), written as
   a **self-contained Node script** (Claude Desktop ships a Node runtime for
   MCPB; facts and constraints in `v3/research/mcp-landscape-2026.md` §MCPB
   — read it first). Reconnect/backoff, clear stderr diagnostics, version
   pinned to the hub release.
2. MCPB packaging: `manifest.json` per the MCPB spec (user_config fields
   for hub URL + credential, rendered by Claude Desktop as a form), icon,
   the proxy, packed via the official `mcpb` tooling in CI
   (`v3/tools/build-mcpb/`); **signed** (the spec's signing story; document
   what signature Claude Desktop enforces today vs. what we attach, from
   the dossier — no hand-waving).
3. Connect page: the Claude Desktop entry becomes "Download bundle"
   (generated for the chosen profile, hub URL pre-filled; token minted on
   click via SPEC-108, or OAuth if enabled). Codex/Gemini/LM Studio entries
   gain "download config file" one-clicks (their real file formats — the
   SPEC-209-corrected snippets are the source of truth).
4. Hub serves its own bundle: `/api/connect/mcpb` streams the packaged
   bundle with the profile baked in; dashboard build embeds nothing —
   the artifact is assembled server-side from the packaged template.
5. e2e: the proxy speaks real stdio MCP — a `fastmcp.Client` (stdio
   transport) through the proxy against a live hub round-trips
   initialize/tools/call (this is the same proof shape SPEC-002 used).

## Amendment 2026-12-15: the setup extension (issue #656)

Owner decision for 3.0.0: a second bundle, `palaia-setup.mcpb`, installs
palaia on the person's server from Claude Desktop's ordinary chat, where
the install guide's SSH steps have no shell to run in. Scope: the install,
and running the installer again for an update; no other server
administration (securing a new server stays the guide's terminal path).
As built (`v3/tools/build-mcpb/setup/`):

1. **A stdio MCP server in Node** (`server/index.mjs`, a small JSON-RPC
   loop in `server/mcp.mjs`, no MCP SDK) with one bundled dependency,
   `ssh2` (exact pin, installed with `npm ci --omit=optional
   --ignore-scripts`: no native part, no install script), because Claude
   Desktop ships Node but no SSH client the bundle could rely on, and a
   password must not be handed to another program.
2. **Three tools.** `check_server` logs in and runs a read of the facts
   (system, distribution, root or password-free sudo, curl, systemd) and
   palaia's check (`PALAIA_CHECK=1`). `start_install` runs palaia's
   installer line with checked options (palaia's name, cloud on/off, the
   two ports the check may name, a setup code the extension makes, a fresh
   start only on the person's yes) and returns once the installer's own
   launcher says the install runs on its own (issue #646), with the setup
   code. `install_progress` reads the installer's state (`/run/palaia-install.pid`,
   `.status`), its key lines (the setup page's `Open` and `Code`, `done`,
   errors, warnings, a Tailscale approval link) and its log from a byte
   offset, waiting up to 40 seconds for news.
3. **Fixed commands only** (`server/commands.mjs`): those four texts, with
   option values limited to letters, digits and dashes; the SSH layer runs
   only command objects that module built. No terminal, shell, environment
   or forwarding request is ever made.
4. **Settings** (`user_config`): server address (required), user name
   (default root), SSH port (default 22), an optional key file, and the
   password and key passphrase as `sensitive` fields, which Claude Desktop
   keeps in the system's secure storage. The person's usual keys and SSH
   agent are tried before the password.
5. **The server's identity** is checked like OpenSSH's `accept-new`, against
   the extension's own list, else the person's `~/.ssh/known_hosts`; a
   changed key is refused until the person enters its exact fingerprint in
   the extension's settings (no tool can accept it); a list that names the
   server in a way the check cannot use, or cannot be read, stops it.
6. **Built, signed and checked** by `build.mjs setup` with the same
   `mcpb` CLI and identity as `palaia.mcpb`, plus a check that the packed
   bundle's server starts from its unpacked files and lists its three
   tools; the CI batch runs it, and `v3-setup-extension-release.yml`
   (dispatched by `v3-cut-release.yml`) attaches the bundle and its
   `.sha256` to each v3 release.
7. **Offered** from the docs' install page ("From a Claude chat: the setup
   extension") and from the install guide's Step 3, for the Claude app's
   chat ahead of the Code tab. Threat model: `docs/security/threat-model.md`
   §7.9.

## Acceptance criteria
- [x] amendment 2026-12-15: the setup extension's tests run the real
      server over stdio against an SSH server that records every request:
      only the four fixed command shapes and `exec` requests arrive, hostile
      arguments are refused before any connection, a key is used before the
      password, and a changed host key gets neither password nor command
      (`setup/test/*.test.mjs`)
- [ ] stdio e2e through the real proxy against a real hub: tools listed and
      a memory tool called successfully
- [ ] packed bundle validates against the MCPB manifest schema; CI job
      builds it reproducibly
- [ ] download endpoint bakes the chosen profile URL in; token variant
      mints a scoped token, OAuth variant contains no secret at all
- [ ] proxy survives hub restart (reconnect test) and reports a clear error
      on wrong credentials (no stack trace vomit)
- [ ] connect-page copy stays jargon-free (lint)

## Non-goals
Marketplace distribution of third-party MCPBs (listed via SPEC-303/304,
delivery is the vendor's); Windows/macOS installer signing beyond what MCPB
itself defines.
