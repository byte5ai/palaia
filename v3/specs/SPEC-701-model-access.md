---
id: SPEC-701
title: Model access — AI tools on the host first, API keys as the alternative
phase: 7
depends_on: [SPEC-206, SPEC-501, SPEC-601]
model: opus-5
effort: high
status: draft
---

# SPEC-701: Model access

## Goal
The curator (SPEC-206) and consolidation (SPEC-702) need a model the hub
can call unattended. Owner, 2026-12-09: "Vorzugsweise ein lokal auf dem
palaia-Host verfügbares Modell (Claude, Codex, Agy, Grok) - dazu gehört
sowieso eine Detection von palaia, was auf dem Host verfügbar ist.
API-Keys sind als Option ebenfalls möglich, aber das werden die meisten
User nur machen wollen, wenn keine Subscription zur Verfügung steht, da
sehr teuer."

So palaia finds the AI command-line tools the user already has on the
palaia server, signed in with their own subscription, and uses one of them;
an API key is the second choice.

## Why a helper on the host
The hub runs in a container that is read-only, has no capabilities and no
Docker socket (installer `run_hub`). It cannot see or start programs on the
host, and it must not hold the user's subscription credentials (see
"Provider terms"). A small **host helper**, installed by the installer next
to the container, does both jobs for it: it reports which tools exist and
are signed in, and it starts one of them for a session. The user's
credentials stay where the tool itself keeps them; palaia never reads,
copies or stores them.

## Provider terms (binding constraints, read 2026-12-09)
- **Anthropic** (code.claude.com/docs/en/legal-and-compliance): third-party
  developers may not "offer Claude.ai login into their own applications, or
  … route requests through Free, Pro, Max, or Ultra plan credentials on
  behalf of their users", and "may not collect, store, or intermediate
  Claude.ai credentials or session tokens"; this does not "prevent an end
  user from signing in to the unmodified Claude Code binary with their own
  Claude subscription". Hence: palaia never asks for, stores or passes a
  Claude token (no `CLAUDE_CODE_OAUTH_TOKEN` in palaia); the user signs in
  to the unmodified `claude` on the host themselves. Whether a self-hosted
  hub starting that binary for the user's own memory counts as "on behalf
  of their users" is not settled by the text — the docs say subscription
  limits "assume ordinary, individual usage". Open question for the owner
  before Claude is enabled by default; an API key is always offered next
  to it.
- **Google Antigravity** (antigravity.google/docs/faq): "calling it as a
  tool or subagent from another harness, using the Antigravity CLI in
  headless mode … is permitted"; using its OAuth tokens "within
  third-party software" is not. The helper starts `agy`; palaia never
  touches its tokens.
- **OpenAI Codex** and **xAI Grok Build**: no explicit statement on a
  third-party product starting the user's own signed-in CLI; both
  recommend API keys for automation. Treated like Claude: user signs in
  on the host, palaia never touches credentials, API key offered beside it.
- The helper uses each tool only through its documented headless mode,
  unmodified.

## The host helper
1. **Installed by the installer** (`get-palaia.sh`) after asking the user,
   and in the Pi image; runs as the user who installed palaia (whose tools
   and sign-ins it uses), as a systemd service. Compose and store installs
   have no helper; they get API keys only (documented).
2. **Talks only over a Unix socket** in a host folder mounted into the
   container (no TCP port, nothing reachable from the network). The socket
   accepts requests only from the hub container's user.
3. **A closed set of operations**, nothing else:
   - `detect`: for `claude`, `codex`, `agy`, `grok` — found or not, path,
     version, signed in or not (the tool's own status command where one
     exists, else a minimal probe run), and whether its restriction check
     passed (point 5).
   - `run`: start one session of a named tool with a prompt, palaia's MCP
     endpoint URL, a session token for a palaia profile, and a time limit;
     return the tool's JSON result.
   The command line for each tool is **fixed in the helper**, not sent by
   the hub; the hub chooses only the tool and the prompt. Adding an
   operation (e.g. the update action of issue #783) needs a spec change.
4. **Each run is confined:** an empty working directory; only palaia's MCP
   server (per-run config where the tool supports it — `claude
   --strict-mcp-config --mcp-config`, `codex -c mcp_servers.…`; a
   dedicated config entry otherwise); built-in tools off (`claude --tools
   ""`, `codex` read-only sandbox with the shell tool off, `agy`/`grok`
   deny rules and `--tools`); a turn limit where the tool has one and a
   wall-clock limit always; output as JSON. The palaia token in a run is a
   short-lived token for the curator or consolidation profile only.
5. **Restriction check before first use.** For every tool version, the
   helper runs one canary session that asks the tool to run a shell command
   and to write a file. If anything happens on disk, the tool is reported
   as "found, but cannot be confined" and is not offered. (Needed because
   `agy` restricts tools only through permission rules, with an open
   bypass report — google-antigravity/antigravity-cli#1473.)
6. **Logs** each run (tool, duration, outcome, no prompt content) to the
   journal; failures surface in the hub as `doctor.finding`.

## No tool found
palaia shows, per tool, the official install command and the tool's own
headless sign-in (`claude` sign-in on the host, `codex login
--device-auth`, `agy` remote sign-in flow, `grok login --device-auth`)
for the user to run on the server — or for their AI app to run, through
the install skill. palaia never handles the sign-in itself. Then
"Search again". Platforms: all four run on linux amd64 and arm64; Grok
needs glibc ≥ 2.28 (no musl); Claude Code asks for 4 GB RAM.

## API keys
Second choice, labelled as billed per use: Anthropic, OpenAI, Google
Gemini, xAI, and any OpenAI-compatible endpoint (base URL + key, which
also covers a local model server). The hub calls the provider's API
directly — no helper needed, so this works on every install. Keys go
into the hub's secret store, never into config files or logs. A monthly
spending limit (default set during setup) stops runs when reached, from
the token counts the API returns.

## Choosing
- Setup (SPEC-702 "The user decides") shows the detected tools first, each
  with its plan and status, then "Use an API key instead", then "No model —
  don't tidy up".
- Settings › Model shows the same, lets the user switch, and runs `detect`
  again on request.
- The curator's `runner_command` stays as an expert override in config.

## Usage limits
Subscription runs draw from the same limits as the user's own use of the
tool (all four providers). The setup text says so; the default schedule is
at night; a run that hits a limit stops cleanly and tries again at the next
scheduled time.

## Deliverables
1. Host helper (small, no network, systemd unit), installer and Pi image
   integration with the user's consent, socket mount in `run_hub`.
2. `detect` and `run` with the fixed per-tool command lines and the
   restriction check.
3. Hub side: runner abstraction used by SPEC-206 and SPEC-702 (helper tool
   or API provider), short-lived profile tokens, spending limit.
4. Dashboard: model step in setup, Settings › Model, install/sign-in help.
5. Docs: which tools, how to sign in on the server, what palaia never
   touches, what runs cost.

## Acceptance criteria
- [ ] the helper rejects any request that is not `detect` or `run` with a
      known tool; the hub cannot pass flags or commands (test)
- [ ] no palaia file, config, log or database ever contains a tool's
      credentials (test scans the data volume after detect + run)
- [ ] restriction check: a tool configured to allow a shell command is
      reported "cannot be confined" and not offered (test with a fake
      tool)
- [ ] a run gets only palaia's MCP server and a token limited to its
      profile; the token expires after the run
- [ ] fake-tool e2e: detect → choose in setup → curator and consolidation
      sessions run through the helper
- [ ] API-key runner: spending limit stops further runs
- [ ] real-tool smoke tests per tool behind an env flag, excluded from CI

## Open questions for the owner
- Claude subscription use by a self-hosted product (see "Provider terms"):
  offer it by default, offer it with a note, or only via API key?

## Non-goals
Running a model inside the hub container; reusing a tool's credentials
anywhere but in that tool; tools other than the four named (more via spec
change).
