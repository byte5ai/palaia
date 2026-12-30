# How palaia works

The technical overview behind the [README](../../README.md): what is in the box,
how it is put together, and the evidence behind the claims. If you just want to
run palaia, the README's Quickstart is enough; this page is for people who want
to understand it before they trust it.

## What you get, in detail

Grouped by what it does for you, not by what module it lives in. Every item below
ships in `3.1.0-rc10` unless it says it is planned; the full list is in
[`CHANGELOG.md`](../CHANGELOG.md).

### Memory that outlives the session

- **A vault of plain Markdown files you own.** One note per thing, YAML frontmatter,
  wikilinks and backlinks. Obsidian opens it as-is. The format is
  [formally specified](vault-format.md) and pinned by a conformance suite.
- **Every change is a real git commit**, written by the hub with a meaningful message
  (which agent, which client, why). `git log` is your audit trail; `git revert` is
  your undo.
- **Search that finds meaning, not just strings.** Full-text and hybrid text+vector
  recall, graph traversal ("continue where we left off"), and context assembly that
  respects a token budget. Embeddings are optional and local; without them, search
  falls back to text-only instead of breaking.
- **Looking something up costs no model call.** Recall is an index query — full-text,
  vectors, and a rank fusion over the two — not a second AI deciding what to fetch.
  There is no extra API request and no token bill beyond the text you get back, and
  once the local embedding model is downloaded, it keeps working with the network off.
  The model is downloaded once into the hub's data folder (`/data/models` in Docker)
  and loaded from there after a restart; backups leave it out.
  (Filing what an agent learned is the other half, and that one *does* use a model:
  the curator, asynchronously, off the request path.)
- **Temporary memories for one task.** Give a trip, a report or a migration its
  own memory, copy the notes worth keeping into an everyday one when it is done,
  then close it; closing archives the folder, nothing is deleted.
- **A similar-note warning.** Saving a note that closely resembles an existing one
  names that note, so an agent updates it instead of keeping two versions.
- **An inbox and a curator.** Agents drop what they learn mid-work without deciding
  where it belongs; an asynchronous curator files, merges and de-duplicates it.
  Adding knowledge is autonomous; when the curator would rewrite or retire an
  existing note, that becomes a proposal you approve.
- **Tidying up a memory, on your terms.** palaia can merge duplicates, file
  imported notes and mark outdated ones as superseded, as suggestions you approve
  or automatically, only after you answered for that memory (setup, every import,
  Memories › Tidying up). Nothing is deleted, every change is in a journal with
  undo, and palaia refuses any change that would lose a fact, a link or a source
  ([tidy up your memory](../site/docs/src/content/docs/tidy-up.md)).
- **The AI tools you already pay for as the curator's model.** palaia runs Claude
  Code, Codex, Antigravity or Grok Build on your palaia server, signed in with your
  own plan, through a small host helper with no network port. You install and sign
  them in from Settings › AI tools; palaia never reads or stores those sign-ins, and
  each run gets only your memory, for that one run. A tool version that cannot be
  limited this way is not offered. An API key (Anthropic, OpenAI, Google Gemini,
  xAI, any OpenAI-compatible service) with a monthly spending limit is the second
  choice, under Settings › Model
  ([AI tools on your server](../site/docs/src/content/docs/ai-tools.md)).
- **Bring the memory you already have.** Tell any connected AI "bring my old memory
  into palaia" (German: "Hol mein altes Gedächtnis nach palaia"): it asks which tools
  held it, shows a preview and imports on your go; setup asks about it once at its
  end. 38 sources: memory files of AI tools (Claude Code, Codex, Gemini CLI, Cline,
  Cursor, OpenClaw with its memory-wiki and Knowledge vaults, Hermes Agent, Letta),
  memory tools and services (palaia v2, basic-memory, MemPalace, Mem0, Zep, Graphiti,
  Supermemory, Honcho, Hindsight, OpenViking, Holographic, Letta agent files,
  OpenClaw's LanceDB memory and standing intents; where a service needs a key, a
  short export script runs on your own computer, or you connect palaia directly), what
  claude.ai, ChatGPT and Gemini remember (through a prompt you paste there), note
  apps (Obsidian, Logseq, Foam, Dendron, Joplin, Evernote, Roam Research, Notion,
  Bear, Apple Notes) and any Markdown folder. The same import runs through the AI's
  own tools (an import session takes a whole library in batches), the dashboard
  (Memories › Import, exports of several GB uploaded in pieces) and `palaia import`.
  Nine of them need no export: from basic-memory, MemPalace's facts, Hindsight,
  Honcho, Mem0's hosted service, OpenViking, Roam, Supermemory and Zep, palaia reads
  everything itself once you connect it there, with a sign-in or an access key, and
  changes nothing in them.
  An import from the dashboard or an import session is a job of the hub: it goes on
  with the chat or browser closed and after a restart picks up where it stopped,
  without importing anything twice. It only adds, and running it again brings only
  what is new: an item that keeps its own id in the tool (a Notion page, a Mem0
  memory) is recognised after you renamed or moved it, and one whose text changed is
  listed with the note to update, never written twice. When the files could come from more than one tool, it asks which one you
  mean; the report lists every file it did not read. Attachments are not imported
  yet. Machine-extracted memories (chat apps, MemPalace facts, memory services such
  as Mem0 and Zep) land in the inbox for the curator
  ([bring your existing memory](../site/docs/src/content/docs/bring-your-memory.md),
  [mappings](import-mappings.md)).
- **Skills that teach your tools to save and look things up on their own**, so you
  stop having to ask every time. Every memory connection offers the main skill,
  `palaia-memory`, as an MCP prompt, with nothing to install; the Claude apps get it
  as a ZIP from the AI apps page, and Claude Code installs all of palaia's skills as
  one plugin (`/plugin marketplace add byte5ai/palaia`)
  ([the palaia skill](../site/docs/src/content/docs/skills.md)).
- **The same memory habits for every app, and answers about palaia itself.** Each
  connection tells the app in a few short lines to check its memory first, save as it
  goes and update a note instead of writing a second one, and lets it look up
  palaia's own docs for the version you run.
- **Rules for your agents, at the start of every session.** The Agent rules page
  keeps the rules your agents must follow, per app and per project, with versions;
  each app gets them once when a session starts, through its hook, its instruction
  file or the server's instructions. AGENTS.md, CLAUDE.md and GEMINI.md, and the
  apps' hooks, are written once in palaia and kept in sync on your computers by the
  `palaia` program ([Agent rules](../site/docs/src/content/docs/agent-rules.md)).
- **A status check on every connection** (`memory_status`): an agent can see which
  memories it may read and write, and how search works, instead of guessing that
  its memory is unavailable.
- **Know whether your tools actually use it.** The AI apps page shows, per tool,
  how often it looked something up and saved something over the last seven days,
  and flags a tool that saves without looking anything up first. Only counts are
  kept. AI apps › Manage palaia shows each connection's last request, for apps that
  sign in with your palaia account and for access keys alike.

### Connect every AI tool, once

- **One MCP endpoint** for Claude Code, Claude Desktop, claude.ai, ChatGPT, Codex,
  Gemini/Antigravity CLI, Grok, LM Studio, and anything else that speaks MCP. Each
  has its [own connect guide](../site/docs/src/content/docs/connect/clients/).
- **A one-click desktop bundle (MCPB).** Download, click, connected. No address to
  type, no token to paste.
- **Real auth, not a shared secret.** Sign in with GitHub, Google or any OIDC
  provider, plus a full OAuth 2.1 authorization server (dynamic client registration,
  PKCE, token rotation), plus per-client tokens for tools that don't do OAuth.
  An app can also sign in with its published client identity, as Claude and ChatGPT
  do by default (the ChatGPT sign-in is not yet checked with ChatGPT
  itself).
- **Claude Code signs in with your palaia account.** With cloud access on, its connect
  page gives one paste for every folder and a browser sign-in, with no key to copy,
  and says when it is connected; it also offers "Connect again" and "Sign out".
  Without cloud access, the same paste carries an access key. For apps on your
  network, the connect page shows only the next step and one status line; the rest
  is under "More options".
- **ChatGPT desktop without a config file.** The connect panel opens ChatGPT's
  settings and walks through its own **MCP servers › Add server** form: where
  palaia's sign-in runs on an HTTPS address, one pasted address and a browser
  sign-in with your palaia account; otherwise an access key for the tool set you
  pick. It says *Connected* only after ChatGPT used that tool set
  ([ChatGPT](../site/docs/src/content/docs/connect/clients/chatgpt.md); not yet
  run in a signed-in ChatGPT desktop,
  [#1109](https://github.com/byte5ai/palaia/issues/1109)).
- **Per-client tool profiles.** Give your phone's assistant a narrow tool set and
  your desktop everything, from one place, with zero client-side config. Each profile
  is its own endpoint URL.
- **Three access modes (Locked, Cloud, Open)**, chosen in a wizard and enforced in
  code, so how far your memory reaches is a decision you made
  ([modes explained](exposure.md)).

### A marketplace, and automations

- **Install a tool once; every connected AI has it.** A one-click marketplace in
  the dashboard that lists palaia's official add-ons and the ones you add by hand,
  plus support for any [external MCP server](external-servers.md) with its
  credentials in an encrypted store: entered once, never again in a client config
  file. It does not list servers from the public MCP registry (owner decision
  2026-12-12: tens of thousands of entries nobody can find their way through,
  most of them not worth installing); one of those can still be added by hand,
  right on the add-on page by its address.
  A tool that asks for your account instead of a key is signed in to once from
  the dashboard: palaia registers itself with the service, with no palaia service
  in between, continues by itself when the hub has a public address or the dashboard
  is open over HTTPS, keeps the sign-in encrypted and renews it
  ([tools you sign in to](../site/docs/src/content/docs/marketplace.md#tools-you-sign-in-to)).
  An add-on list your server is set up to follow is shown next to palaia's own
  add-ons and marked as such, with a "Not reviewed by palaia" note before the
  install; palaia's own carry no mark, and they show in the dashboard's language. palaia's own add-ons are Browser, Finance, X and,
  as a beta, Phone
  ([add-ons](../site/docs/src/content/docs/marketplace.md)); their catalog is
  loaded online about once an hour and used only if its signature checks out
  against the key built into palaia, so a new add-on version arrives without a
  palaia update. Without internet, or with a catalog that fails the check,
  palaia keeps the last good one or the one in its image and says why
  ([#409](https://github.com/byte5ai/palaia/issues/409)). An installed
  add-on's settings and keys change without a reinstall; a container add-on
  keeps its data, and if it does not start with the new settings, palaia puts
  the old ones back. Removing an add-on keeps its data too, until you delete it:
  installed again, the add-on finds it.
- **A browser for your AI.** palaia's first own add-on, in the bundled catalog: a
  real browser your AI apps share, signed in to your websites. You sign in once on
  its screen in the dashboard, choose whether it may open every website or only the
  ones you list (the browser enforces the list), and everything it reads reaches
  your AI labelled as third-party content, not instructions
  ([the browser](../site/docs/src/content/docs/marketplace.md#the-browser)).
- **Finance for your AI.** palaia's second own add-on, in the bundled catalog:
  prices, history and indicators for stocks, ETFs, currencies and crypto from
  market data services you choose, plus your portfolio and watchlists, kept on your
  palaia host, and read-only access to German bank accounts and depots as a beta
  ([finance](../site/docs/src/content/docs/marketplace.md#finance)).
- **X research and publishing.** Connected apps can read posts and profiles,
  search with source links and publish standalone posts you approve on your
  own device ([X](../site/docs/src/content/docs/marketplace.md#x)).
- **Add-ons in their own containers.** An add-on that comes as a container image
  runs in a container of its own, pinned to the build you agreed to, with its own
  storage and network and no open port. A separate add-on helper starts and stops
  these containers; palaia itself has no access to Docker
  ([ADR-008](../decisions/008-addon-container-runtime.md)).
- **API keys your agents use without holding them.** Settings › Credentials keeps
  the keys for the services your agents call. You enter a key once and choose which
  AI app connections and computers may use it and where it may be sent; palaia puts
  it into each request on the way out, with rules, daily limits and a history of
  every use. Computers sign in once with the small `palaia` command for macOS,
  Linux and Windows (Settings › Devices), and `palaia run -- <command>` gives any
  script a stand-in value instead of the key. Credentials, devices and the
  backup password need the dashboard sign-in turned on
  ([credentials](../site/docs/src/content/docs/credentials.md),
  [how the gateway works](credential-gateway.md)).
- **An event bus with a rules editor.** A new note, a capture, a message, an idle
  session: hook any of it to webhooks, notifications, tool runs or memory writes
  ([events](events.md)). An automation can also start a palaia agent, send a
  messenger message or hand the event to an agent outside palaia: a Claude Code
  routine, a Claude Managed Agent, a ChatGPT workspace agent or any web service,
  set up once as a target with its token kept in palaia's secret store (this needs
  the dashboard sign-in turned on), limited per hour and retried only where a retry cannot run the agent twice
  ([agent targets](../site/docs/src/content/docs/automations.md#agent-targets)).
  Recall is not on the bus — retrieval happens when an agent
  calls the `recall` tool, and emits no event today.
- **An SDK for add-on authors**, with local testing and a submission flow
  ([`sdk/`](../sdk/README.md)).

### Agents that can find and hand off to each other

- **A session directory.** One AI session can discover another already working on
  something related, by what it's doing, never by a hardcoded name.
- **Telegram, managed by the hub.** Messages to your bots are routed per bot and
  chat to an agent session, a running Claude Code session (through the
  `palaia-channel` plugin, which Claude Code loads with its development-channels
  flag or an organisation's allowlist), a palaia agent, a note in memory, or an
  event that can start an automation, or to an agent target outside palaia, whose
  answer comes back into the chat where it gives one; agents reply only where you
  allowed it. A rule can name the people it accepts messages from, and those
  people can approve a Claude Code session's tool use from the chat.
  Bots, routing and send permissions are set up on the dashboard
  ([Telegram](telegram.md)).
- **palaia agents.** Small helpers that run on your palaia server on a schedule,
  on an event, on a Telegram message or by hand. Each has its own memory, only the
  tools you give it, limits on run time, runs, model turns, spending and messages
  per day, and a run journal; it never gets palaia's admin tools. Your AI app sets
  one up after you confirm a plain summary; optional script steps run in a
  locked-down container. With the messenger, an agent gets its own handle
  (`agent-<name>`) that your AI apps write to; it answers only whoever wrote
  ([palaia agents](../site/docs/src/content/docs/palaia-agents.md)).
- **Structured messages between sessions**, including a `handoff` type that carries a
  reference *into memory* instead of duplicating the text ([messenger](messenger.md)).
  A Claude Code session started with `palaia-channel` gets its messages the moment
  they arrive; a message counts as read only once Claude answered it or marked it
  read.
- **Skills that make tools check their inbox and hand off work unprompted**, plus a
  team screen showing who is doing what.

### Operations you can live with

- **A real dashboard.** Setup wizard, memory explorer, per-client connect pages,
  marketplace, profile editor, health, and a command palette (Ctrl+K / ⌘K) that
  reaches every page and finds a note in any memory. Panels in the chat (status, review
  queue, add-ons, agents at work, scratchpad) cover the everyday checks without a browser tab.
- **Five languages.** The page that joins a server to your tailnet, the first-run
  setup, the whole dashboard, the hub's own sign-in and consent pages and the texts
  the hub sends (errors, start-up problems) follow the browser's language: English,
  German, Spanish, French or Italian (English for any other). The dashboard sends
  its language as `Accept-Language`; the hub's texts follow that header (issue
  #718). The docs site comes in the same five languages, with the dashboard's own
  words for its buttons and menus, and `about_palaia` answers in the language the
  AI app asks for (issue #746).
- **An installer that moves aside for what already runs.**
  `curl -fsSL https://get.palaia.ai | sh` sets up Docker, Tailscale and the hub on a
  new server or one in use. It shares Docker and the server's Tailscale connection
  and name, never stops, resets or deletes anything else, stops with a free port to
  use when palaia's is taken, and says at the end whether the other services are as
  before. A container named like palaia's that palaia did not start is never
  removed: the install stops before any change and gives the one command that
  solves it.
  `PALAIA_CHECK=1` only looks, `PALAIA_FRESH=1` backs palaia's data up and starts
  from scratch, and `PALAIA_TS_HOSTNAME` names palaia in the tailnet
  ([install](../site/docs/src/content/docs/install.md#on-a-server-that-already-runs-other-things)).
- **Install from an ordinary Claude chat.** The palaia setup extension for Claude
  Desktop (`palaia-setup.mcpb`, attached to each release) lets Claude check your
  server, start the installer and follow it until the setup page's address and
  code show. It can run only palaia's check, its installer and a read of the
  install's log, and your server password stays in your computer's secure storage
  ([the setup extension](../site/docs/src/content/docs/install.md#from-a-claude-chat-the-setup-extension)).
- **A new server secured after one question.** When the check finds a server that
  ran nothing before, the AI-guided setup asks once and then sets up your own login
  with your key, switches password logins off, turns on automatic security updates
  and fail2ban, and a firewall that lets in only SSH and Tailscale; the AI tools'
  helper runs under palaia's own user. SSH stays reachable by key unless you choose
  to close it, and closing it is undone after 10 minutes unless a login over
  Tailscale confirms it. A server set up before stays as it is
  ([a new server](../site/docs/src/content/docs/install.md#a-new-server)).
- **One-click backup** of the entire hub home, and a documented offline restore
  ([backup & restore](backup-restore.md)). Backups can also run **on a schedule**
  into folders you name, shown under Settings › Backups, readable only by you from
  their first byte and on the disk before older ones are deleted, and a memory can
  be **pushed to a git repository** you own (notes only, never keys).
- **Backups encrypted with your password.** Set a backup password under
  Settings › Backups and every backup, downloaded, scheduled or written with
  `palaia backup`, is encrypted with it; a copied file is useless without it.
  `palaia restore` (or the free `age` tool) opens it
  ([backup & restore](backup-restore.md)).
- **Crash-safe state.** palaia's own files (settings, tool sets, installed
  add-ons, import jobs, the git copy of a memory, a computer's sign-in) change all
  at once or not at all. A change that a crash, a full disk or a power cut stops
  halfway is undone or finished at the next start, and a restore or fresh start
  cut off midway never leaves a mix of old and new data. A damaged state file is
  left alone and named, with what to do.
- **A health check for the whole hub.** `palaia doctor` checks memories,
  search, connected tools, configuration and storage, says what to do about each
  finding, and with `--fix` performs the repairs that cannot lose anything.
- **Smart Nudges.** Short, rule-based hints attached to a memory tool's answer when
  something deserves attention, for example a search that ran on keywords only, a
  new note that resembles an existing one, or a note the hub's start-up check found
  a problem with (a link to a renamed note, a duplicate address, a file `edit` cannot
  change).
- **Updates from the dashboard.** You choose "Releases only" or "Test versions too";
  the dashboard checks for the newest version on that choice, and on installer and
  Raspberry Pi installs updates palaia with one click. Every other install gets the
  one command for its kind, ready to copy
  ([updates](../deploy/README.md#updates-spec-501)).
- **One network route for everything palaia runs.** Under Settings › Network
  route, palaia, each add-on and each AI tool on the server (with its sign-in and
  installer) go out over this server's connection, a proxy (HTTP or SOCKS5) or an
  exit node of your Tailscale network, server-wide or one by one. Addresses in
  your own networks stay direct, nothing set to a route falls back to the
  server's own connection, and the page shows per part whether its route works
  and which address it leaves through
  ([network route](../site/docs/src/content/docs/network-route.md)).
- **Let your AI manage palaia.** An AI app you allow can do what the dashboard does
  over the connection it already has: updates, settings, backups, memories, access
  keys, add-ons. Risky changes come back as a preview first, and Settings › Activity
  lists every call ([manage palaia](../site/docs/src/content/docs/manage-palaia.md)).
- **A hardened container.** Non-root, all capabilities dropped, read-only filesystem,
  `no-new-privileges`. The flags in the README's Quickstart are the real, tested
  configuration, the same ones the install script and compose file use.

## The two claims, and the evidence

Both of palaia's core claims are proven end to end by tests that run a real hub over
a real socket.

**1. Install a tool once; every AI already has it.** One marketplace install call,
two clients with completely different credentials, on two different profiles, zero
client-side configuration on either: both list the new tool and both can call it.
Evidence: [`test_spec308_phase3_gate.py`](../server/tests/e2e/test_spec308_phase3_gate.py),
written up in [client-matrix-results §7](client-matrix-results.md).

**2. What one tool learns, the next one already knows.** From an empty hub: the
wizard runs, a vault is created, a real client connects over OAuth and writes a
fact, and a second client on a different credential recalls that exact fact. Under
13 seconds, twice in a row, with no reconfiguration in between.
Evidence: [`test_spec506_phase5_gate.py`](../server/tests/e2e/test_spec506_phase5_gate.py),
written up in [client-matrix-results §9](client-matrix-results.md).

To be honest about the edges: those runs use a real client CLI and a real scripted
MCP client, not a phone and not a second vendor's binary. The hub's protocol surface
is not client-specific, but the phone-shaped and second-vendor-shaped versions of
these demos are owner tasks still open. Every such gap is listed, by name, in
[client-matrix-results](client-matrix-results.md) rather than glossed over.

## Architecture

```mermaid
flowchart LR
    C["AI clients<br/>desktop · CLI · web · phone"]
    subgraph HUB["palaia hub: one host, one endpoint"]
        GW["MCP gateway<br/>streamable HTTP + OAuth 2.1"]
        MEM["Memory engine"]
        MSG["Messenger &amp;<br/>session directory"]
        STORE["Marketplace &amp;<br/>add-on manager"]
        UI["Dashboard"]
    end
    VAULT[("Markdown vault<br/>git-versioned")]
    IDX[("SQLite index<br/>FTS + vectors<br/>rebuildable")]
    UP["Add-ons &amp; external<br/>MCP servers"]

    C -->|one connection each| GW
    GW --> MEM & MSG & STORE
    GW --> UP
    MEM --> VAULT & IDX
```

The parts worth knowing before you read code:

- **One hub, one endpoint.** The gateway aggregates built-in tools, installed add-ons
  and external MCP servers behind a single streamable-HTTP endpoint per profile
  (`/mcp/<profile>`), so the URL a client connects to already selects its tool
  surface. Names are namespaced and user-renamable; an agent must be able to pick
  the right tool from the surface alone.
- **Files are the source of truth.** The vault is plain Markdown + YAML frontmatter
  in a git repository. Writes go to disk synchronously; there is no
  accepted-but-not-yet-persisted state. Crash safety comes from git and atomic
  writes, not from a custom WAL. palaia's own state files (settings, tool sets,
  installed add-ons, jobs) change through one mechanism: written aside, checked,
  put in place, and a change of several files undone as a whole from a short
  journal if it was cut off ([SPEC-707](../specs/SPEC-707-crash-safe-state.md)).
- **The database is derived, and disposable.** A per-vault SQLite index (full-text +
  `sqlite-vec` vectors) is rebuilt from the vault on every start. Delete it and
  nothing is lost. A known trade-off is documented rather than hidden: metadata
  filters on a vector query are applied after the KNN step, so a heavily filtered
  query over-fetches before filtering ([MASTERPLAN §5.1](../MASTERPLAN.md)).
- **Auth is real.** OAuth 2.1 with dynamic client registration and PKCE, IdP sign-in
  (GitHub / Google / OIDC), and per-client bearer tokens for clients that can't do
  OAuth. Scopes are enforced hub-side; a client only ever sees what its token allows.
- **Exposure is an explicit mode.** Locked / Cloud / Open change what is reachable and
  what sign-in is mandatory, enforced at config-load, wizard and request time
  ([exposure](exposure.md), [threat model](security/threat-model.md)).
- **Vaults are physically isolated.** One vault with scopes, or many fully separate
  ones (work / personal / a project): a search in one can never surface another's
  content.

Go deeper: [`MASTERPLAN.md`](../MASTERPLAN.md) is the source of truth for scope and
design; [`decisions/`](../decisions/) holds the ADRs; [`specs/`](../specs/) holds the
executable SPECs (one SPEC = one branch = one PR); [`README.md`](../README.md) has
the dev setup, test and lint commands.

## When to use it, and when not to

**Reach for palaia if** you use two or more AI tools and are tired of configuring the
same MCP server in each of them; if you want your AI's memory to be files you own on
hardware you control; if you self-host already and want an appliance rather than a
weekend project; or if you want agents on different machines and different providers
to be able to hand work to each other.

**Look elsewhere if** you use exactly one AI tool and its built-in memory is enough
(palaia's whole point is the second tool); if you want a hosted service with no
server to run, because palaia is self-hosted by design and there is no cloud version;
if you need a chat UI or an agent framework, because palaia hosts no models and its
own agents are small, limited helpers, not a framework to build on; or if you need a workflow from the
[v2 feature list](migrate-from-v2.md#what-v3-doesnt-have-yet) that v3 hasn't
carried over yet. That table is kept honest, so check it before you move.

## Day-2 operations

**Update.** The dashboard shows an "update available" banner. Installs made with the
installer or the Raspberry Pi image update with its **Update now** button; every other
install gets the one command for its kind, ready to copy. For the `docker run` install
that is:

```bash
docker pull ghcr.io/byte5ai/palaia:stable
# only once the download worked:
docker rm -f palaia palaia-addons
# then both `docker run` commands from the README's Quickstart, unchanged
```

With Compose, `palaia update --channel stable --file docker-compose.yml` rewrites
the pinned tag, then `docker compose pull && docker compose up -d`. Details and the
channel semantics: [`deploy/README.md`](../deploy/README.md#updates-spec-501).

**Back up first.** "Back up" in the dashboard streams a `tar.gz` of the whole hub
home: config, every vault including its git history, OAuth keys, the encrypted secret
store, tokens, hooks and automations. With a backup password set, it is an encrypted
`.zip` instead. Or from the host, as a plain copy that no backup password
encrypts:

```bash
docker run --rm -v palaia_home:/data -v "$(pwd)":/backup alpine \
  tar czf /backup/palaia-backup.tar.gz -C /data .
```

What is in the archive, what is deliberately left out, and how to restore offline:
[backup & restore](backup-restore.md).

**Coming from palaia v2?** One command imports your existing store into a v3 vault,
entry by entry, with provenance preserved. It only ever *reads* your v2 install, so
rolling back means deleting what it wrote. Read
[Moving from palaia v2 to v3](migrate-from-v2.md) first, especially the table of
what v3 does not carry yet.

**Something wrong?** [Troubleshooting](../site/docs/src/content/docs/troubleshooting.md)
covers the common ones; otherwise [open an issue](https://github.com/byte5ai/palaia/issues).

## palaia v2 (maintenance mode)

palaia v2, the Python package at the repository root (a memory system built primarily
for OpenClaw), is stable, still installable, and still supported. It is in
maintenance mode: no new features, but critical hotfixes (security, data loss, a broken
release) land on the
[`v2-maintenance`](https://github.com/byte5ai/palaia/tree/v2-maintenance) branch, and
`v2.x.y` tags are cut from there.

```bash
pip install "palaia[mcp,fastembed]"
palaia init
```

Its documentation is unchanged and still current:
[Getting started](../../docs/getting-started.md) ·
[CLI reference](../../docs/cli-reference.md) ·
[Configuration](../../docs/configuration.md) ·
[MCP server](../../docs/mcp.md) ·
[Multi-agent](../../docs/multi-agent.md) ·
[Architecture](../../ARCHITECTURE.md) ·
[Changelog](../../CHANGELOG.md) ·
[PyPI](https://pypi.org/project/palaia/)

Nobody is being pushed off it. When you are ready, the
[migration guide](migrate-from-v2.md) covers what carries over, what changes, what
is missing, and how to roll back.
