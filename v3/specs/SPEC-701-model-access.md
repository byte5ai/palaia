---
id: SPEC-701
title: Model access — AI tools on the host first, API keys as the alternative
phase: 7
depends_on: [SPEC-206, SPEC-501, SPEC-601]
model: opus-5
effort: high
status: ready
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
  to the unmodified `claude` on the host themselves, and the helper only
  calls `claude -p` there. That is the documented headless use of Claude
  Code with the user's own subscription (owner decision 2026-12-09: Claude
  is offered like the other tools; palaia "darf und soll keine
  Zugangsdaten zu Anthropic-Subscriptions speichern, sondern lediglich
  claude -p aufrufen, wenn lokal auf dem Host ein Claude mit Subscription
  besteht").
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
   - `install`: run the tool's official installer (see "Install and sign
     in from the dashboard").
   - `login`: start the tool's own sign-in command in a terminal and
     connect it to the dashboard (same section).
   The command line for each tool is **fixed in the helper**, not sent by
   the hub; the hub chooses only the tool (and, for `run`, the prompt).
   Adding an operation (e.g. the update action of issue #783) needs a spec
   change.
4. **Each run is confined:** an empty working directory; only palaia's MCP
   server (per-run config where the tool supports it — `claude
   --strict-mcp-config --mcp-config`, `codex -c mcp_servers.…`; a
   dedicated config entry otherwise); built-in tools off (`claude --tools
   ""`, `codex` read-only sandbox with the shell tool off; `agy` has no
   `--tools` flag, so it runs a per-run custom agent with an empty tool
   list plus deny rules for commands, file writes and web access in a
   per-run settings file, with only palaia's MCP server allowed; `grok`
   gets `--tools`/`--disallowed-tools`, deny rules, its own sandbox
   profile and a palaia-owned `GROK_HOME`, because it has no per-run MCP
   config); a turn limit where the tool has one and a wall-clock limit
   always; output as JSON. The palaia token in a run is a
   short-lived token for the curator or consolidation profile only.
5. **Restriction check before first use.** For every tool version, the
   helper runs one canary session that asks the tool to run a shell command
   and to write a file. If anything happens on disk, the tool is reported
   as "found, but cannot be confined" and is not offered. (Needed because
   `agy` and `grok` restrict tools only through config files and
   permission rules whose effect shows only in a run: in `agy` some tools
   stay available even with an empty tool list (`manage_task`,
   google-antigravity/antigravity-cli#1015), and old tool names in a
   custom agent's tool list also unlock the new ones
   (google-antigravity/antigravity-cli#1473, a naming bug, not a bypass
   of deny rules).)
6. **Logs** each run (tool, duration, outcome, no prompt content) to the
   journal; failures surface in the hub as `doctor.finding`.

## Install and sign in from the dashboard
The user should not need a terminal or know any command. The pattern is
Orca's (read from Orca's runtime on 2026-12-09): a table per tool with its
official installer, its sign-in command for a remote machine and its status
command; Orca runs the tool's own sign-in in a terminal and only shows what
the tool prints. The tool stores its own credentials; Orca — and palaia —
never reads them.

| Tool | Status | Sign-in on a server | Official installer |
|---|---|---|---|
| Claude Code | `claude auth status` | `claude auth login` | `curl -fsSL https://claude.ai/install.sh \| bash` |
| Codex | `codex login status` | `codex login --device-auth` | `curl -fsSL https://chatgpt.com/codex/install.sh \| sh` |
| Grok Build | probe run | `grok login --device-auth` | official installer from docs.grok.com |
| Antigravity | probe run | `agy` remote sign-in flow (prints a link, asks for the code) | `curl -fsSL https://antigravity.google/cli/install.sh \| bash` |

The helper keeps this table (installer URLs and commands are checked
against the vendors' docs by a CI probe, in every CI batch before a release
and on every pull request that changes the table, so a changed URL shows up
as a failing check, not as a broken button).

Settings › AI tools (and the model step of the setup) shows one row per
tool:
- **Not installed** → *Install*: the helper runs the official installer as
  the helper's user; the dashboard shows the output live and then runs
  `detect` again.
- **Installed, not signed in** → *Sign in*: the helper starts the tool's
  sign-in command in a pseudo-terminal; the dashboard shows it in a small
  terminal panel and sends the user's typing back to it. Links the tool
  prints become buttons, a device code is shown large with a copy button
  ("Open the link, enter this code"). When the command ends, `detect` runs
  again and the row turns to "Signed in". palaia never parses, stores or
  logs what passes through this terminal; it is open only for an
  administrator's dashboard session, runs only that one command (never a
  shell) and closes after 15 minutes at the latest.
- **Signed in** → plan and sign-in end where the tool's own status command
  reports them; *Sign out* runs the tool's sign-out command.
- **Found, but cannot be confined** → shown greyed out with the reason.

The install skill can do the same steps for a user who sets palaia up
through their AI app. Platforms: all four run on linux amd64 and arm64;
Grok needs glibc ≥ 2.28 (no musl); Claude Code asks for 4 GB RAM — the row
says so before installing on a smaller machine.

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

## Amendment 2026-12-10: the helper's user on a secured server (issue #823)

Owner, issue #823 item 3: palaia's own services do not run as the
provider's account; they get a system user of their own. On a server whose
securing palaia started (SPEC-605 amendment 2026-12-10, `/etc/palaia/hardening`
has a stage), the installer runs the helper as the system user
`palaia-tools` on that run and every later one, whoever ran it, and moves a
helper an earlier run gave another user. Tools are installed and signed in
from the dashboard into that user's home. Elsewhere "The host helper" point 1
stands: the user who installed palaia, or `palaia-tools` when only root did.

Moving a helper that already ran (issue #826): the tools' sign-ins stay in
the earlier user's home, which palaia never reads or copies, so they do not
come along. The installer installs every tool it finds in that home
(`~/.local/bin`, `~/.grok/bin`) again for `palaia-tools`, with the same
official installer as the dashboard's Install (`palaia-tools-helper.py
install <tool>`, at most 5 minutes each); a tool in a system folder is found
by both users. It leaves `/var/lib/palaia-tools/moved` (`from=<user>`,
`tools=<names>`), names the tools to sign in to again at the end of its run,
and the dashboard says the same: Settings › AI tools lists the tools of that
note not yet installed or signed in, and the Overview links there until the
person dismisses it. A later run that gives the helper a person's account
again removes the note.

## Amendment 2026-12-21: the network route (issue #1242)

The AI tools, their status, sign-in and installer follow the owner's network
route (SPEC-709). Helper protocol 1.1.0: `detect`, `run`, `install` and
`login` take a required `route` key; the helper sets the proxy variables
(and `NODE_USE_ENV_PROXY=1`) in the tool's environment and confines each
process it starts with Landlock to TCP connections to the route's port,
palaia's own MCP port and port 53. The new op `route_check` tells whether the
route works under that confinement and whether a direct connection is
blocked; `detect` reports whether the confinement is available. The unit
keeps `NoNewPrivileges=yes` and gets no network deny of its own: the
confinement is per process, so the helper's own traffic is unchanged. A
hub talking to a 1.0 helper sends no route only while the request's tools
are on `direct`; a routed request is refused with "update palaia" and starts
nothing.

## Deliverables
1. Host helper (small, no network, systemd unit), installer and Pi image
   integration with the user's consent, socket mount in `run_hub`.
2. `detect` and `run` with the fixed per-tool command lines and the
   restriction check.
3. Hub side: runner abstraction used by SPEC-206 and SPEC-702 (helper tool
   or API provider), short-lived profile tokens, spending limit.
4. Dashboard: model step in setup, Settings › AI tools with install,
   sign-in terminal panel and sign-out, Settings › Model.
5. Docs: which tools, how to sign in on the server, what palaia never
   touches, what runs cost.

## Acceptance criteria
- [ ] the helper rejects any request that is not `detect`, `run`,
      `install` or `login` with a known tool; the hub cannot pass flags or
      commands (test)
- [ ] sign-in from the dashboard with a fake tool that prints a link and a
      device code: link and code appear as buttons, typed input reaches the
      tool, the row turns to "Signed in", and nothing of the session lands
      in palaia's data, logs or database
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

## Non-goals
Running a model inside the hub container; reusing a tool's credentials
anywhere but in that tool; tools other than the four named (more via spec
change).
