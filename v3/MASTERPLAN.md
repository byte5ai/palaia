# palaia v3 — Masterplan

> **Living document.** This is the source of truth for palaia v3 scope, architecture,
> and roadmap. Scope changes go through PRs that update this file. Decisions are
> recorded in [`decisions/`](decisions/), supporting research in [`research/`](research/).
>
> Version 0.1 — 2026-08-22 — owner: cwendler (byte5)

---

## 0. TL;DR

**palaia v3 is Home Assistant for AI.** A self-hosted, open-source hub that gives all
of a user's AI systems — Claude, ChatGPT/Codex, Antigravity, Grok, local LLMs — one
shared memory, one central toolbox, and one way to talk to each other.

Install it once on any Linux box (or laptop) the way you'd install Home Assistant:
one command, then everything happens in a friendly web UI. Every AI client connects to
**one endpoint** instead of being configured tool-by-tool. What one agent learns, every
agent knows. Tools are installed once, in palaia, and appear everywhere.

v3 is a ground-up rewrite. v2 (a memory system primarily for OpenClaw) remains
available and hotfix-able on the `v2-maintenance` branch; its best concepts live on
in v3 (see [research/palaia2-feature-inventory.md](research/palaia2-feature-inventory.md)).

## 1. The Problem

AI power users today run **N clients × M tools**, and every cell of that matrix is
manual work:

- **Configuration sprawl.** Every MCP server must be configured in every client —
  Claude Desktop, Claude Code, ChatGPT, Codex, each IDE — with its own JSON/TOML
  syntax, its own credentials, its own update cycle.
- **Memory silos.** Each provider remembers (at best) its own conversations. Nothing
  learned in Claude reaches Codex. Nothing survives a provider switch. The user's
  accumulated context is scattered and mostly lost.
- **Blind, mute agents.** Concurrent agent sessions don't know each other. They
  duplicate work, collide on files, and cannot hand anything off — across providers
  there is no channel at all.
- **Expert-only self-hosting.** Existing building blocks (memory servers, MCP
  gateways, agent platforms) assume a terminal-native user. Nothing in this space has
  had its "Home Assistant moment": the appliance that made a hard domain accessible.

palaia v3 collapses N×M to **N+M**: each client connects once to palaia; each tool is
installed once in palaia. The hub does the rest.

## 2. Target Users

| Persona | Situation | What palaia gives them |
|---|---|---|
| **The multi-AI power user** (primary) | Uses Claude Code *and* Codex *and* a desktop chat app daily; pays for 2–3 subscriptions | One memory across all of them, tools configured once, phone access to the same brain |
| **The self-hoster / homelab user** | Runs Home Assistant, Umbrel or a NAS; comfortable installing apps, allergic to config files | An appliance-grade install, a beautiful dashboard, everything manageable in the browser |
| **The AI-heavy small team** (secondary) | 2–10 people, shared projects, agents working in repos | Shared team memory with scopes, an agent directory, observable agent-to-agent handoffs |
| **The tinkerer / developer** (ecosystem) | Builds MCP tools and skills | An add-on SDK and a store that puts their tool in front of users with one click |

Explicit **non-goals**: palaia is not a chat UI, not an LLM host (it doesn't run
models), not an agent framework (it doesn't orchestrate reasoning), not a vector-DB
product, and not a cloud service (local-first; optional relay is a later, separate
decision).

## 3. Product Pillars

### P1 — Memory (the core)
A shared, human-readable, git-versioned knowledge vault, served to every client via
MCP. The best concepts of palaia v2 (hybrid search, scopes, decay-ranked recall,
auto-capture, dedup, doctor), basic-memory (Markdown-first knowledge graph, Obsidian
compatibility, files as source of truth) and mcp-hub (inbox + curator: agents drop,
a job curates) — reimplemented clean-room where licensing demands it
(see [ADR-002](decisions/002-clean-room-licensing.md)).

### P2 — Gateway ("configure once, use everywhere")
One MCP endpoint that aggregates everything behind it: palaia's built-in tools,
installed add-ons, and external MCP servers the user connects. Central auth, central
credential storage, per-client tool profiles. palaia sits as the layer between MCP
servers and AI clients — the multiple-setup problem disappears.

### P3 — Marketplace (the app store)
Browse, install, update and configure MCP tools and agent skills from the dashboard —
one click, no shell. Sources: a curated palaia add-on store and manual custom
entries (the official MCP registry is no source since 2026-12-12, see §5.3). Like
Home Assistant's add-on store, this is what turns a tool into a platform.

### P4 — Agent Directory & Messenger
Sessions become visible: what each agent is working on, where it runs, which model,
how long idle. On top of that, a cross-host, cross-provider messenger with
*structured* messages — designed so agents actually use it, and don't waste tokens
chatting (see §5.4).

### P5 — Stash
Cross-session cache for structured data (an existing in-house tool, integrated as a
built-in): intermediate results, handoff payloads, expensive computations — with TTL
and size discipline, separate from long-term memory.

### P6 — Automations & Hooks
An event bus over everything (memory written, message received, session idle, add-on
updated…) with user-defined reactions — webhooks, notifications, tool runs, memory
writes. Home Assistant's automation model, applied to AI infrastructure. This is a
gap in every comparable tool (basic-memory has no hooks at all).

### P7 — Dashboard
The face of the product and the primary interface: onboarding wizard, memory explorer
with graph view, "connect a client" flows, marketplace, session/message observability,
automations editor, health (doctor) and one-click updates. Home-Assistant-inspired,
but deliberately **smarter, more intuitive and less sprawling**: one home screen that
answers "is everything healthy, and what happened?" at a glance; task-oriented
navigation instead of entity lists; progressive disclosure (advanced settings exist,
but never in the way); live state everywhere (event-stream-driven UI, no reload
buttons); and no config-file editing as a required path, ever. Beautiful, calm,
legible. **The visual language is "Simplicity is king"** (owner decision,
2026-10-23, replacing Lume): one font family, one brand colour, one primary
action per view, status as word plus colour, the same tokens for dashboard,
docs and website (`v3/docs/design/system.md`, `v3/design/tokens.json`). Prior art studied:
samanhappy/MCPHub (group endpoints, per-group visibility, semantic tool routing)
and ravitemer/mcp-hub (REST management API + unified endpoint, SSE live events,
registry-backed marketplace — and no dashboard, which is exactly palaia's
opening).

## 4. UX Doctrine

These rules bind every feature. They are the product's identity; PRs that violate
them are rejected.

1. **The browser is the interface; the shell is the escape hatch.** Anything a user
   must do is possible in the dashboard. CLI exists for admins and automation, never
   as the only path.
2. **Onboarding is "paste one thing".** Connecting a client means pasting one URL
   (or clicking one bundle/deep link) — or, for agentic clients, pasting one prompt
   and letting the agent set itself up (the proven palaia v2 pattern; see
   palaia.byte5.ai). Target: **client connected in under 2 minutes.**
3. **Host install is one step.** One command (or one app-store click on
   Umbrel/CasaOS/NAS) brings up the hub; everything after that happens in the
   browser at `http://palaia.local`. Target: **first memory written within 5 minutes
   of install.** Never OpenClaw-grade setup pain.
4. **Defaults over decisions.** Zero mandatory configuration. Local embeddings,
   sensible scopes, auto-started services, auto-updates (opt-out, not opt-in).
   Every automatic thing is automatic.
5. **Self-healing over error messages.** The doctor concept from v2, elevated:
   continuous health checks surfaced in the dashboard with one-click (or automatic)
   fixes. An error the user must google is a bug.
6. **Beauty is a feature.** The eye eats first: a real design system, dark/light
   themes, live previews, empty states that teach. If it looks like an admin panel
   from 2015, it's not done.
7. **Trust through transparency.** Every automatic action (auto-capture, auto-update,
   agent message) is visible and reversible. Show what the AIs are doing.
8. **MCP Apps are a standing design question.** For every user-facing feature — now
   and in the future — the design review asks: is an in-client app surface (§5.7)
   the right way to deliver this, or at least a sensible addition? The answer may
   well be "no" (and must be for security-sensitive administration), but the
   question is mandatory, so the in-chat experience never lags behind the
   dashboard by accident.

## 5. System Architecture (draft)

> Draft level: enough to plan phases and pick a stack. Each component gets its own
> design doc + ADRs before implementation.

```mermaid
flowchart LR
    subgraph Clients
        CD[Claude Desktop]
        CC[Claude Code]
        CA[claude.ai / mobile]
        GPT[ChatGPT / Codex]
        AG[Antigravity, Grok, local LLM UIs]
    end

    subgraph palaia [palaia hub - one host, one endpoint]
        GW[MCP Gateway<br/>streamable HTTP + OAuth 2.1]
        AUTH[Auth & Identity<br/>local / GitHub / OIDC]
        MEM[Memory Engine<br/>vault + index + recall]
        MSG[Messenger &<br/>Session Directory]
        STASH[Stash KV/cache]
        EVT[Event Bus & Automations]
        STORE[Marketplace &<br/>Add-on Manager]
        UI[Dashboard Web UI]
    end

    subgraph Storage
        VAULT[(Markdown Vault<br/>git-versioned)]
        IDX[(SQLite index<br/>FTS + vectors, rebuildable)]
    end

    subgraph Upstream
        ADD[Managed add-ons<br/>local MCP servers]
        EXT[External remote<br/>MCP servers]
    end

    Clients -->|one MCP connection each| GW
    GW --> AUTH
    GW --> MEM & MSG & STASH
    GW --> ADD & EXT
    STORE --> ADD
    MEM --> VAULT & IDX
    MEM & MSG & STASH & STORE --> EVT
    OBS[Obsidian + git plugin] --- VAULT
```

### 5.1 Memory engine

- **Vault:** a folder tree of Markdown files with YAML frontmatter — Obsidian-opens-it
  compatible by construction. Wiki-links (`[[...]]`) and lightweight semantic markup
  encode a knowledge graph *in* the documents: one entity per file, observations as
  categorized list items, typed relations via `[[wikilinks]]` with forward references
  (linking to entities that don't exist yet). Every note, observation and relation is
  addressable (`memory://` URLs). The basic-memory concept, reimplemented clean-room —
  and unlike basic-memory, **formally specified and versioned** from day one
  (see [research/basic-memory.md](research/basic-memory.md) and a dedicated ADR).
- **Optional structure:** per-type schemas stored as ordinary notes, validating in
  warn-first mode, with schema *inference* from actual usage — structure emerges,
  it is not imposed.
- **Stable identity, referenced values** (two field-tested basic-memory pain points,
  designed out): (a) entity names and link targets must be **volatility-free** —
  versions, dates, statuses belong in observation fields, never in `[[wikilinks]]`
  or titles (`[[OpenClaw]]` + `- [version] 2026.5.7`, not `[[OpenClaw 2026.5.7]]`);
  the format spec enforces it, the doctor flags violations, the curator proposes
  fixes, and a genuine rename rewrites **all backlinks atomically** in one git
  commit. (b) Values shared by several notes are **referenced, not copied**: a note
  embeds another note's field/block (Obsidian-compatible `![[Note#^block]]` syntax,
  renders natively in Obsidian), resolved live at read/recall time — change the
  value at its single source and every referencing note is current, with no
  propagation machinery and no stale copies.
- **Files are the source of truth.** The database is a derived index (SQLite:
  full-text + vector search) that can be dropped and rebuilt from the vault at any
  time. Writes go through to disk **synchronously** (no accepted-but-not-yet-on-disk
  states). This inverts palaia v2's architecture and deletes its hardest parts (custom
  WAL, lock files) — crash safety comes from git + atomic writes + a disposable index.
- **Git-versioned:** the hub auto-commits with meaningful messages (which agent,
  which client, why). The user can inspect and edit the vault in Obsidian with the
  git plugin at any time; external edits are watched and re-indexed live.
- **Recall:** hybrid search (keyword + local embeddings by default), decay-scored
  ranking (v2's proven concept, minus physical file moves), token-budget-aware
  context assembly, scope filters — plus **graph traversal**: "continue where we left
  off" resolves a `memory://` reference and walks its relations with depth and
  timeframe limits, instead of re-searching. Notes can carry **per-model variants**
  of an observation (e.g. a rule phrased differently for different model families);
  recall resolves the most specific applicable variant for the calling agent and
  drops the rest — deterministic and token-frugal (an mcp-hub invention).
  **Known limitation (SPEC-104/SPEC-210):** metadata filters (scope/type/tag/date)
  on a vector or hybrid query are applied *after* the KNN step, not pushed into it —
  sqlite-vec has no join-aware pre-filter — so a heavily filtered query over-fetches
  a generous top-k before filtering rather than searching only the filtered subset.
  Correct, not incomplete: recall never returns an unfiltered hit, but a filter
  narrow enough to exclude most of a large vault's top-k could in principle miss a
  true match outside the over-fetched window. Not yet observed in practice at this
  project's vault sizes; revisit if a future vault's scale makes it real.
- **One vault or many — the user's choice:** everything can live in a single vault
  with scopes, or in multiple fully isolated vaults (e.g. work / personal /
  project X), each with its own name, purpose statement, storage and git history.
  Isolation between vaults is physical, not conventional — an unprompted search in
  one vault can never surface another vault's content. Each vault mounts at the
  gateway as its own clearly named tool family (see §5.2).
- **Scopes & attribution:** every entry carries origin (provider, client, session,
  or human) and scope (private / project / shared). Scopes are enforced by the hub —
  clients only ever see what their token allows.
- **Two write paths — direct and inbox:** agents that know exactly where knowledge
  belongs write structured entries directly. For everything captured *mid-work*, there
  is the **inbox** (a proven mcp-hub pattern): a zero-friction drop target. The agent
  does **not** have to decide where the entry belongs, whether it duplicates or
  should be merged with existing knowledge, or which structural rules apply to the
  target memory area — it drops the information and keeps working.
- **The curator:** an asynchronous, LLM-assisted job that processes the inbox into
  the curated vault — classifying and placing entries, merging with existing notes,
  deduplicating, and conforming them to the target area's schemas. Together with the
  inbox this realizes the promotion ladder (raw → candidate → accepted): agents
  propose memory, the curator (and, when confidence is low, the user via a dashboard
  review queue) accepts it. Proven mechanics from the mcp-hub prototype carry over:
  a minimal **capture contract** (what it concerns / why keep it / the knowledge
  verbatim / provenance — the first two mandatory, everything else optional, so a
  busy agent never has to know vault taxonomy); a hard **two-tier rule** — *adding*
  knowledge is autonomous, but *rewriting, merging or retiring* existing notes only
  ever becomes a review proposal, and applying an approved proposal is a
  deterministic operation with **no model in the loop**; and **verification instead
  of trust** — every curator write must carry the capture's provenance id, the job
  afterwards searches the vault for that id to confirm the knowledge actually
  landed, and only then removes the inbox entry. The curator's limits are enforced
  in code (its tool surface *is* the policy), not in prompt text. Every curator
  action is a git commit — inspectable and reversible. Architecturally, the curator
  is itself a hook-driven automation (§5.6): the first consumer of palaia's own
  event bus.
- **Auto-capture:** provider-appropriate mechanisms (skills, hooks, wrapper prompts)
  let agents save significant knowledge without being told — feeding the inbox, with
  significance scoring and dedup keeping noise down. Always visible, always
  reversible (git).
- **Tool ergonomics:** every MCP tool ships behavior annotations
  (read-only/destructive hints), absorbs common LLM parameter-name misses via
  aliases, and the server serves a model-facing usage guide as an MCP resource —
  the difference between tools agents *have* and tools agents *use*.

### 5.2 Gateway

- **One endpoint, many tools:** built-ins (memory, stash, messenger) plus everything
  the user adds. Namespaced tool names; conflicts resolved by the hub.
- **Named surfaces, user-renamable:** palaia ships sensible default names for every
  tool and connector it exposes, and the user can rename **all of them** in the
  dashboard. With multiple vaults this is not cosmetic but necessary: each vault
  mounts as its own tool family whose names carry the vault identity
  (`work_memory_search`, `personal_memory_write`), and every tool description leads
  with a user-editable one-line purpose ("use this for …"). An agent must be able to
  pick the right memory **from the tool surface alone** — disambiguation is
  declarative, never inferential. (Hard mcp-hub lesson: agents facing several
  identically named memory tool sets guess, and guess wrong.) Renames are sanitized
  to the MCP tool-name charset, and the dashboard warns that connected clients may
  re-prompt for tool approval after a rename.
- **Per-client tool profiles:** a hundred tools in every context window is how you
  ruin an agent. Each connected client gets a profile (default: sensible core set)
  that the user edits in the dashboard — e.g. "Codex gets memory only; Claude Desktop
  gets everything." Profiles are **addressable**: each one is its own endpoint path
  (`/mcp/<profile>`), so the URL a client connects to already selects its tool
  surface — no client-side filtering required (pattern proven by MCPHub's group
  endpoints). Optionally, a profile can enable **semantic tool routing** (the client
  sees a compact search/invoke pair instead of every tool) for very large tool
  collections.
- **Central credentials:** upstream servers' API keys and OAuth grants live in
  palaia's encrypted secret store — entered once in the dashboard, never again in a
  client config file. The same holds for the user's own API credentials: agents,
  scripts and palaia agents call those APIs through palaia, which inserts the
  credential on the way out, so no agent or machine ever holds it
  ([SPEC-705](specs/SPEC-705-credential-gateway.md)).
- **Capability adaptation:** clients differ in MCP feature support; the gateway
  degrades gracefully per client (this is also where new spec features get adopted
  once, for all tools). Protocol stance (revised at the Phase-0 gate,
  per spike SPEC-002): FastMCP 3.x negotiates **MCP 2025-11-25** — 2026-07-28
  statelessness exists only in FastMCP 4.x (beta). Phase 1 therefore ships on
  3.x/2025-11-25, **proven end-to-end with a real Claude Code client in the
  spike**; the move to 2026-07-28 happens when FastMCP 4.x is stable (never a
  beta pin, per ADR-004), isolated behind the gateway seam. Streamable HTTP only
  (SSE is deprecated).
- **Panels inside the clients:** via the **MCP Apps** extension palaia renders
  interactive views directly inside the chat clients — the full strategy is §5.7.

### 5.3 Marketplace & add-ons

- **Two install sources:** (1) the palaia add-on store — curated, containerized
  local MCP servers with a declarative manifest (config schema → auto-generated
  settings UI, permission declarations, health checks, update channel); its
  official add-ons ship with the release; (2) manual entries for anything else.
  The official MCP registry (registry.modelcontextprotocol.io) was a third source
  until 3.0.0-rc16; owner decision 2026-12-12: it is no marketplace source, because
  its tens of thousands of listings are far too many to find anything in and
  almost all are junk (and its unverified listings could steer what a package
  runner loads). A palaia marketplace with a curated, agent-tested community
  index is a parked feature (#903).
- **Curation is the product:** the official registry is *minimally moderated by
  design* and delegates trust to subregistries — palaia's store is that trust layer.
- **All artifact types:** remote MCP servers, containerized add-ons, **MCPB bundles**
  (signed; local-only by spec, used as thin proxies to the hub), **Agent Skills**
  (SKILL.md — open standard, 40+ adopters incl. Claude, ChatGPT/Codex, Gemini,
  Copilot) and **Agent Plugins** (the 2026 vendor-neutral skills+MCP packaging) —
  offered to clients that support them.
- **Security model:** add-ons declare permissions (network, filesystem mounts,
  memory-scope access); containers are sandboxed; the curated index is signed.
  A tool the user installs can be trusted *because* palaia constrains it.
- **Ecosystem play:** an add-on SDK + submission flow so third parties can list
  their tools — palaia becomes distribution for the MCP ecosystem, like HACS/add-on
  store is for Home Assistant.

### 5.4 Messenger & session directory

Why agents don't message each other today: they can't *discover* peers (session
lists carry no context), can't *address* them meaningfully, have no *protocol* (so
they'd chat expensively in prose), and no *habit* (nothing prompts them). v3 fixes
all four:

- **Directory:** sessions register (via skill/hook/SDK) with scope ("refactoring the
  billing service in repo X"), host, platform, agent kind, model, status and idle
  time, capabilities. Heartbeats with TTL; stale sessions age out visibly.
- **Addressing:** stable session handles plus role/scope queries ("who is working on
  repo X?").
- **Structured envelopes, not chat:** messages are typed
  (`request | inform | question | handoff | broadcast`) with subject, urgency,
  expected-reply flag, and a short body plus **references into the vault** — long
  content is written to memory once and pointed at, not re-serialized into every
  message. Token discipline by design.
- **Delivery:** pull (MCP tool) as the universal baseline — MCP 2026-07-28 removed
  server-initiated requests entirely, so polling + the official **Tasks extension**
  carry the async semantics; push adapters where platforms allow them (Claude Code's
  `claude/channel` capability is a shipping precedent, webhooks elsewhere).
  Cross-host and cross-provider by construction — the hub is the broker.
- **Observability:** the dashboard shows the directory and message flows live; the
  human can read along, join in, or shut a conversation down. Trust rule #7.

### 5.5 Auth & network posture

- palaia implements the current MCP authorization spec (OAuth 2.1: RFC 9728 resource
  metadata, OIDC discovery, **CIMD-first client registration** with legacy DCR
  fallback — DCR is deprecated as of MCP 2026-07-28) so that claude.ai, ChatGPT and
  mobile apps can connect as remote connectors with a standard flow.
- **Topology (production-proven in the mcp-hub prototype):** one authorization
  server fronting N resources. Tokens are audience-scoped (a token for one tool
  surface is rejected by every other) and signed; resource components verify them
  locally against the published public key — no per-call round-trip to the auth
  layer. Per-tool scopes (`read`/`write`) are enforced fail-closed in the hosting
  layer: a tool counts as read-only only if it explicitly says so *and* isn't on a
  known-writes list.
- **Identity:** local account created in the first-run wizard; GitHub / Google /
  generic OIDC as optional sign-in providers. Sign-in requests zero scopes from the
  IdP and discards its token after reading the identity. **One door only:** when an
  IdP is configured, the password fallback is disabled — two doors into the same
  room mean the weaker one decides how strong the room is.
- **Tokens per client** with scopes (toolset + memory scopes); a revocation UI.
  Lifecycle rules learned the hard way (each was a real production failure in the
  prototype): **grace-windowed refresh rotation** instead of strict single-use —
  claude.ai fans one connector out over web, phone and desktop, and concurrent
  refreshes must converge instead of tearing the grant down (strict rotation caused
  daily re-logins) — bounded since #346: a spent token replayed *after* its window,
  or more than a handful of times inside it, revokes the grant family (RFC 9700
  §4.14.2); **registered-client garbage collection** — every reconnect
  registers a fresh client and nothing cleans them up unless you do; **resource
  indicators are resolved against the configured canonical audience, never minted
  verbatim** — clients disagree about trailing path segments, and a verbatim `aud`
  produces tokens that verify at the AS and fail silently at the resource.
- **Machine identities** (jobs, automations) are provisioned by the admin — pinned
  to exactly one audience and scope grant, never obtainable through public client
  registration, no refresh tokens.
- **Three operating modes**, chosen in the onboarding wizard and changeable later —
  each with an enforced-in-code auth policy:

  | Mode | MCP endpoints | Admin dashboard | Auth |
  |---|---|---|---|
  | **Locked** | VPN/tailnet only (Tailscale or any VPN) | VPN/tailnet only | Optional |
  | **Cloud** | Public (tunnel or open port) | VPN/tailnet only | **Mandatory** |
  | **Open** | Public | Public | **Mandatory** + hardening checklist |

  Enforcement is not advisory: the hub refuses to serve a publicly reachable
  endpoint without auth configured. The wizard translates needs into modes —
  "I only use CLI/desktop agents on my own machines" → Locked; "I want claude.ai,
  ChatGPT or my phone to reach my memory" → Cloud (the sweet spot for most users);
  Open only for users who consciously want the dashboard itself on the internet.
- **Connection paths.** Cloud connectors in claude.ai and ChatGPT reach the hub
  from the vendor's cloud and need a public MCP endpoint in Cloud or Open mode.
  Local Codex and ChatGPT Work can connect directly over the private network.
  The project operates no relay or hosted service for this integration (decision #8).

### 5.6 Events, hooks, automations

- Internal event bus with a stable public schema: `memory.entry.created`,
  `memory.entry.updated`, `message.received`, `session.registered`, `session.idle`,
  `addon.update_available`, `client.connected`, …
- Hooks subscribe actions to events: outbound webhook, notification, tool
  invocation, memory write, templated message.
- The dashboard gets an automation editor (trigger → condition → action) in a later
  phase; hooks-as-config ship first.
- Every palaia subsystem emits events — hooks are a platform property, not a
  memory feature (this is a headline differentiator vs. basic-memory).

### 5.7 MCP Apps: palaia inside the chat clients

The MCP Apps extension (`io.modelcontextprotocol/ui`, final 2026-01-26 — the
"generative UI" of the 2026 press coverage) lets an MCP server ship interactive
HTML views that hosts render sandboxed inside the conversation. In Claude this
works **on every plan including Free, on web, desktop and mobile**; ChatGPT,
VS Code Copilot, M365 Copilot and Goose render the same standard. Two properties
make it strategic for palaia rather than cosmetic:

- **Bidirectional bridge:** the app can call palaia's tools (through the host,
  under the same per-client token and scopes — no second auth surface) and the
  host pushes fresh results in. Live views, forms and action buttons work inline.
- **Selective context:** the app can update the model's context deliberately.
  Search results render as a browsable panel and only what the user *picks* enters
  the context window — instead of dumping twenty notes into the conversation.
  Token discipline as a UI property.

**Division of labor:** the dashboard (P7) administers the *system*; MCP Apps put
palaia's *content* where the user already is — including the phone, where no
dashboard tab is at hand. Apps never become the only path (UX rule 1 still holds:
everything works in the dashboard too).

Planned apps, by value:

| App | What it renders inline | Why an app (not text) | Phase |
|---|---|---|---|
| **Review queue** | Curator proposals as a card stack: diff view, approve / reject / edit buttons | The killer use case — multi-step workflow with actions; approving memory curation from the phone in Claude instead of via Obsidian frontmatter | 2 |
| **Recall explorer** | Search/recall results as a filterable list + relation-graph drill-down | Explore-then-select: only picked notes enter context (selective context) | 2 |
| **Hub status ("is everything okay?")** | Health, connected clients, vault overview, doctor findings with one-click fixes | Real-time monitoring; the first-tool-call welcome panel that orients a new user | 2 |
| **Inbox peek** | Uncurated captures at a glance | Quick trust check on auto-capture | 2–3 |
| **Marketplace** | Browse/install tools & skills as a card grid | Many-option configuration; install-with-consent flows | 3 |
| **Session monitor / messenger** | Live agent directory + message flows; structured-message compose form | Real-time monitoring + form-based composing (schema-valid by construction) | 4 |
| **Stash browser** | Cache entries with TTL/size | Inspection utility | 4 |

Deliberately **not** apps: security-sensitive administration (operating-mode
changes, token revocation, exposure wizard) stays dashboard-only — a chat-embedded
iframe is the wrong place for decisions that change the attack surface.

Implementation notes: one shared app shell (design system = the dashboard's, so
palaia looks like palaia everywhere); apps are versioned resources served by the
gateway; hosts without the extension get the plain-text tool result — apps are
progressive enhancement, never a requirement.

## 6. Client Integration Matrix

> Verified 2026-08-22 against
> [research/mcp-landscape-2026.md](research/mcp-landscape-2026.md) (all claims dated
> and sourced there).

| Client | Connection | Onboarding UX (dashboard "Connect a client" page) |
|---|---|---|
| Claude Desktop | Local stdio, in-app directory, or **MCPB bundle** — MCPB is local-only by spec, so palaia ships a signed bundle containing a thin stdio→hub proxy | One-click MCPB download (double-click installs; config UI rendered by Claude from the manifest) |
| Claude Code | `claude mcp add --transport http …` (SSE deprecated); project-scope `.mcp.json`; ToolSearch handles large tool counts; `claude/channel` capability for push events | Copy button for a paste that connects every folder (browser sign-in with the palaia account where cloud access is on, an access key otherwise) **or** paste-prompt: the agent sets itself up (v2 pattern) |
| claude.ai web + desktop + **mobile** + Cowork | Custom connector (remote MCP) — **available on all plans incl. Free (1 connector)**; OAuth optional; **Anthropic's cloud connects to the hub**, so the endpoint must be internet-reachable (tunnel wizard) | Guided flow: tunnel/expose check → copy URL → OAuth handled by palaia |
| ChatGPT | Direct remote MCP through Plugins on the web. OpenAI documents full web support for Business and Enterprise/Edu. Desktop users can add an MCP server in Settings and use local Codex, including on Free and Go. | Offer private desktop access and show the web plan limits where users choose the web path. Verify local MCP in the combined Chat/Work experience after its rollout. |
| Codex (CLI/IDE/desktop) | `codex mcp add`; `config.toml` `[mcp_servers.*]` with **streamable HTTP + OAuth login (CIMD/DCR)**; per-server tool approval modes; config shared across Codex surfaces | Guide desktop users through native sign-in or a private access key. Keep CLI and settings-file instructions available. |
| Antigravity / Gemini CLI | Shared MCP config (`~/.gemini/…`); Gemini extensions can bundle servers; Agent Skills supported | Copy-paste snippet |
| Grok | Custom (bring-your-own) MCP connectors, OAuth-based, web/iOS/Android | Guided flow like claude.ai |
| OpenClaw | One exclusive memory slot (`plugins.slots.memory`); a native memory provider (`registerMemoryCapability`, `providerRuntime`) serves recall, search, capture and the pre-compaction flush; remote MCP via `mcp.servers.*` | Planned for 3.1, after 3.0.0 (#1105): palaia becomes OpenClaw's memory provider, so palaia is the single source of truth instead of an import that drifts. Group and channel turns see the memory the user sets: none, a separate one or the shared one. Until then the v2 plugin serves v2 |
| Local LLM frontends | LM Studio: native MCP host; Open WebUI: via MCPO proxy; llama.cpp web UI: native client | Snippet per frontend |

Per-client quirks (auth requirements, plan gating, feature support) are tracked in
the research dossier and baked into the connect flows — the *user* never needs to
know them. Where clients support **MCP Apps**, the connect flow itself can render as
an interactive panel inside the client.

## 7. Heritage: what v3 takes from where

| Source | License | What v3 takes | How |
|---|---|---|---|
| palaia v2 | MIT (ours) | Hybrid search, scopes, decay ranking, auto-capture/significance, dedup, doctor, paste-prompt onboarding, projects | Concepts freely; code only where it genuinely fits the new architecture (mostly it won't — see inventory) |
| basic-memory | AGPL-3.0 | Markdown knowledge graph (entities/observations/relations), files-as-truth + rebuildable index, `memory://` addressing + graph-traversal recall, schema-as-notes, capture promotion ladder, MCP tool ergonomics, Obsidian compatibility | **Concepts only, clean-room; zero code, no runtime dependency** ([ADR-002](decisions/002-clean-room-licensing.md)). v3 additionally fixes its confirmed gaps: no events/hooks, no permissions, no git, no agent awareness. Plus: a vault *importer* |
| mcp-hub (private prototype) | ours | One-AS/N-resources auth topology with audience-isolated, locally-verifiable tokens; per-tool scope enforcement; token-lifecycle hardening (grace-windowed rotation, client GC, resolved resource indicators); the **inbox + curator** pattern incl. two-tier INGEST/MAINTENANCE rule, capture contract, provenance-id verification, deterministic apply; per-model recall variants | Direct reuse of learnings and (owner-authored) code where it fits. Research based on a private concept dossier held **outside** this public repo |
| Home Assistant | Apache-2.0 | The *model*: appliance install, add-on store, automations, `*.local` onboarding, community ecosystem | Inspiration & benchmarks, no code |
| MCPHub (samanhappy) / mcp-hub (ravitemer) | OSS | Group endpoints + per-group visibility, semantic `$smart` tool routing, REST management API + one unified MCP endpoint, SSE-driven live UI, registry-backed marketplace | Inspiration (studied 2026-08-22), no code |

## 8. Stack — options and recommendation (decision pending)

**Recommendation: Python core + TypeScript dashboard, Docker-first.**

- **Hub/core: Python 3.12+** with **FastMCP 3.x** (GA since 2026-02, PrefectHQ):
  its ProxyProvider (remote upstreams), FastMCPProvider (mounting/composition),
  Namespace + per-user Visibility transforms, per-component auth (incl. CIMD) and
  SkillsProvider map 1:1 onto the gateway design — the gateway is largely assembly,
  not invention. Adopt FastMCP 4.x (MCP 2026-07-28-native, currently beta) once
  stable — but never pin a beta in a release build (basic-memory's mistake). FastAPI
  for the dashboard/REST API. Rationale: the MCP ecosystem's center of gravity is
  Python; local-embedding libraries are Python; the team's v2 experience is Python.
- **Dashboard: TypeScript + React + Tailwind**, built to static assets and served
  by the hub — one process, one container. (Team has TS experience from the v2
  OpenClaw plugin.)
- **Storage: SQLite** (FTS5 + vector extension) as the only database — an index,
  not a source of truth. No Postgres in v3 core.
- **Packaging: single OCI container** for the MVP (`docker run … palaia`), compose
  file, one-line installer; add-on containers arrive with the marketplace phase;
  appliance/app-store images at launch.

Considered alternatives:

- **Rust or Go single-binary core** — best raw install story and performance, but
  slower to build, thinner MCP/embedding ecosystems, and it would forfeit the
  Python velocity this scope needs. Escape hatch: hot paths can move into a native
  extension later; the architecture keeps that door open.
- **TypeScript everywhere** — a stronger contender than it first looks: the two hub
  prior-art projects are TS, the official TS SDK v2 is stable on MCP 2026-07-28, and
  Node is unavoidable at palaia's edges anyway (dashboard, the MCPB proxy runs in
  Claude Desktop's bundled Node, MCP Apps). Rejected because the TS ecosystem has
  **no high-level gateway framework** (the official SDK is low-level; FastMCP-TS
  trails the spec and lacks proxy/composition) and the local-embedding stack is
  thinner (community-maintained fastembed-js vs. Qdrant-maintained fastembed) —
  choosing TS would mean hand-building exactly the two hardest parts of the product.

**Adversarial review (2026-08-22):** the recommendation was re-examined against
current sources; it stands, with one risk added. **FastMCP dependency risk:** the
framework is owned by PrefectHQ, whose commercial Horizon product overlaps palaia's
category — OSS priorities could drift. Mitigations: permissive license (verify exact
terms in the stack ADR), the official python-sdk as fallback, **all gateway logic
behind palaia's own interface seam** (SPEC-105) so a framework swap never touches
tool definitions, and the standing rule of never pinning beta releases. The decisive
factors for Python remain gateway-framework maturity and the embedding ecosystem —
both verified, not assumed.

## 9. Deployment & Distribution

1. **MVP:** `docker run` one-liner + compose file; mDNS so the dashboard is at
   `http://palaia.local`; first-run wizard does the rest. GHCR images, `stable` and
   `beta` channels, one-click self-update from the dashboard.
2. **Launch:** listings in self-hosting app stores — Umbrel, CasaOS, Runtipi,
   TrueNAS SCALE apps (submission mechanics in the research dossier). There is
   no Home Assistant package: HA gives apps no way to start containers, and
   add-ons must work on every install path ([ADR-008](decisions/008-addon-container-runtime.md),
   Decision 6).
3. **Onboarding site:** a v3 successor to palaia.byte5.ai — pick your platform,
   paste one thing, under N minutes. Same pattern, bigger promise.
4. **Not the path:** OpenClaw-style multi-step terminal installs. If a step can't be
   automated, the wizard does it interactively in the browser.

## 10. Security & Privacy Principles

- Local-first: no data leaves the host unless the user connects something that
  reads it. No telemetry without explicit opt-in.
- Secure defaults: Locked mode unless the user chooses otherwise; auth is
  **mandatory the moment anything is reachable beyond the private network**
  (Cloud/Open modes) and merely optional inside a VPN-only setup; encrypted secret
  store, least-privilege tokens per client, signed add-on index, sandboxed add-ons.
- Exposure is a ceremony: the "make public" wizard runs hardening checks
  (TLS, rate limits, fail2ban-class protections) and prefers tunnels.
- A security review gate before 3.0 (external eyes on the auth + gateway surface).

## 11. Migration

- **From palaia v2:** importer reads a v2 store (SQLite + tier directories) and
  writes vault entries with preserved metadata (types, scopes, tags, timestamps).
- **From basic-memory:** vault-to-vault importer (their format is Markdown too;
  reading a user's own files has no license implications).
- **From nothing:** the wizard offers to start with a template vault that teaches
  the format by example.

## 12. Roadmap

Phases have exit criteria, not dates. Each phase ends with something a real user can
use. Detailed specs + ADRs are written per phase, not upfront.

| Phase | Theme | Ships | Exit criterion |
|---|---|---|---|
| **0** | Foundation | Masterplan sign-off; stack + license decided (ADRs); UX north-star mockups; v3 scaffolding + CI lane; two spikes: (a) FastMCP gateway aggregating 2 servers behind one authed endpoint, (b) vault+index engine round-trip | Spikes prove the two riskiest assumptions |
| **1** | Memory core (MVP) | Hub daemon; vault engine (git, watch, reindex); recall/search; MCP endpoint (HTTP, token auth); dashboard v0 (wizard, explorer, connect page); Claude Desktop + Claude Code + Codex connected; v2 + basic-memory importers; doctor v0 | **Two different providers share one memory on day one**, installed without shell beyond one docker command |
| **2** | Remote & identity | OAuth 2.1 server (CIMD, resource metadata); GitHub/Google/OIDC sign-in; claude.ai + ChatGPT + mobile connectors; exposure wizard + tunnel add-ons; stash; event bus + hooks v1; auto-capture skills; first MCP Apps (review queue, recall explorer, hub status — §5.7) | **Phone Claude remembers what desktop Codex learned** |
| **3** | The hub | Gateway aggregation (external servers; registry browse withdrawn 2026-12-12, §5.3); per-client tool profiles; marketplace v1 (curated index, one-click install, config UIs) incl. marketplace MCP App; MCPB/one-click client bundles; automations editor | **Install a tool once, every AI has it** |
| **4** | The team | Session directory + messenger; structured-messaging skills; message observability incl. session-monitor MCP App; add-on SDK + community submissions | **Two agents on different providers hand off work through palaia** |
| **5** | 3.0 launch | App-store/appliance distribution; hardening; docs site + onboarding page; v2 sunset messaging | **A non-developer completes install → first shared memory unaided** |

## 13. Success Metrics

- Time-to-first-memory (install → first entry): **< 5 min**, measured in onboarding.
- Client connect time: **< 2 min** per client.
- Wizard completion rate; % of installs with ≥ 2 providers connected within a week.
- Weekly recall hits per active install (is the memory *used*?).
- Marketplace: add-ons installed per install; third-party add-ons listed.
- Messenger: % of multi-session users with ≥ 1 structured handoff per week.

## 14. Risks & Mitigations

| Risk | Mitigation |
|---|---|
| MCP spec churn (fast-moving standard) | Isolate protocol behind the gateway; track spec via conformance tests; FastMCP absorbs much of it |
| Client policy shifts (connector rules, plan gating by Anthropic/OpenAI) | Multiple integration paths per client; research dossier kept current; never depend on one client's policy |
| Public endpoint security | Secure-by-default posture (§10), tunnel-first remote story |
| Scope creep (this plan is big) | Phase exit criteria are binding; MVP = memory; everything else stacks on top |
| AGPL contamination from basic-memory | ADR-002 hard rule; contributor guidance; importer instead of dependency |
| Tool-context bloat (agents drowning in tools) | Per-client profiles by default; curated core set; measure tool-call success |
| Solo-maintainer bus factor | ADRs + this plan keep context transferable; agent-friendly repo conventions |
| v2 users stranded | v2 stays installable + hotfix-able (`v2-maintenance`); importer + migration guide in MVP |
| Commercial gateway competitors (e.g. Prefect Horizon: Deploy/Registry/Gateway/Agents) | Category validation, not a blocker — palaia differentiates on self-hosted + open + **memory-centric** (no MCP-standard memory primitive exists; cross-provider memory stays our moat) |

## 15. Open Decisions

| # | Decision | Recommendation | Status |
|---|---|---|---|
| 1 | Stack | Python core + FastMCP, TS/React dashboard, Docker-first (§8) | **Decided: Accepted** (2026-08-22, [ADR-004](decisions/004-stack.md)) |
| 2 | License for v3 | — | **Decided: MIT** (2026-08-22, [ADR-002](decisions/002-clean-room-licensing.md)) |
| 3 | Name & versioning | Keep "palaia", version 3.0; product surface named "palaia hub" | Proposed |
| 4 | Add-on runtime | Container add-ons run under a separate add-on supervisor that alone holds the docker socket; the hub never gets docker access; installed and enabled by default on every install path, store packages included; the Home Assistant package is dropped ([ADR-008](decisions/008-addon-container-runtime.md)) | **Decided** (2026-12-09) |
| 5 | Memory entry taxonomy | Workshop during phase 0 (types, frontmatter schema, graph markup). Already decided: vault topology (one vs. many) is per-user configurable, and all exposed tool/connector names are user-renamable with vault-carrying defaults (§5.1/§5.2) | Open (narrowed) |
| 6 | Messenger placement | Built-in pillar, not an add-on | Proposed |
| 7 | Building in the open | This plan is public in a public repo — accepted implication of in-repo planning | Confirm |
| 8 | Hosted relay for ChatGPT | Use direct connections to a user-operated hub. The project supplies the software free and does not carry private requests through project-operated infrastructure. | Decided (2026-11-28) |
| 9 | mcp-hub research access | — | **Resolved** (2026-08-22): concept dossier provided privately; learnings incorporated in §5.1/§5.5/§7. The dossier itself stays out of this public repo |
| 10 | v2 stale-branch cleanup (113 merged branches) | Delete merged branches; tags preserve history | **Owner call** |

## 16. Document Map

- `v3/MASTERPLAN.md` — this file
- `v3/IMPLEMENTATION.md` — work breakdown, execution protocol, model/effort matrix
- `v3/specs/` — executable SPECs (Phase 0 + 1; later phases spec'd at their gates)
- `v3/research/palaia2-feature-inventory.md` — v2 capability baseline with verdicts
- `v3/research/basic-memory.md` — concept dossier (what to adopt/avoid)
- `v3/research/memory-design-comparison.md` — v2 vs. basic-memory decision matrix feeding SPEC-004
- `v3/research/mcp-landscape-2026.md` — protocol/client/ecosystem facts, dated + sourced
- `v3/decisions/` — ADRs (001 two-track repo, 002 clean-room licensing, …)

Phase-0 execution starts with SPEC-001..006 (see IMPLEMENTATION.md §4).
