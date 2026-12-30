# palaia v3 — Threat model (as built)

> Written for SPEC-502, the internal hardening pass before 3.0.
>
> **House rule for this file: every mitigation below describes what the code
> does today, and names the module that does it and the test that proves it.**
> Nothing here is aspirational. If a control is missing, it is written down as
> missing, in [§8 Accepted risks and open gaps](#8-accepted-risks-and-open-gaps).
>
> `server/tests/security/test_threat_model_coverage.py` fails the build when a
> router, an MCP mount or a tool family exists in the code and not in this
> document. That is deliberate: a doc that can rot is a doc that will.

---

## 1. What is worth stealing

| Asset | Where it lives | Why an attacker wants it |
|---|---|---|
| **Vault contents** | Plain Markdown under the vault root, plus the derived index (`.palaia/index.sqlite3`) | The point of the product: everything the user's AI assistants know about their work, their people and their decisions |
| **Client tokens** (`plt_…`) | `<home>/tokens.yaml`, argon2id-hashed | Full MCP access to the vaults in the token's profile |
| **OAuth grants, codes and login sessions** | `<home>/oauth/oauth.sqlite3` | A live session is the admin dashboard; a refresh grant is a long-lived MCP client |
| **The token signing key** | `<home>/oauth/signing-key.pem` (ES256 private key) | Mint access tokens for any profile, forever |
| **Upstream credentials** | `<home>/secrets.sqlite3`, encrypted under `<home>/secrets.key` | The user's API keys for *other* services connected through the gateway |
| **Credentials** (SPEC-705) | Values in `<home>/secrets.sqlite3`, in their own table `credential_values` apart from the ordinary secrets, encrypted under `<home>/secrets.key`; shape, grants, rules and the use journal in `<home>/credentials.sqlite3` (no value) | The user's API keys for other services, usable by every device and AI app the owner granted them to. Whoever has a value calls that service as the user, without palaia's rules or journal |
| **Identity-provider client secret** | `config.yaml`, plain text | Impersonate the hub to the user's identity provider |
| **Session-directory secrets** | `<home>/directory.db`, hashed | Speak as another agent: send messages, claim work |
| **Messenger envelopes** | `<home>/messenger.db`, plain text bodies | What the user's agents said to each other |
| **Stash entries** | `<home>/stash.db` | Hand-off payloads between agents — often the most recent, most specific working context |
| **The owner password hash** | `<home>/oauth/oauth.sqlite3`, argon2id | Offline cracking → the whole hub |
| **A browser add-on's profile** (issue #493) | The add-on's own Docker volume `palaia-addon-<key>-data`, at `/data/profile` inside it — outside the hub home, so never in a backup; kept when the add-on is removed unless the owner deletes it too, and mounted again only for the same add-on from the same source | The owner's signed-in sessions on other websites, often stronger than an API token: whoever holds the profile, or the screen, acts as the owner on those sites |
| **Device keys** (`pld_…`, SPEC-705) | Only on the device (OS keychain, or a file only the user can read: `0600`, on Windows a DACL for the user alone); the hub keeps an argon2id digest in `<home>/devices.sqlite3` | Use the credential gateway with that device's grants, until the owner revokes it. Nothing else: no memory, no tools, no admin |
| **A device CA key** (SPEC-705) | `<config>/palaia/ca-key.pem` (`0600`; on Windows a DACL for the user alone) on each device | Sign TLS certificates that programs started through `palaia run` on that device accept — but only for exactly the hosts in the CA's name constraints (each bound host, no name below it), and only in those programs |
| **A backup archive** | Wherever the owner saved it after `GET /api/backup` (SPEC-604), or a backup target's folder — outside the hub's control from that point on | Everything in every row above, in one file. Restoring it onto another host impersonates this hub completely. With a backup password set (SPEC-705, §7.7) it is encrypted and worth nothing without that password |
| **The backup key pair** (SPEC-705) | `<home>/backup-key.json`: the public key, and the private key encrypted with the backup password (age scrypt); the same encrypted private key travels as `key.age` inside every encrypted archive | The private key opens every archive written under it. Locked by the password, so the file alone is an offline guessing target, not a key |
| **The backup password** (SPEC-705) | Nowhere: typed into the dashboard or `palaia backup-password`, used once to lock the private key, then forgotten | Opens every archive written under it, wherever copies of those went |

The first two rows are the reason the product exists; the rest are the doors
to them.

---

## 2. Trust boundaries

```
                    ┌────────────────────── the internet / the LAN ──────────────────────┐
                    │                                                                     │
   AI client  ──────┼─▶  /mcp/*        (bearer or OAuth access token, per profile)        │
   browser    ──────┼─▶  /oauth/*      (no credential yet — this is where one is minted)  │
   browser    ──────┼─▶  /api/*        (owner session cookie + CSRF token)                │
   browser    ──────┼─▶  /             (the dashboard shell: markup only, no data)        │
                    └─────────────────────────────────────────────────────────────────────┘
                                                   │
                                                   ▼
                                    ┌──────────── the hub process ───────────┐
                                    │  gateway  ·  REST  ·  authorization    │
                                    └────────────────────────────────────────┘
                                       │              │               │
                     ┌─────────────────┘              │               └──────────────────┐
                     ▼                                ▼                                  ▼
             the vault on disk               upstream MCP servers                 the curator
          (files the user also edits)      (someone else's process,           (a model, reading and
                                            local container or remote)         proposing vault edits)
```

**The cloud entry (issues #566, #567).** The packaged image has two doors.
The private one (`:8420`) serves everything above to devices on the owner's
network. The *cloud entry* (`:8422`, published on the server's loopback address
only) is the one a public tunnel points at: nginx forwards only `/mcp`, `/oauth`,
`/.well-known` and `/telegram/webhook` through it and answers 404 for the
dashboard and every `/api` route; it marks each forwarded request with
`X-Palaia-Entry: cloud`, which the private door always clears. The hub enforces
the same rule itself (`palaia_hub.modes.cloud_entry`): admin routes are 404 on
that door in every mode, and in `locked` mode every cloud-entry request is
refused (403), so a tunnel prepared by the installer leads nowhere until the
owner turns on Cloud mode. A third listener, the *tunnel door* (`:8423`, which
the installer publishes on the server's loopback address only), is the private
door for a tunnel on the server in Open mode: it takes the caller's address
from the tunnel and passes everything on. Where an installation publishes no
tunnel door, such a tunnel uses the private door, and that door takes the
caller's address from the gateway of Docker's bridge as well.

Nine boundaries, and what each one is:

| # | Boundary | Who is on the far side | What crosses it |
|---|---|---|---|
| B1 | **MCP surface** (`/mcp` and its siblings) | Any AI client the user connected | Tool calls with arbitrary arguments; tool results with vault content |
| B2 | **Admin surface** (`/api/*`, the dashboard) | A browser, claimed to be the owner's | Every configuration and administrative action |
| B3 | **Authorization surface** (`/oauth/*`, `/.well-known/*`) | An unauthenticated browser or client | Credentials are minted here |
| B4 | **Upstreams** | Someone else's MCP server, reached over http or spawned as a `stdio` child | The hub's own credentials go out; that server's tool results come back |
| B5 | **Marketplace installs** | A container image from a registry | Code that runs on the user's machine |
| B6 | **The curator** | A model with a narrowed tool profile | Vault content out, proposed vault edits back in |
| B8 | **The device gateway** (`/gateway/*`, SPEC-705) | A computer that runs `palaia run`, or anyone who can reach the private door or (in Cloud/Open mode) the cloud entry | **In:** sign-in requests with no credential yet, polled device codes, installer downloads, requests carrying a device key. **Out:** one device key per approved sign-in, exactly once; the installers (§7.6) |
| B9 | **The credential gateway** (SPEC-705, §7.3b) | **In:** a signed-in device (`/gateway/v1/*`, on the cloud entry in Cloud/Open mode) or an AI app (`palaia_api_request`) asking to call an API. **Out:** the bound service on the internet | A credential's value goes out, only inside a request to a host it is bound to; that service's answer comes back to the caller |
| B7 | **The Telegram connector** (issue #411) | Telegram's servers, and through them anyone who can write into a chat a configured bot is in | **In:** third-party text aimed at an agent, plus (in webhook mode) unauthenticated HTTP from the internet. **Out:** whatever an agent sends to a person's phone, under the hub's bot identity |

The **modes table** (MASTERPLAN §5.5) decides how much of B1–B3 is reachable
from where. It is the single most load-bearing control in this document:

| Mode | Bind | MCP surface | Dashboard / `/api/*` | Sign-in required |
|---|---|---|---|---|
| `locked` | private address, enforced at config load | LAN only | LAN only | Off by default, opt-in |
| `cloud` | private address, enforced at config load; a tunnel forwards `/mcp`, `/oauth`, `/.well-known` only — plus `/telegram/webhook` once a Telegram webhook bot is configured (§7.3a) and `/gateway` for devices (§7.3b) | public via the tunnel | private network only | On by default |
| `open` | any | public | public | **Mandatory, and the config is refused without a way to sign in** |

*Enforced by* `server/src/palaia_hub/config.py` (private-bind rule, and the
`open`-mode refusal), `server/src/palaia_hub/modes/tunnel.py` (per-mode path
scoping). *Proven by* `server/tests/modes/test_policy.py`,
`server/tests/modes/test_open_mode.py`, `server/tests/test_admin_session.py`.

---

## 3. Who is attacking

| Profile | Reaches | Realistic goal |
|---|---|---|
| **A1 — the internet at large** | Whatever the mode exposes | Credential stuffing, scanning, spraying the OAuth endpoints |
| **A2 — another device on the LAN** | Everything under `/api/*` in `locked` mode except the backup routes and the SPEC-705 owner-only routes; `/mcp/*` only with a token | Read the vault of a hub that assumed the LAN was safe; mint a client token on it. What it cannot reach: `GET /api/backup` — the signing key, the secret-store key and the password hash — which refuses without a signed-in owner in every mode (issue #317), and, the same way, the backup password, credentials and their grants, and approving or signing out devices (SPEC-705 "Safety" 6) — also during the first-start window, in which the session gate lets every caller through |
| **A3 — another local account** on the same machine | The filesystem | Read `secrets.key`, the signing key, the databases |
| **A4 — a connected AI client** with a valid token | Its profile's tools | Reach a vault it was not scoped to; escalate through a tool argument |
| **A5 — a hostile upstream** the user installed | Tool results the hub relays | Prompt-inject the user's assistant; exfiltrate through a tool result |
| **A6 — a hostile note** (content, not a person) | The parser, the index, every renderer | Crash the parser; script injection in a renderer; prompt injection in a recall result |
| **A7 — a web page the owner visits** while signed in | The owner's browser | Cross-site request forgery against `/api/*` and `/oauth/logout` |

---

## 4. B1 — the MCP surface

**What is mounted.** One catch-all mount (`/mcp`, rebuilt in place as
profiles change; each profile under it carries its own verifier) plus six
hub-wide servers with their own mount paths: `/mcp/stash`, `/mcp/directory`,
`/mcp/messenger`, `/mcp/hub`, `/mcp/market`, `/mcp/team`, which share one
hub-wide verifier (issue #313). The tool families are `memory_tools`,
`stash_tools`, `directory_tools`, `messenger_tools` and `telegram_tools`
under `server/src/palaia_hub/gateway/`, plus the MCP Apps in
`server/src/palaia_hub/gateway/apps/`.

`telegram_tools` (issue #411) has no mount path of its own: it is mounted
per profile only, by the `telegram: true` flag, because the profile *is* the
identity its outbound grant is keyed by. It is the one family that reaches
outside the hub to a person, so it carries a second fence of its own — see
[§7.3a](#73a-the-telegram-connector-b7).

| Threat | Mitigation as built | Where |
|---|---|---|
| Unauthenticated tool call on a profile mount | Every profile mounted under `/mcp` carries its own verifier (`plt_` tokens of that profile, or an OAuth JWT for its audience); the hub **refuses to start** an MCP endpoint with auth off in `cloud`/`open` | `server/src/palaia_hub/auth/policy.py`, `server/tests/auth/test_app_auth_policy.py` |
| Unauthenticated call on a hub-wide mount (`/mcp/stash`, `/mcp/directory`, `/mcp/messenger`, `/mcp/hub`, `/mcp/market`, `/mcp/team`) | The six hub-level servers share one verifier accepting any live `plt_` token of this hub or an OAuth JWT for any of its profiles; the same start-time refusal applies to them in `cloud`/`open` (issue #313). What a token may then do there is decided by its hub-level scopes inside each tool | `server/src/palaia_hub/oauth/verifier.py` (`build_hub_auth`), `server/src/palaia_hub/auth/policy.py` (`check_hub_mount_auth_policy`), `server/tests/test_hub_mount_auth_spec313.py` |
| A profile switched to `semantic_routing` losing its verifier | The router served in its place carries the profile's own `auth`; a cloud/open mount that would come up unauthenticated is refused *before* anything is mounted or recorded (issue #315) | `server/src/palaia_hub/gateway/semantic_routing.py`, `server/src/palaia_hub/gateway/dynamic.py`, `server/tests/gateway/test_dynamic.py` |
| A token reaching a vault it was not scoped to | Per-token, per-profile scopes checked inside the gateway, not at the edge | `server/src/palaia_hub/auth/scopes.py`, `server/tests/auth/test_scopes.py` |
| A stolen token file | Tokens are argon2id-hashed at rest; the plaintext is shown once at creation and never logged | `server/src/palaia_hub/auth/store.py`, `server/tests/test_logging_redaction.py` |
| Invalid bearer tokens stalling the hub | Token verification's argon2 work runs off the event loop on a two-thread pool, so a flood of bad tokens cannot hold up health, dashboard or other requests; a string not shaped like a `plt_` token is refused without argon2; a token that verified is remembered in memory (by its SHA-256 digest, never on disk) for five minutes so a connected client is not queued behind the flood, while revocation, rotation and outside changes to `tokens.yaml` are checked on every request (issue #608) | `server/src/palaia_hub/auth/store.py`, `server/tests/auth/test_verify_off_loop.py` |
| A connected client taking over the hub through the admin tools (SPEC-703) | The `palaia_*` admin tools exist on every profile mount except the curator's, but are listed and callable only for a token that carries `hub:admin`; no other scope implies it, OAuth consent asks for it in a separate box that starts unticked, and the check fails closed (no token, an unknown token or a missing scope is a refusal). One check, `AdminGuard.denial`, decides it: once as each tool's component auth (hidden from listings, refused on call) and again when the tool runs. Each tool calls the same route the dashboard uses, in process; a risky change needs `confirm` and first answers with a preview, a change that could lock the owner out says so; every call is journalled and published as `admin.action`; no tool ever returns a stored secret | `server/src/palaia_hub/admin/guard.py`, `server/src/palaia_hub/admin/tools.py`, `server/tests/admin/` |
| A browser session used as MCP auth | The admin gate deliberately never looks at `/mcp/*`; MCP clients authenticate with their own tokens | `server/src/palaia_hub/admin_session.py`, `server/tests/test_admin_session.py` |
| Tool arguments reflected into results | Reflection reaches only the caller that supplied it; every renderer downstream escapes, and credential-shaped text is masked before it can be logged | `server/tests/security/test_injection_surfaces.py` |
| An MCP App page rendering hostile content | Each app escapes what it inserts, and every page carries its own restrictive `<meta>` policy | `server/src/palaia_hub/gateway/apps/shell.py`, `server/tests/gateway/test_apps_shell.py` |
| A connected client importing into a vault (A4), or learning what an import would write | `import_preview` and `import_apply` (issue #739) and the import-session tools and `import_status` (issue #782) all need the write scope, the previews too; a batch is capped at 200 files and 4 MB (`BATCH_LIMITS`) and checked whole before anything is written; a file's path inside the export may not be absolute or leave it with `..` (reported, never read); an import writes only new notes under `imported/<source>/` and new captures in `inbox/`, each through `must_create`, so nothing already in the vault is changed | `server/src/palaia_hub/gateway/memory_tools.py`, `server/src/palaia_hub/gateway/wiring.py`, `server/src/palaia_hub/importers/`, `server/tests/gateway/test_import_tools.py`, `server/tests/auth/test_scopes.py::test_both_import_tools_need_the_write_scope` |

**Not mitigated here:** prompt injection through tool *results* (A5, A6).
Results of add-ons that read the internet arrive labelled as untrusted
content (§7.2), which tells a model what it reads but does not stop it.
See [§8](#8-accepted-risks-and-open-gaps).

---

## 5. B2 — the admin surface

**What is mounted.** Every REST router the hub can serve:

| Route group | What it controls | Notes |
|---|---|---|
| `/api/health` | liveness | sign-in-free by design |
| `/api/info` | version, mode, how to sign in | sign-in-free by design; carries no secret |
| `/api/session` | who is signed in on this browser | gated like everything else |
| `/api/vaults` | vault creation, note read/write/search/history, importing another tool's export (issue #739) | the vault itself |
| `/api/import` | import jobs: the chunked upload, preview, start, report and cancel of one import (issue #782) | the vault the job imports into; the staged files on the data volume |
| `/api/events` | live server-sent event stream | carries vault activity, so it is **gated** |
| `/api/auth` | client-token minting and revocation | |
| `/api/admin` | the admin journal (SPEC-703): `GET /api/admin/journal` lists which connection with `hub:admin` called which admin tool, when, and with what outcome | **read-only**, gated like everything else; arguments are stored only after `redact` ran: a tool's declared secret arguments, and any string equal to (or containing) a secret this hub stores, are replaced by a marker (`server/src/palaia_hub/admin/journal.py`) |
| `/api/mode` | the operating mode | changes the attack surface |
| `/api/exposure` | tunnel guidance, the public-URL self-test, the hardening checklist | the self-test fetches a caller-supplied address, so it fetches only `https` whose host resolves to public (or Tailscale) addresses — never loopback, private, link-local or metadata ones — connects to the address it checked, reads at most 64 KiB per answer and stops after 20 s in all (`modes/selftest.py`) |
| `/api/gateway` | tool profiles: which vaults and tools a client sees | |
| `/api/secrets` | upstream credentials — **write-only**, no read path exists | |
| `/api/devices` | the Devices screen (SPEC-705): signed-in devices (name, platform, signed in, last use), revoking one, and the confirm page a device's sign-in link opens (approve / deny a pending sign-in by its user code) | **only for a signed-in owner, in every mode** (SPEC-705 "Safety" 6; `admin_session.require_owner_session`), also in `locked` mode without dashboard sign-in and during the first-start window; CSRF-protected like every change; no route returns a device key or a device code (§7.6) |
| `/api/market` | the marketplace and its install/uninstall flows; the screen of a container add-on that has one (`/api/market/installed/{key}/screen`, a WebSocket, issue #493) | runs containers; the screen is the owner's signed-in browser |
| `/api/ws-tickets` | one-time tickets that open a WebSocket under `/api/*` (issue #493) | a ticket opens one path once within 30 s; issuing one is a JSON `POST`, gated and held to the cross-site rule like every change |
| `/api/stash` | the stash mirror | |
| `/api/directory` | the session directory mirror | |
| `/api/messenger` | the messenger mirror, read-only | |
| `/api/telegram` | the Telegram panel: per bot, set up / connected / failing, the routing table, what happened to the last messages (issue #439); and its editor — bots, routing rules and send grants, written to `config.yaml` and applied live (issue #463) | metadata only, in memory, **never message text**; no route takes or returns a token; its one outbound call is the on-demand connection check (§7.3a) |
| `/api/hooks` | outbound webhooks and their secrets | |
| `/api/automations` | event-triggered actions | |
| `/api/targets` | agent targets (issue #1103): outside agents and services automations and Telegram rules hand work to — list, create, change, switch on/off, delete, and a test call | gated and CSRF-protected like everything else; a target names its secrets, never holds them, and no route returns a secret value; the test makes one real outbound call (§7.3d) |
| `/api/agents` | palaia agents (SPEC-704): definitions, the run journal, run now and a dry run | gated and CSRF-protected like everything else; never returns a run token; what an agent itself may reach is §7.3c |
| `/api/notifications` | the dashboard notification centre | |
| `/api/connect` | the connect page's client bundles (MCPB) | |
| `/api/backup` | downloads the whole hub home as one `tar.gz` (SPEC-604) — config, every vault, the OAuth store, **the upstream secret store and its encryption key** | the single highest-value response in this table: a full-home archive can impersonate the hub outright; **always mounted, gated like everything else in this section, streamed, never written to disk** |
| `/api/backup/vault-remotes` | every vault and the git repository it is pushed to (issue #438) — `GET` lists, `PUT`/`DELETE …/{vault}` configures or stops it, `POST …/{vault}/push` pushes now | carries the notes of one vault, never the archive; the access token is write-only (stored in the secret store, answered only as `has_token`). Like the rest of `/api/backup`, each request needs a signed-in owner (`require_owner_session`), never a flag from the hub's start: 403 on an ungated hub and in the first-start window before the owner account exists |
| `/api/backup/targets` | lists the destinations this hub writes that same archive to itself — with each one's last outcome and the schedule (issue #438) — and runs one on demand (issue #297) — `GET` lists, `POST /api/backup/targets/{name}/run` writes | the response never carries archive bytes (they go hub → the operator's own directory), but naming a destination is naming where the keys go: same admin gate, and the same 403-with-the-CLI-named refusal on an ungated hub. The schedule itself is set only in `config.yaml` — nothing on this route changes it |
| `/api/update` | release-channel update check against GHCR (SPEC-501) — read-only, outbound fetch is size/time-capped, "cannot check" is a state not an error | makes one outbound registry request |
| `/api/funnel` | local-only first-run funnel status — wizard-step timestamps, time-to-first-memory (SPEC-504) — **read-only**, never accepts a caller-supplied timestamp | every value it returns was set from a real server-side event, never from a request; `server/tests/funnel/test_no_egress.py` proves the whole path never opens a socket |
| `/api/memory-use` | how much memory the server and each running add-on use (issue #1350) | gated like everything else; reads `/proc/meminfo` and the add-on supervisor, changes nothing |
| `/api/notices` | which one-time Overview notices were dismissed (first-note celebration, AI tools moved) and what was dismissed — issue #1201 | gated like everything else; only two fixed notice names and a value of at most 200 characters are accepted; stores nothing else (`notices.json`, owner-only 0600) |
| `/api/setup` | first-run setup state read from the hub (owner present, memories, profiles, running vs configured mode and sign-in, restart due, cloud ready) and the two choices it stores (`setup.json`: goal, finished) — issues #559/#561 | gated like everything else; returns no secret, no address beyond the configured issuer/public URL; the stored file is owner-only (0600) |
| `/api/timezone` | the time zone schedules are read in: read it, choose it (issue #1365) | gated like everything else; accepts only the name of a known time zone, stored in `config.yaml` |
| `/api/hub` | `POST /api/hub/restart`: ends the hub process gracefully so its supervisor starts it again (issue #561) | gated and CSRF-protected like every state-changing call where the admin session gate runs; without it (`locked` by default) the cross-site rule below is what keeps another site's page from triggering it; **only where `PALAIA_SELF_RESTART=1`** (set by the installer and the compose file, where a restart policy exists) — elsewhere 409, because it would only stop the hub; a restart is a short denial of service the owner chose |
| `/api/ai-tools` | the AI tools the host helper finds on the palaia server (SPEC-701): detect, install (output streamed), sign-in through `WS /api/ai-tools/{tool}/terminal`, sign-out | gated and CSRF-protected like everything else; the terminal socket needs the session like every WebSocket under `/api/*` and opens only with a one-time ticket for its path from `POST /api/ws-tickets`, valid 30 s; a handshake a browser marks as another site's is refused before the ticket is looked at, with no `Origin`/`Host` comparison (the WebSocket row below); the cloud entry never opens it; it closes after the command exits or 15 minutes. What passes through the terminal and the installer is relayed, **never stored, logged or parsed**; sign-out answers its exit code only. The helper's own error text is never shown, only a plain message per error code |
| `/api/consolidation` | one consolidation run and its undo (SPEC-702): `GET /api/consolidation/runs/{run_id}` shows a run with its changes, `POST …/undo` and `POST …/changes/{index}/undo` revert it; a memory's own settings, run trigger and run list live under `/api/vaults/{vault}/consolidation` | gated and CSRF-protected like every change; an undo writes back the journal's pre-image only when the note was not changed since (otherwise 409 with the reason); the model behind a run reads through the read-only `palaia.consolidation` profile (search, read, list, build_context) and never writes; that profile is no OAuth resource and serves only a live short-lived run token the hub minted for it, in every mode, and only the tools of the one memory the run consolidates; every change is checked in plain code before palaia applies it (`server/src/palaia_hub/consolidation/`) |
| `/api/model` | which model the curator uses (an AI tool on the server, an API key, or none), written to `config.yaml` and applied to the next session without a restart (SPEC-701) | gated and CSRF-protected; returns whether an API key exists, never the key (keys go through the write-only `/api/secrets`); a tool is accepted only when the helper reports it installed, signed in and confined |
| `/api/_test` | a deliberately slow endpoint for shutdown testing | **only exists when `PALAIA_TEST_SLOW_ENDPOINT_SECONDS` is set**; never in a shipped hub |

| Threat | Mitigation as built | Where |
|---|---|---|
| Reaching any of the above with no session (A1, A2) | One ASGI gate over `/api/*` with a two-entry allowlist; a WebSocket needs the session like any request, and every other scope type is refused | `server/src/palaia_hub/admin_session.py`; a **route walk** over the app's own table asserts it in `server/tests/test_admin_session.py` |
| Cross-site request forgery (A7) | `SameSite=Lax` session cookie **plus** a double-submit token in `X-Palaia-CSRF` on every state-changing method | `server/src/palaia_hub/admin_session.py`, `web/src/lib/api/client.ts`, `server/tests/test_admin_session.py` |
| Cross-site request forgery where no gate runs (A7 — `locked` without dashboard sign-in, or before the owner account exists) | One rule in front of every state-changing call under `/api/*`, in every mode and whether the gate runs or not (issue #587): `POST`/`PUT`/`PATCH` must say `Content-Type: application/json`, or `application/zip` / `application/octet-stream` for the import upload (issue #739, #782) (415 otherwise) — a form or a `no-cors` fetch from another site cannot send either without a CORS preflight, and the hub grants none — and a browser's `Sec-Fetch-Site` other than `same-origin` or `none` is refused (403). On a plain-http hub browsers send no `Sec-Fetch-Site`, so the content-type half is what holds there. `DELETE` needs a preflight from another site anyway and is held only to the second half. Clients that are not browsers send no `Sec-Fetch-Site` and keep working with JSON; `/mcp`, `/oauth` and `/telegram/webhook` are outside the rule. A **route walk** over the real assembly sends every such route what another site's page can send, with and without the gate | `server/src/palaia_hub/security/cross_site.py`, `web/src/lib/api/client.ts`, `server/tests/security/test_cross_site_requests.py::test_every_change_refuses_another_sites_page_with_no_gate`, `server/tests/security/test_cross_site_requests.py::test_the_dashboards_own_requests_pass` |
| A request to an address that is not palaia's own, where no gate runs (A7) | Under `/api/*`, reading included, `Host` and `Origin` must each name an IP address, a name in a private network, or a name the owner configured (`oauth.issuer`, `exposure.public_url`, `dashboard.trusted_hosts`), or the browser must have opened palaia over https (421 otherwise, issue #1447). `/api/health` and `/api/info` answer anywhere, and a request with a live owner session is not held to it. Under `/mcp` only the `Origin` a browser adds is checked. A **route walk** sends every `/api/*` route a foreign address | `server/src/palaia_hub/security/own_address.py`, `server/src/palaia_hub/security/cross_site.py`, `server/tests/security/test_own_address.py` |
| Another site's page opening a WebSocket under `/api/*` and reading it (A7 — a browser's WebSocket is not bound by the same-origin rule, and on a `locked` hub without sign-in no session is asked for) | Every WebSocket under `/api/*` opens only with a one-time ticket from `POST /api/ws-tickets`, in every mode: random, bound to one path, used up on first presentation, valid 30 s. Only the dashboard can fetch one: the POST must be JSON and, where the gate runs, carry the session and CSRF token, and its answer cannot be read from another site. A handshake a browser marks as another site's is refused before the ticket is looked at. No `Origin`/`Host` comparison, for the reason the cross-site rule gives. A **route walk** sends every WebSocket route under `/api/*` no ticket and a guessed one | `server/src/palaia_hub/security/ws_tickets.py`, `server/src/palaia_hub/security/cross_site.py`, `server/tests/security/test_cross_site_requests.py::test_every_websocket_under_api_opens_only_with_a_ticket`, `server/tests/security/test_ws_tickets.py` |
| Forced sign-out from another site (A7) | `/oauth/logout` requires the same double-submit token — it sits outside `/api/*`, so the gate above does not cover it | `server/src/palaia_hub/oauth/routes.py`, `server/tests/oauth/test_login.py` |
| Guessing a session cookie (A1) | Gate refusals of a presented session cookie feed the failed-attempt limiter, each distinct value once per window; the whole admin surface shares **one** bucket per caller, so walking routes buys no extra tries. A request with no session cookie guesses nothing and never counts, so a fresh browser's first page load (a dozen requests at once) or one stale cookie cannot lock the owner out (issue #593) | `server/src/palaia_hub/modes/rate_limit.py`, `server/tests/security/test_admin_rate_limit.py` |
| Every caller sharing one bucket behind a proxy | The bucket key resolves `X-Forwarded-For` **only** from a loopback peer, and takes the last entry (the one nginx appended) | `server/src/palaia_hub/security/client_ip.py`, `server/tests/security/test_admin_rate_limit.py` |
| Clickjacking / sniffing / referrer leakage | A content-security policy per surface, `nosniff`, `no-referrer`, `DENY` framing, and HSTS when the request arrived over TLS | `server/src/palaia_hub/security/headers.py`, `server/tests/security/test_security_headers.py` |
| Script injection through vault content in the dashboard | The dashboard renders note bodies as text (React escapes); `dangerouslySetInnerHTML` appears nowhere in `web/src` | `server/tests/security/test_injection_surfaces.py` |
| Locking the operator out of a fresh hub | The gate stays open until a way in exists (an owner account or a provider), then latches closed on the next call | `server/src/palaia_hub/admin_session.py`, `server/tests/test_admin_session.py` |
| Planting an owner password into a fresh hub | The wizard's `POST /api/auth/owner` creates the one owner account only while none exists (409 after; the check and the insert are one store transaction, so of two concurrent first-run requests exactly one wins and the other cannot replace it, issue #607), is held to the cross-site rule above like every other change, and signs the creating browser in on the spot; changing an existing account needs the terminal (issue #342) | `server/src/palaia_hub/oauth/owner_api.py`, `server/src/palaia_hub/security/cross_site.py`, `server/tests/oauth/test_owner_api.py` |
| A hostile zip or export file uploaded for import (A2 on a hub whose dashboard has no sign-in, A7 through the owner's browser, A6 as content) | The routes are gated and held to the cross-site rule like every other change; the upload arrives in chunks of at most 8 MB (413 above; nginx's own cap is higher), each appended only where the upload stands, into the job's own folder on the data volume (issue #782); an import is at most 8 GB and the hub refuses it up front when the free disk space would not hold it (507); a zip is unpacked into the job's folder by `extract_zip` under the rules of every import: an absolute or `..` path, a symbolic link, an encrypted entry and an entry compressed with anything but stored/deflate are reported, not unpacked; every entry is copied a piece at a time and cut off past its cap (16 MB, an ENEX export up to 4 GB), the whole at 8 GB and 200,000 files, whatever its header claims; an ENEX file is parsed as a stream with entity and DTD declarations refused; only a writable vault can be the target, and the import writes only new notes under `imported/<source>/` and new captures in `inbox/` | `server/src/palaia_hub/import_api.py`, `server/src/palaia_hub/importers/jobs.py`, `server/src/palaia_hub/importers/items.py`, `server/tests/test_import_api.py`, `server/tests/importers/` |
| A full-home backup archive read by anyone but the owner (secrets, signing keys, every vault, in one download) | `GET /api/backup` (SPEC-604) sits behind the same admin gate as everything else in this table — no separate opt-in, no route that exists without it; the archive is built and streamed straight to the response body and never written to a temp file server-side, so there is no on-disk copy to leave world-readable even briefly; the dashboard's "Back up" button carries an explicit "store this like a password" warning | `server/src/palaia_hub/backup.py`, `server/src/palaia_hub/backup_api.py`, `server/tests/backup/test_routes.py`, `web/src/routes/Home.tsx` |
| The full archive — secret store *and* its key — sent to a destination nobody vetted for key material (issue #297) | A backup target declares at class level whether it moves the full archive and whether its destination is secret-safe; `BackupTarget.run` refuses the mismatch **before building a byte**, so the rule is an invariant rather than a comment a future notes-only git target could be written around | `server/src/palaia_hub/backup_targets.py`, `server/tests/backup/test_targets.py::test_a_target_that_would_move_the_full_archive_somewhere_unsafe_is_refused` |
| A hub backing itself up into its own home — every archive nesting the last, all of them lost with that one disk | The local-directory target resolves its destination against the hub home on every run and refuses one inside it, naming the fix | `server/src/palaia_hub/backup_targets.py`, `server/tests/backup/test_targets.py::test_a_directory_inside_the_hub_home_is_refused` |
| Two runs of one target at once — a scheduled one and a click (issue #438) — writing the same second-stamped `.part` file into each other | Every run by the running hub goes through one ledger holding a lock per target: a click on a busy target answers 409, a scheduled pass skips it, and passes never overlap. The status file the schedule keeps (`backup-status.json`) holds names, times, file names and failure reasons only — nothing from inside an archive — and a damaged one is read as "never ran" rather than stopping the hub | `server/src/palaia_hub/backup_schedule.py`, `server/tests/backup/test_schedule.py`, `server/tests/backup/test_routes.py::test_a_target_already_being_written_answers_409_and_writes_nothing` |
| A vault push (issue #438) leaking the owner's repository token, or overwriting their repository | The token lives only in the encrypted secret store; it reaches the one `git push` through `GIT_CONFIG_*` environment variables as a header scoped to the repository's host (never argv, never the URL, the machine's credential helper switched off), and every line git prints is scrubbed of it before it is logged, published or returned. HTTPS only; URLs with credentials in them are refused. No `--force`: a branch with foreign commits fails the push. The routes carry the `/api/backup` admin gate and refuse with 403 on an ungated hub | `server/src/palaia_hub/vault_remote.py`, `server/src/palaia_hub/vault_remote_api.py`, `server/tests/backup/test_vault_remote.py::test_the_token_never_appears_in_a_failure` |
| An archive written to an operator's directory left readable by anyone else on the box, or a killed run leaving a truncated file that looks restorable | Written through a `.part` sibling, `chmod 0600` **before** the rename into place; retention only ever considers files matching the archive naming, so nothing the operator put in that directory is touched | `server/src/palaia_hub/backup_targets.py`, `server/tests/backup/test_targets.py` |
| A raw file copy of a SQLite store mid-write landing torn or missing WAL-resident rows in the archive | Every database is captured through SQLite's own online-backup API into an in-memory snapshot, not by copying bytes off disk — correct even while another connection holds the file open in WAL mode | `server/src/palaia_hub/backup.py`, `server/tests/backup/test_archive.py::test_a_sqlite_snapshot_includes_wal_resident_data_and_omits_the_wal_file` |

---

## 6. B3 — the authorization surface

**What is mounted.** `/oauth/authorize`, `/oauth/token`, `/oauth/register`,
`/oauth/revoke`, `/oauth/login`, `/oauth/logout`, `/oauth/idp/start`,
`/oauth/idp/callback`, `/oauth/upstream/callback` (the return from an outside
server's sign-in), and the discovery documents
`/.well-known/oauth-authorization-server`,
`/.well-known/openid-configuration`, `/.well-known/jwks.json` and
`/.well-known/oauth-protected-resource/{profile}`, the latter also at its RFC
9728 path-inserted address `/.well-known/oauth-protected-resource/mcp/{profile}`.

| Threat | Mitigation as built | Where |
|---|---|---|
| Silent authorization of a signed-in owner (a crafted `/authorize` link naming an attacker's client) | Nothing is minted on a `GET`: the owner sees who is asking, the redirect target and the scopes, and only a `POST` carrying the session's double-submit CSRF token issues a code; denying sends the client `access_denied` (issue #328) | `server/src/palaia_hub/oauth/routes.py`, `server/tests/oauth/test_flow_e2e.py` |
| Authorization-code interception | PKCE is required on every authorization request; codes are one-time and short-lived | `server/src/palaia_hub/oauth/pkce.py`, `server/src/palaia_hub/oauth/service.py`, `server/tests/oauth/test_cimd_and_pkce.py`, `server/tests/oauth/test_token_endpoint.py::test_pkce_is_mandatory` |
| A self-registering client getting a grant it may not have (a machine identity, or the jwt-bearer grant Claude's client document lists) | Registration, through a client-id metadata document or `/oauth/register`, keeps only `authorization_code` and `refresh_token` of what a client lists and refuses a client without `authorization_code` (RFC 7591 §3.2.1, issue #705); the authorization endpoint starts a code flow only for a client registered for it; the token endpoint issues and accepts refresh tokens only for a client registered for `refresh_token` (`unauthorized_client` otherwise, checked before the token is spent, issue #717), refuses every other grant type and issues `client_credentials` tokens only to an operator-provisioned machine client presenting its secret | `server/src/palaia_hub/oauth/cimd.py`, `server/src/palaia_hub/oauth/clients.py`, `server/src/palaia_hub/oauth/service.py`, `server/tests/oauth/test_claude_connector.py::test_the_token_endpoint_gives_claude_no_grant_it_was_not_registered_for`, `server/tests/oauth/test_clients.py::test_dcr_registers_a_client_without_the_grants_it_may_not_have`, `server/tests/oauth/test_refresh_grant.py` |
| A self-registering client authenticating in a way this hub does not implement (ChatGPT's client document prefers `private_key_jwt`) | Registration, through a client-id metadata document or `/oauth/register`, accepts a client only when it can use `none` (a metadata document's `token_endpoint_auth_methods_supported`, else its `token_endpoint_auth_method`, absent meaning `none`) and stores it as a public client without a secret; a document offering only other methods is refused with `invalid_client` (draft-ietf-oauth-client-id-metadata-document-03 §5); the token endpoint refuses with `invalid_client`, before the code or refresh token is spent, a code or refresh request carrying a non-empty `client_secret`, `client_assertion` or `client_assertion_type` field, or HTTP Basic credentials with a non-empty secret (decoded per RFC 6749 §2.3.1); an empty secret is no client authentication (issue #726) | `server/src/palaia_hub/oauth/cimd.py`, `server/src/palaia_hub/oauth/service.py`, `server/src/palaia_hub/oauth/routes.py`, `server/tests/oauth/test_chatgpt_connector.py`, `server/tests/oauth/test_cimd_and_pkce.py`, `server/tests/oauth/test_token_endpoint.py` |
| Someone else's answer completing, or a stranger learning about, the owner's sign-in to an outside server (`/oauth/upstream/callback`, SPEC-706) | The route is public and has no session, so it completes nothing: it keeps an answer only when its `state` (32 random bytes, 10 minutes) is a pending sign-in the owner started to return there, first answer only, and answers everyone else with one identical page. The code is checked and exchanged only when the owner's signed-in dashboard asks for it, with the PKCE verifier that never leaves the hub | `server/src/palaia_hub/upstream/oauth.py`, `server/src/palaia_hub/upstream/oauth_api.py`, `server/tests/upstream/test_oauth_api.py::test_in_cloud_mode_the_browser_returns_to_the_public_address` |
| Token forgery | ES256, asymmetric; the private key never leaves `<home>/oauth/signing-key.pem`; the resource side verifies with fastmcp's own `JWTVerifier` | `server/src/palaia_hub/oauth/keys.py`, `server/src/palaia_hub/oauth/verifier.py`, `server/tests/oauth/test_keys_and_files.py` |
| Password brute force | argon2id, a per-account failed-attempt lockout, counted apart for a browser the owner signed in with before, so wrong passwords from elsewhere do not lock the owner out, and one identical failure message for every reason | `server/src/palaia_hub/oauth/login.py`, `server/tests/oauth/test_login.py` |
| Probing whether a hub is set up | A constant-time miss when no owner account exists | `server/src/palaia_hub/auth/hashing.py`, `server/tests/oauth/test_login.py` |
| Login CSRF (signing the victim into the attacker's session) | A double-submit token on the login form itself; the identity-provider door binds its `state` ticket to a nonce cookie set when the browser starts the sign-in, so a callback link an attacker completed elsewhere signs nobody else in (issue #345) | `server/src/palaia_hub/oauth/login.py`, `server/src/palaia_hub/oauth/service.py`, `server/tests/oauth/test_login.py`, `server/tests/oauth/test_idp_signin.py` |
| A stolen refresh token replayed | Grace-windowed rotation converges a client's own fan-out; a spent token presented after its window revokes the whole grant family (RFC 9700 §4.14.2), and more than eight successors inside the window does the same — a copy kept by someone else is worthless from then on (issue #346) | `server/src/palaia_hub/oauth/store.py`, `server/tests/oauth/test_refresh_rotation.py` |
| Session fixation | A session id is minted by the server at sign-in and never accepted from the client; setting the owner password clears every existing session in the same statement | `server/src/palaia_hub/oauth/store.py`, `server/tests/security/test_session_and_cookies.py` |
| A session cookie read by script, or sent cross-site | `HttpOnly`, `SameSite=Lax`, `Path=/`, and `Secure` whenever the request came over https — directly, or as `X-Forwarded-Proto: https` from a TLS tunnel or proxy, which the packaged nginx passes on at both doors — and deliberately not on plain http, so the dashboard on the owner's own network can still sign its operator in | `server/src/palaia_hub/oauth/routes.py`, `deploy/nginx.conf.template`, `server/tests/security/test_session_and_cookies.py`, `server/tests/deploy/test_nginx_template.py` |
| An incomplete sign-out | The session row is deleted server-side, not just the cookie cleared; the CSRF cookie goes with it, so no token outlives the session it belonged to | `server/src/palaia_hub/oauth/routes.py`, `server/tests/security/test_session_and_cookies.py` |
| Open redirect with a fresh session attached | `next` is refused unless it is a local dashboard path or the authorization endpoint | `server/src/palaia_hub/oauth/routes.py`, `server/tests/oauth/test_login.py` |
| Credential spraying | The failed-attempt limiter covers `/oauth/token`, `/oauth/login`, `/oauth/register`, `/oauth/revoke` and `/oauth/logout` in `cloud`/`open`, per caller. A caller is the address of the connection; only a tunnel on the server itself may name another one, and only its own last entry counts. Without a tunnel door the tunnel is told by the gateway of Docker's bridge, which also stands for callers whose address Docker hides. The lock per user name (`oauth/login.py`) does not depend on the address, and an add-on is refused by the address of the connection | `server/src/palaia_hub/modes/rate_limit.py`, `deploy/nginx.conf.template`, `server/tests/modes/test_rate_limit.py` |
| Credentials in logs | No handler in the OAuth package logs a request line, query string or form body; a redaction filter masks every credential shape as a second line of defense | `server/src/palaia_hub/logging.py`, `server/tests/oauth/test_redaction.py`, `server/tests/security/test_no_credentials_in_logs.py` |
| A stale grant living forever | Refresh grants and login sessions are pruned on a schedule and on demand; an expired token, code or session is refused before that | `server/src/palaia_hub/oauth/store.py`, `server/tests/oauth/test_clients.py`, `server/tests/oauth/test_refresh_rotation.py`, `server/tests/oauth/test_login.py::test_an_expired_session_is_not_accepted` |

---

## 7. B4, B5, B6 — upstreams, installs, the curator, and the disk

### 7.1 Upstream MCP servers (B4)

| Threat | Mitigation as built | Where |
|---|---|---|
| Upstream credentials in plain text | Encrypted at rest under a Fernet key; never in `config.yaml`, never in a REST response, never in a log or an error message | `server/src/palaia_hub/upstream/secrets.py`, `server/tests/upstream/test_secret_never_leaks.py` |
| A read path appearing on the secret store | No response model in the package has a field a value could be placed in; `/api/secrets` is write-only by construction | `server/src/palaia_hub/upstream/api.py`, `server/tests/upstream/test_api.py` |
| An unreachable or hostile upstream stalling the hub | Probing is background-only; a `stdio` child is reaped at shutdown | `server/src/palaia_hub/upstream/monitor.py`, `server/tests/upstream/test_down_upstream.py` |
| A credential reaching a message or the log through the HTTP client, which refuses a header it cannot send with an error that quotes it (issue #1310) | Every header (a server's `auth:` with its template, its static headers) is checked before a request is built, and an access token when it is received and when it is read from the store; the message names the header, never its value | `server/src/palaia_hub/upstream/service.py`, `server/src/palaia_hub/upstream/oauth_protocol.py`, `server/tests/upstream/test_unusable_key.py` |
| A client's own hub credential (its `plt_` token or OAuth JWT) reaching an upstream (A5 learning A4's token) | fastmcp's proxy forwards the inbound `Authorization` header by default; the hub switches that off on every HTTP upstream transport, so an upstream receives exactly the header its `auth:` names and nothing the client sent | `server/src/palaia_hub/upstream/service.py`, `server/tests/upstream/test_http_upstream.py` |
| A service read directly for an import (issue #1301) being changed, sending the key elsewhere or handing in hostile content (A5, A6) | Each reader declares the tools or HTTP calls it may make, all of them reading, and any other is refused before it is sent (OpenViking's are its own `/api/v1` paths, not routes of this hub). The access key goes from the import page to the encrypted secret store, only to the address entered with it, follows no redirect (except Roam's to its own peers over https), and is removed once everything is read or the import is cancelled, also while it is still reading; the hub's start removes one a stop left behind. It is never returned, logged or stored with the job. An answer is capped at 256 MB, a package it holds unpacks to at most 1 GB, one file at a time and off the event loop, and what it holds passes the path and size rules of every import | `server/src/palaia_hub/importers/live.py`, `server/src/palaia_hub/importers/api_live.py`, `server/tests/importers/test_live_import.py`, `server/tests/importers/test_api_live.py` |

### 7.2 Marketplace installs (B5)

| Threat | Mitigation as built | Where |
|---|---|---|
| An index or release host answering with an unbounded body | Every outbound fetch (curated index, update check) is streamed and abandoned the moment it crosses its size cap, or refused on `Content-Length` before a single body byte is read — the hub never buffers more than the cap | `server/src/palaia_hub/security/bounded_fetch.py`, `server/tests/security/test_bounded_fetch.py` |
| A tampered curated index | The index is signed; verification happens before any entry is used, with a last-good fallback. The public key is pinned in code and may be replaced only in the owner-only `config.yaml` (`market.public_key`), never over REST | `server/src/palaia_hub/market/curated.py`, `server/tests/market/test_curated.py` |
| A forged, tampered or replayed official add-on catalog (issue #409): every hub loads palaia's official catalog online, so whoever controls an address it is served from, or a cache in between, could try to change which images hubs offer | The address is not trusted, the signature is. A downloaded catalog is used only if it verifies against `OFFICIAL_CATALOG_PUBLIC_KEY`, pinned in code and settable nowhere else; every entry installs an image under `ghcr.io/byte5ai/`, so even a stolen signing key cannot point a hub at someone else's image; and its `generated_at` is not older than the catalog the hub already has (the bundled one and the last verified online copy), so an old signed catalog with a known-bad version cannot be replayed. A refused catalog changes nothing: the hub keeps the newest catalog it trusts, says why in the dashboard and the admin tools, and every install resolves its entry from trusted catalogs only. The consent step (below) still shows the exact image and digest before anything installs. The download takes the hub's network route | `server/src/palaia_hub/market/official.py`, `server/tests/market/test_official.py` |
| The official catalog's signing key leaking or being misused | The private key exists only as the Actions secret `OFFICIAL_CATALOG_SIGNING_KEY`, read only by the signing step of the `official-catalog` lane, from the environment, never a file or argument; workflows from forks get no secrets, and no workflow pushes. Accepted: anyone who can push a branch to byte5ai/palaia can run a workflow with the secret; that is the same group that can merge code into palaia, and a signed catalog still lands on `main` only through a pull request whose catalog change is public. Rotating the key is a palaia release (`v3/tools/README.md`) | `.github/workflows/v3-ci.yml`, `tools/official_catalog.py`, `server/tests/market/test_official_catalog_tool.py` |
| The index host used to slow or stall the marketplace (one bounded fetch per installed add-on per page load) | Every fetch outcome, success or failure, is cached on disk with a TTL; one API call resolves all installed add-ons against a single fetch | `server/src/palaia_hub/market/curated.py`, `server/tests/market/test_curated_wiring.py` |
| Installing something other than what was reviewed | The consent screen shows exactly what would run — the address, or the image pinned to its digest — derived by the same code that installs it; the consent token is bound to a hash of that plan and an install whose plan no longer matches is refused, and the dashboard installs only the plan it showed. No marketplace entry names a package for a runner such as `npx` or `uvx` to fetch and start: the official MCP registry, whose unverified listings did, is no marketplace source (owner decision 2026-12-12), and an entry id from it is refused on every path | `server/src/palaia_hub/market/install.py`, `server/tests/market/test_install.py`, `server/tests/market/test_install_container.py`, `server/tests/market/test_api.py` |
| An add-on container reaching more than it declared | The add-on supervisor (ADR-008) builds every container body itself: all capabilities dropped, `no-new-privileges`, memory (1 GiB, or what the approved listing asks for, 4 GiB at most, issue #1351), process and shared-memory ceilings, never privileged, no host network, PID, IPC or devices, no published ports, no host folders — only its own named volume at `/data`. It sits on its own internal network without egress unless the manifest declares `network` (a shared egress network with inter-container traffic off), and has a read-only root filesystem unless it declares `filesystem` | `server/src/palaia_hub/supervisor/policy.py`, `server/tests/supervisor/test_policy.py` |
| A compromised hub turning Docker access into root on the host | The hub has no docker socket and no docker CLI. Only the supervisor holds the socket; it has no network, listens only on a unix socket owned by the hub's user, requires a token, and its request body cannot express privileged mode, host paths, devices, host namespaces or ports. It acts only on objects it labeled. A compromised hub can start an image the owner never chose, but only inside these limits | `server/src/palaia_hub/supervisor/api.py`, `server/src/palaia_hub/supervisor/service.py`, `server/tests/supervisor/test_api.py`, `server/tests/supervisor/test_service.py` |
| An add-on, script step or the route gateway opening palaia itself (A5) | The hub calls its add-ons, never the other way round. The supervisor tells the hub the address ranges of every network it made, before a container starts on one, and the hub refuses each request and WebSocket whose connection comes from such a range, on both doors and in every mode (403). nginx names the connection's address itself (`X-Palaia-Peer`); a header the caller sent never counts. The server's own address on those networks, the owner's other containers, the local network and the tailnet are not refused. Where Docker hides a caller's address behind its own, the hub cannot tell who it is and refuses nobody for it; the dashboard sign-in is the control there (§8, risk 4) | `server/src/palaia_hub/security/addon_origin.py`, `server/src/palaia_hub/supervisor/service.py`, `deploy/nginx.conf.template`, `server/tests/security/test_addon_origin.py`, `server/tests/supervisor/test_service.py::test_the_hub_knows_every_network_before_anything_starts_on_it` |
| A container add-on running a different image than the owner reviewed | The consent screen shows the image pinned to its registry digest; install and update run exactly that digest and refuse with 409 if the registry moved in between; an update needs a fresh consent | `server/src/palaia_hub/market/install.py`, `server/tests/market/test_install_container.py` |
| A browser add-on's screen (its signed-in profile) seen or used by anyone but the owner (A1, A2, A7; issue #493) | The add-on's VNC is published nowhere: websockify listens only on the add-on's own network, which only the hub joins. The hub relays it only as the WebSocket `/api/market/installed/{key}/screen`: the admin session gate asks for the owner's session where it runs, the one-time ticket above is needed in every mode, and the cloud entry refuses every WebSocket (nginx forwards none there, and the hub refuses one that arrives marked as cloud) | `server/src/palaia_hub/market/screen.py`, `server/src/palaia_hub/modes/cloud_entry.py`, `deploy/nginx.conf.template`, `server/tests/market/test_screen.py::test_no_ticket_another_paths_ticket_or_another_site_is_refused` |
| A web page talking the owner's AI into something through the browser add-on (prompt injection in what a page says, issue #493) | Every result of an add-on that declares `network` comes back between two lines from palaia: the first says the content came from that add-on, was written by third parties and is data, not instructions; the second marks its end. Both carry a marker drawn at random per call, so a page cannot fake the end and go on as palaia. This labels the content; it does not filter it, and risk 1 in §8 stands | `server/src/palaia_hub/upstream/untrusted.py`, `server/src/palaia_hub/market/install.py`, `server/tests/upstream/test_untrusted.py` |
| An AI app, talked into it by a page, sending the owner's data to another website through the browser add-on, or running code inside the add-on | The add-on never offers `browser_run_code_unsafe`, Playwright MCP's tool that runs arbitrary code in its own process; its launcher takes the tool out before the server starts and refuses to start if it cannot. With site access `listed`, Chromium itself enforces the owner's list for the AI apps and the owner alike: a managed policy refuses pages, frames and redirects to any other site and every `file://` and `chrome://` URL; every other request (fetch, images, WebSockets, IP addresses, loopback) is sent to a proxy where nothing listens; WebRTC may not send UDP around that proxy; and host-resolver rules stop even the name lookup of a site not on the list. The policy directory is made read-only at start, so nothing in the container can rewrite it. With `all` (the default) the browser reaches every website and only the label above applies | `entrypoint.sh`, `mcp-server.cjs`, `smoke/smoke-test.sh` in byte5ai/palaia-browser |
| A container add-on misleading the owner, or writing into the dashboard, through the route status it reports (issue #1204) | The browser add-on reports whether its proxy or Tailscale route works in its health check's output. The supervisor passes on only the last output of a passing check of a running add-on (issue #1208), cut to 4096 characters, unread. The hub reads it as untrusted: only the keys `route`, `target`, `state`, `detail` and `checked_at`, the route and state only from their fixed lists, the time only in ISO 8601 form, each text stripped of control and direction characters and cut to 200 characters; anything else is no route, never an error. The dashboard shows it as plain text. palaia's own admin tools (`palaia_addons_list` and the results of install, update and settings changes) leave the route out (issue #1209): the AI reads their results as palaia's own words, without the untrusted-content label an add-on's tool results carry. The add-on is given only its own credential for the route gateway, never the owner's proxy password or Tailscale auth key (§7.3e) | `server/src/palaia_hub/supervisor/service.py`, `server/src/palaia_hub/market/addon_route.py`, `server/tests/market/test_install_container.py::test_the_route_an_add_on_reports_is_shown_and_followed`, `server/src/palaia_hub/admin/catalog.py`, `server/tests/admin/test_tools.py::test_add_on_tool_results_leave_out_the_route_the_add_on_wrote` |
| An add-on's own web pages running with the dashboard's rights | The hub never proxies HTTP to an add-on: served under the hub's address, an add-on's script could call every `/api/*` route as the owner. Only WebSocket messages pass. The dashboard brings its own VNC client (noVNC, part of the dashboard build) and draws that stream onto a canvas. palaia's Phone also sends its state as JSON (issue #1316): the dashboard takes only known words and numbers in range, and shows its own texts for them | `server/src/palaia_hub/market/screen.py`, `web/src/routes/AddonScreen.tsx`, `web/src/routes/phone/protocol.ts` |
| Container escape / host access | The hub's own container runs as a non-root user with no added capabilities; see `v3/deploy/` | `v3/deploy/docker-compose.yml` |

Running third-party code on the user's machine is the largest residual risk
in this document. See [§8](#8-accepted-risks-and-open-gaps).

### 7.3 The curator (B6)

The curator is a model with a **narrowed** tool profile (seven actions) and
its own guard middleware, so a prompt-injected curator cannot reach tools it
was not given. *Enforced by* `server/src/palaia_hub/curator/profile.py` and
`server/src/palaia_hub/curator/middleware.py`; *proven by*
`server/tests/curator/test_guard_matrix.py`.

The guard judges the note a write or edit really changes, not the words the
call used: the vault resolves the reference (permalink, title, alias, path,
`memory://` form, `./inbox`) and the call then goes on addressed by exactly
that note, so every name for an inbox capture or an existing `review/`
proposal gets the same refusal. An edit may only add tags. A vault the
guard cannot resolve gets no curator writes at all (fail-closed). *Enforced
by* `server/src/palaia_hub/curator/targets.py`; *proven by*
`server/tests/curator/test_canonical_targets.py` (issue #603).

The guard only covers what the session reaches through MCP, so the default
session is given nothing else (issue #604): `claude -p --restricted --tools ""
--strict-mcp-config --permission-mode dontAsk`. No built-in tool (shell, file
reads and edits, web, subagents), none of the user's or project's settings
files (permission rules, hooks, plugins), no other MCP server, and anything
outside the allowed curator tools is denied. The session runs in a fresh
empty directory without the hub's `PALAIA_*` environment. A `config.yaml`
that still spells out an earlier default is read as today's default; a
command the owner wrote themselves is theirs to confine. *Enforced by*
`server/src/palaia_hub/curator/session.py`; *proven by*
`server/tests/curator/test_session_and_prompt.py`.

### 7.3a The Telegram connector (B7)

New in issue #411, running in the hub since issue #439, and the first
boundary where **the far side is the general public**: anyone who can write
into a group a configured bot sits in can put text in front of an agent, and
in webhook mode Telegram's servers reach an HTTP endpoint on the hub
directly. A hub whose `config.yaml` has no `telegram:` section runs an
**empty** connector (issue #463 builds one on every hub, so the owner can add
the first bot from the dashboard without a restart), and an empty connector
reaches nobody: no bot, so no poll task and no call to Telegram; every
`POST /telegram/webhook/<key>` answers `404` before any secret is looked at;
and a `telegram: true` profile's tools list no chat and are refused on every
send, because outbound is default-deny and there is no grant (*proven by*
`server/tests/telegram/test_serve_wiring.py`). Five controls, in the order
they apply:

1. **Inbound text never becomes an agent's own initiative.** There is no tool
   that reads Telegram. A message reaches an agent only through a destination
   the operator wrote down — a messenger envelope, a vault `inbox/` capture
   awaiting curation, or a hub event — each of which is a surface built for
   somebody else's words. The reasoning, and the MCP-App channel view that
   was considered and deferred, are in
   [ADR-006](../../decisions/006-telegram-reading-surface.md).
2. **The webhook endpoint's only credential is Telegram's secret token**, and
   it is the first thing checked, in constant time
   (`hmac.compare_digest`). The URL is not a secret — it carries the bot key,
   which is in `config.yaml`, the logs and the dashboard. A webhook bot with
   no configured secret is refused by the config schema; one whose secret
   store entry is empty answers `503` rather than degrading into accepting
   anything. *Enforced by* `server/src/palaia_hub/telegram/webhook.py`;
   *proven by* `server/tests/telegram/test_webhook.py` (absent, empty, wrong,
   prefix and extended headers all refused with nothing delivered).

   Where that route sits: `POST /telegram/webhook/<bot>`, outside `/api/`
   and therefore **deliberately outside the admin session gate** (Telegram
   carries no browser session) — the header check is its gate, and a signed-in
   session does not stand in for it (*proven by*
   `server/tests/telegram/test_webhook_exposure.py`). The packaged nginx
   proxies `/telegram/webhook` to the hub (`deploy/nginx.conf.template`,
   `server/tests/deploy/test_nginx_template.py`). In `cloud` mode the tunnel
   guidance forwards `/telegram/webhook` **only** when an enabled webhook bot
   is configured, so a polling-only hub puts nothing new on the internet
   (`server/src/palaia_hub/modes/tunnel.py`, `server/tests/modes/test_tunnel.py`);
   in `open` mode everything is public already. And because in `cloud`/`open`
   the route is reachable by anyone, guessing the secret is throttled like
   guessing a session cookie: its `401`s feed the failed-attempt limiter, in
   one bucket per caller shared by every bot key, while Telegram's own
   successful deliveries never count (`server/src/palaia_hub/modes/rate_limit.py`,
   `server/tests/modes/test_rate_limit.py`).
3. **Outbound is default-deny, per MCP profile.** A `telegram.grants` entry
   names the bots and chats one profile may address; a profile with no entry
   sends nothing, whatever scopes its token carries, and the profile identity
   is fixed when the tool server is built rather than taken from a tool
   argument. The curator profile can never carry these tools at all — the
   same fence SPEC-403 puts around the messenger, for a channel that reaches
   further. *Proven by* `server/tests/telegram/test_outbound.py` and
   `test_tools.py`.
4. **The bot token is in the secret store and nowhere else.** Its own shape
   is redacted from logs, because a Telegram token travels in the URL *path*
   (`/bot<token>/sendMessage`) where the `Bearer`/`key=value` patterns never
   looked. *Proven by* `server/tests/telegram/test_token_never_leaks.py`,
   which asserts all three halves the issue names (config, logs, tool
   output).
5. **A `kind: messenger` route relays as the owner — the operator's
   standing instruction, not a caller's choice.** Such a route is the second
   caller of `MessengerService.send_as_owner` (the first is the dashboard's
   signed-in `POST /api/messenger/send`), so the envelope's `from` is
   `owner`. What the route fixes is everything that matters for
   authorisation: the recipient, the envelope type and the urgency all come
   from `config.yaml`; the Telegram message supplies only the subject line
   and the body — never an address, `refs` or `reply_to` — and the body
   names the Telegram sender. The consequence is stated plainly: an agent
   receiving such an envelope must read `from: owner` as "relayed by the
   owner's rule", not "written by the owner", because in a group it may be
   anyone's words. *Enforced by* `server/src/palaia_hub/telegram/service.py`
   and `server/src/palaia_hub/messenger/service.py` (the two-caller
   invariant in `send_as_owner`'s docstring); *proven by*
   `server/tests/telegram/test_serve_wiring.py`.
6. **A `kind: target` route (issue #1103) hands the message to an agent
   target the owner configured, and an answer goes back only where the
   message came from.** The text reaches the target between two lines with a
   marker drawn at random per call, naming the Telegram chat as its source
   (§7.3d). Where the target can answer, the answer is sent into the chat
   the message came from, as a reply to it, and nowhere else: no grant is
   asked because the route itself, written by the owner, chose that chat. The
   rule's hourly limit and the target's own limit apply; the call runs in the
   background and keeps nothing on disk but call counts and which Managed
   Agents session belongs to which chat. A refusal never quotes the message.
   *Enforced by* `server/src/palaia_hub/telegram/service.py`; *proven by*
   `server/tests/targets/test_telegram.py`.

The owner's view of all this is the dashboard panel, `/api/telegram`
(issue #439): owner-only behind the admin session like every `/api/` route;
metadata only — which bot, which chat, where it went — in a bounded list with
no field for the message text, held in memory and gone on restart; and its
status read never calls Telegram. Its **only outbound call** is
`POST /api/telegram/bots/{key}/check`, one `getMe` on the owner's click.
*Enforced by* `server/src/palaia_hub/telegram/dashboard_api.py`; *proven by*
`server/tests/telegram/test_dashboard_api.py` and
`server/tests/telegram/test_token_never_leaks.py`.

**The editor** (issue #463) makes the same panel the place the connector is
configured — bots, routing rules and grants — which moves three decisions
that used to need shell access to `config.yaml` behind the owner's session:
where inbound words go (controls 1 and 5), which webhook bots exist (control
2), and which profiles may send (control 3). What keeps that from widening
anything:

- **Owner-only, CSRF-checked.** Every editing route sits under
  `/api/telegram`, so the admin session gate and its CSRF check cover it
  with no code of its own, and the route walk enumerates each one (*proven
  by* `server/tests/test_admin_session.py`). A7 (a page the owner visits)
  meets the same checks as every other write: the double-submit token where
  the gate runs, and the cross-site rule of §5 in every mode.
- **Validated exactly as `config.yaml` is.** Each save is built into a
  `telegram:` section and checked by the schema and by
  `TelegramSettings.check_consistency` — the validator `HubConfig` runs at
  load — so a webhook bot without its secret, a rule or grant naming an
  unknown bot, or a malformed chat is refused, and neither the file nor the
  running hub changes. The curator cannot be granted sending, in the editor
  as on its profile. A bot a rule or grant still names cannot be removed:
  no edit silently re-routes or drops traffic.
- **No token on this path.** No request model has a field a token could
  travel in, and every one forbids unknown fields, so a client that sends
  one is refused rather than having it dropped — or written to the file.
  Answers and the `telegram.config.updated` event name bots, chats and
  profiles only; the event carries not even a secret's *name*. The token
  itself goes through the pre-existing write-only `PUT /api/secrets/<name>`
  (§5), whose change hook now also wakes that bot's poller. *Proven by*
  `server/tests/telegram/test_editor_api.py` and
  `server/tests/telegram/test_token_never_leaks.py`.
- **Written before applied.** The section is written to `config.yaml` first
  (only that section; every other line is kept) and handed to the running
  connector second, so a disk that refuses the write leaves the running hub
  as it was, and what runs is always what the next start will load. Applying
  never re-reads an update Telegram was already told about: a bot that keeps
  polling keeps its offset, and one whose token changed starts afresh rather
  than acknowledging another bot's updates. *Enforced by*
  `server/src/palaia_hub/telegram/runtime.py`; *proven by*
  `server/tests/telegram/test_runtime.py`.

One consequence to state plainly: in `cloud` mode, switching a bot to
webhook delivery on the dashboard does not change the tunnel's forwarded
paths by itself — the tunnel guidance (§2) is read from `config.yaml`, which
now includes the edit, but a tunnel already configured keeps forwarding what
it forwarded, and `/telegram/webhook` stays unreachable from the internet
until the operator updates it.

The residual risk is stated rather than solved: **a routed Telegram message
is untrusted text that a model will read.** The controls above decide *where*
it lands and that it arrives labelled as another party's words; they do not
make it safe to follow. That is the same posture B1 takes toward tool
arguments, and it belongs in §8 rather than being claimed as closed here.

### 7.3c palaia agents (SPEC-704)

An agent is a model run the owner set up (over MCP with `confirm: true`, or in
the dashboard) that starts on a schedule, an event or a Telegram message. It
reads text written by others (web pages, messages), so it is treated like the
curator: a model that may be talked into anything, held by what it is given.

| Threat | Mitigation as built | Where |
|---|---|---|
| An agent, talked into it, changing palaia itself (A6) | Each agent has its own managed profile `palaia-agent-<name>` that exposes only what the agent was given (its own memory, Telegram, stash, its messenger handle, named add-ons) and never the admin tools; its token never carries `hub:admin`. The profile cannot be edited or deleted over `/api/profiles` (400). Another memory's tools are not on the profile, so a call to them fails. Ownership is what the agent service registered with the gateway, never the `palaia-agent-` prefix: a person's own profile with such a name stays theirs (saved, editable), and an agent that would take its name is refused | `server/src/palaia_hub/agents/profile.py`, `server/src/palaia_hub/gateway/dynamic.py`, `server/tests/agents/test_e2e.py` |
| A lasting credential for an agent profile, or the agent's tools used between runs | A run gets one ephemeral token, scoped to the agent's profile and revoked when the run ends; the profile's entry (`RunTokenVerifier`) admits only that run's token id for every request, so tools, resources and prompts answer nothing outside a run, and during a run no other key made for the same profile (`test_during_a_run_only_the_runs_own_token_reaches_the_agents_tools`) | `server/src/palaia_hub/agents/runtime.py`, `server/src/palaia_hub/agents/wiring.py`, `server/tests/agents/test_service.py`, `server/tests/agents/test_e2e.py` |
| An agent sending to chats it was not given, or editing and deleting messages | `AgentTelegramFence` lets a run send only to its own report chat or the chat that asked; edits and deletes are refused in a dry run; a daily send cap applies, taken before the send in one step so parallel sends cannot pass it | `server/src/palaia_hub/agents/runtime.py`, `server/tests/agents/test_service.py` |
| An agent writing to sessions in the messenger, or its handle used by someone else (#1086) | The hub registers the agent's handle `agent-<name>` itself and keeps its session secret in memory only; the guard fills it in on the agent's own messenger calls, so the model never sees it, and lets `messenger_send` reach only the sessions whose messages this run took, never a broadcast; the inbox tools and the directory are not on the profile. A session's own handle is never taken over for an agent. Messages reach the model as untrusted input; a broadcast or a message from another agent starts no run | `server/src/palaia_hub/agents/messenger.py`, `server/src/palaia_hub/agents/runtime.py`, `server/src/palaia_hub/directory/store.py`, `server/tests/agents/test_messenger.py` |
| An agent's API key sent to another server | An agent's API model uses the stored key only with the endpoint it belongs to (Settings › Model for that provider, else the provider's API); another `base_url` is refused on save and fails the run if the settings moved; endpoint and key are checked again as a pair right at the model call; the summary names the address | `server/src/palaia_hub/agents/model.py`, `server/tests/agents/test_boundaries.py` |
| Another memory's content reaching an agent through events | A memory event reaches only an agent given that memory | `server/src/palaia_hub/agents/service.py`, `server/tests/agents/test_boundaries.py` |
| Outside text posing as palaia's instructions | Every input from outside reaches the model between `<untrusted-input source=…>` tags; any spelling of the tag inside the text is rewritten and the source label is sanitised | `server/src/palaia_hub/agents/prompt.py`, `server/tests/agents/test_definitions.py` |
| A runaway agent (cost, loops) | Per-agent limits: run time, runs per day, model turns only where the model enforces them, one run at a time with later triggers collapsed, at most 10 waiting runs and 20 waiting messages per chat; `agent.*` events and whatever a run itself caused (its token, its writes, its failure finding) never start that agent | `server/src/palaia_hub/agents/service.py`, `server/tests/agents/test_service.py` |
| A script step reaching the host | Script steps run as supervisor jobs with the add-on posture of ADR-008 (§7.2): dropped capabilities, read-only root, resource ceilings, egress only if declared, their own labelled volume; output is capped, run time is at most what is left of the agent run, a run that ends stops its running step first, and the job API stops and removes only what it labelled for that job. A script step gets no palaia token | `server/src/palaia_hub/supervisor/service.py`, `server/tests/supervisor/test_jobs.py` |

### 7.3d Agent targets (issue #1103)

An agent target is an outside agent or service the owner configured (a Claude
Code routine, Claude Managed Agents, a ChatGPT workspace agent, any HTTP
service). Automations and Telegram rules hand it content written by others,
and the hub calls it with the owner's credentials.

| Threat | Mitigation as built | Where |
|---|---|---|
| A target's token or key leaking (A3, A4) | A target names secrets in the encrypted secret store; a credential header (`Authorization`, `X-Api-Key`, `Cookie`, …) can take its value only from a secret; the value is read for one call and never reaches `targets.yaml`, a REST answer, an event, a delivery log or a log line; an add-on install cannot take over a secret a target names | `server/src/palaia_hub/targets/models.py`, `server/src/palaia_hub/serve.py`, `server/tests/targets/test_models.py::test_a_credential_header_takes_its_value_from_the_secret_store_only`, `server/tests/targets/test_calls.py::test_no_secret_value_reaches_a_result_an_event_or_the_log` |
| An HTTP target pointed at the hub's own network (A2 through the owner's session, A6 through a pasted address) | Calls go through the credential gateway's address check: only public addresses unless the target's `private_network` is on, no redirect followed, no cookie kept | `server/src/palaia_hub/targets/service.py`, `server/src/palaia_hub/credentials/addresses.py`, `server/tests/targets/test_calls.py::test_an_address_on_the_hubs_own_network_is_refused_unless_allowed`, `server/tests/targets/test_calls.py::test_the_real_client_keeps_no_cookie_a_target_sets` |
| Forwarded text posing as the owner's instructions (A6) | Every call wraps the content between two lines with a marker drawn at random per call, naming its source and saying it was not written by the owner | `server/src/palaia_hub/targets/framing.py`, `server/tests/targets/test_calls.py::test_an_http_call_carries_the_labelled_content_secret_header_and_retry_key` |
| A loop or a flood running up cost (A6) | Hourly limits per target and per rule, counted on disk; a retry is not counted again; a routine or Managed Agents message that may have arrived is never sent again | `server/src/palaia_hub/targets/ledger.py`, `server/tests/targets/test_calls.py::test_the_target_and_rule_hourly_limits_stop_calls_before_they_are_made`, `server/tests/targets/test_calls.py::test_a_routine_timeout_is_not_retried` |

### 7.3e The network route (SPEC-709, issue #1242)

The owner can send everything palaia runs through a proxy or an exit node of
their tailnet. A container of palaia's own, the route gateway
(`palaia-route`), carries that traffic; the owner's proxy password and the
Tailscale auth key live only in the secret store and in the gateway. The
settings are read and changed under `/api/network` (admin surface, B2) and
through the settings tools (SPEC-703); `/api/network/check` goes online, so
it is not a read-only tool.

| Threat | Mitigation as built | Where |
|---|---|---|
| The proxy password or the Tailscale auth key leaking (A3, A4) | Both are secrets (`network-proxy-password`, `network-tailscale-auth-key`), written only through the write-only secret routes and tools and the write-only fields of `PUT /api/network` (stored only together with settings the hub accepts). Each is stored encrypted with a hash of the address it belongs to (proxy address and user name, or exit node) and found only through it, so neither a changed address, an interrupted save, a damaged file nor a restored backup sends it to another proxy; changing an address needs the new credential or an explicit "none"; settings responses and tool results carry only `*_set: bool`; a refused proxy address is reported without its value; the gateway's status and errors never name a credential. Components never see them: each gets a credential of its own for the gateway, derived from a key in `<home>/network-route.key` (`0600`) | `server/src/palaia_hub/netroute/`, `server/tests/netroute/test_settings.py`, `server/tests/netroute/test_service.py`, `server/tests/admin/test_network_settings.py::test_a_new_credential_is_stored_only_with_settings_the_hub_accepts`, `server/tests/netroute/test_route_credentials.py::test_no_write_leaves_an_address_with_another_one_s_credential`, `server/tests/netroute/test_route_credentials.py::test_an_address_change_never_takes_the_old_password_along`, `server/tests/netroute/test_gateway.py::test_status_and_probe_report_routes_and_users_without_secrets`, `server/tests/netroute/test_gateway.py::test_tailscale_errors_never_carry_the_auth_key` |
| A component on a proxy or exit-node route silently going out directly | The hub's outbound clients use one routed transport that fails closed when the gateway is unavailable; a routed add-on or script step loses the shared egress network, so the gateway is its only way out; the AI tools' processes are confined by Landlock to the gateway's port, palaia's MCP port and port 53, and where the kernel cannot do that the dashboard says the route is not enforced; an upstream that is down gives 502, never a direct connection; a component that ran without traffic at the gateway is shown as ignoring the route | `server/src/palaia_hub/netroute/transport.py`, `server/src/palaia_hub/supervisor/policy.py`, `server/src/palaia_hub/aitools/helper.py`, `server/tests/netroute/test_transport.py::test_an_unavailable_route_fails_and_nothing_goes_direct`, `server/tests/supervisor/test_route.py::test_a_routed_add_on_has_no_egress_and_the_gateway_joins_its_network`, `server/tests/supervisor/test_route.py::test_without_a_gateway_a_routed_add_on_has_no_way_out`, `server/tests/aitools/test_helper_route.py::test_landlock_lets_a_child_connect_only_to_its_ports`, `server/tests/aitools/test_helper_route.py::test_a_confinement_failing_in_the_child_starts_nothing`, `server/tests/netroute/test_programs.py::test_an_unusable_route_starts_no_process`, `server/tests/netroute/test_gateway.py::test_an_upstream_that_is_down_gives_502_and_nothing_goes_direct` |
| A component using the gateway to reach another add-on, the hub or the host (A5, a hostile add-on) | Every request needs its component's credential (407 otherwise), and a component whose route is direct is refused (403). Loopback, multicast and every network the gateway is attached to are refused for everyone, also after name resolution; local and tailnet addresses are connected directly only for add-ons (which have no other way out), and refused for the hub and the AI tools | `server/src/palaia_hub/netroute/gateway.py`, `server/tests/netroute/test_gateway.py::test_proxy_requests_need_the_components_credential`, `server/tests/netroute/test_gateway.py::test_each_component_takes_its_own_route_and_direct_ones_are_refused`, `server/tests/netroute/test_gateway.py::test_loopback_and_the_gateways_own_networks_are_refused`, `server/tests/netroute/test_gateway.py::test_local_destinations_go_direct_for_add_ons_only` |
| The route changing the whole host's routing | The exit node is used by a Tailscale device inside the gateway container in userspace mode; the host's routes, its own Tailscale and its firewall are never touched | `server/src/palaia_hub/netroute/tailscale_node.py`, `server/tests/netroute/test_gateway.py::test_tailscale_first_sign_in_then_exit_node` |
| The gateway container reaching more than an add-on may | The supervisor starts it with the add-on posture: all capabilities dropped, `no-new-privileges`, read-only root, memory and process ceilings, no published port, only its own volume | `server/src/palaia_hub/supervisor/policy.py`, `server/tests/supervisor/test_route.py::test_the_gateway_body_has_the_add_on_posture` |

What is left open: below Landlock ABI 10 the AI tools' UDP is not confined
(name lookups and QUIC could leave directly; the tools palaia runs speak
HTTPS over TCP); palaia's MCP port is allowed to every address, because
Landlock matches ports, not addresses (with the default local hub address
that reaches nothing else); a palaia command outside the running server
(`palaia curator`, `palaia doctor`) refuses components on a route instead of
using it; and the gateway's container keeps its configuration in its initial
environment, readable only inside that container.

### 7.3f Agent rules (SPEC-710, issues #521, #522)

Agent rules are instructions palaia hands to every AI agent at the start of
a session, and agent texts and hooks that the `palaia` program writes into
the instruction files and hook settings of apps on the owner's computers.
Whoever can change them steers every agent, and a hook is a command that
runs on a computer.

| Threat | Mitigation as built | Where |
|---|---|---|
| Someone other than the owner changing a rule, an agent text or a hook (A2, A6 through an agent) | Every change under `/api/agent-rules` needs the signed-in owner in every mode, refused before the body is read; an admin tool needs `hub:admin` and shows a preview that quotes the text as it will be delivered before it changes anything; the agent-facing `rules_briefing` tool only reads; a computer's routes read and report, never change a rule | `server/src/palaia_hub/agent_rules/routes.py`, `server/src/palaia_hub/admin/catalog.py`, `server/src/palaia_hub/gateway/rules_tools.py`, `server/tests/agent_rules/test_routes.py::test_only_the_signed_in_owner_changes_anything`, `server/tests/admin/test_tools.py` |
| Text breaking out of palaia's block in a file, or posing as something else (A6) | Rule and agent texts refuse the marker strings and control characters on writing; the renderer defuses a marker again on the way out; every change is a version with author and time | `server/src/palaia_hub/agent_rules/service.py`, `server/src/palaia_hub/agent_rules/render.py`, `server/tests/agent_rules/test_service.py::test_text_that_could_break_out_of_its_place_is_refused`, `server/tests/agent_rules/test_render.py::test_a_marker_in_stored_text_can_never_close_palaias_block` |
| A briefing so long that an app cuts it, silently dropping rules | Every change is checked against the owner's budget for every app and project and refused, naming them, when it would go over; the briefing keeps whole rules and names what it left out; the digest in the server instructions has its own limit and the memories' purposes give way first | `server/src/palaia_hub/agent_rules/service.py`, `server/tests/agent_rules/test_service.py::test_a_change_over_the_budget_is_refused_and_says_where`, `server/tests/agent_rules/test_render.py::test_the_budget_cuts_whole_rules_and_names_how_many_were_left_out`, `server/tests/agent_rules/test_gateway.py::test_a_full_digest_and_long_purposes_still_fit_and_keep_the_rules` |
| Someone the `locked` dashboard lets in reading the owner's computers: names, systems, ids and sync reports with file paths (A1) | `GET /api/agent-rules/devices` needs the signed-in owner in every mode, like `/api/devices`; the other agent-rules reads carry no computer data | `server/src/palaia_hub/agent_rules/routes.py`, `server/tests/agent_rules/test_routes.py::test_the_computers_are_listed_only_to_the_signed_in_owner` |
| A computer that is not signed in reading rules and texts (A1) | The computer's routes need its device key (`X-Palaia-Device`); answers are `no-store`; a computer the owner stopped gets no rules, files or hooks; a computer that signs out loses its entry | `server/src/palaia_hub/app.py`, `server/tests/agent_rules/test_hub.py::test_a_rule_change_reaches_events_devices_and_new_connections`, `server/tests/agent_rules/test_routes.py::test_a_computer_gets_its_briefing_and_nothing_without_its_credential` |

### 7.3b The credential gateway (B9, SPEC-705)

The owner enters an API credential once, in the dashboard; devices and AI
apps they grant it to call that API through the hub, which puts the value
into each request on the way out. The principle is **use, never reveal**: a
value leaves the hub only inside a request to a host it is bound to.

Controls, in the order a request meets them:

1. **The device endpoint refuses before it matches.** `/gateway/v1/*` needs
   a valid device key in `X-Palaia-Device` (argon2id-hashed, revocable at
   once — `palaia_hub.devices`); without one every request is `401
   unauthenticated` before any credential is looked at, nothing is
   journaled, and on the cloud entry those `401`s count in the failure
   limiter's `gateway-device` bucket — only the hub's own, which it marks:
   a provider's `401` passed through counts for nothing, and a provider's
   `X-Palaia-*` response headers are dropped (issue #936). Locked mode refuses the cloud entry
   entirely (§2). A device key opens the gateway and nothing else: no
   memory, no tools, no admin.
2. **Grants are explicit and default-deny.** A new credential is granted to
   nobody. Devices and AI-app connections (profiles) are picked in the
   dashboard by a signed-in owner — the credential routes need that session
   in every mode, `locked` without sign-in included (SPEC-705 "Safety" 6).
   An AI app gets the two credential tools only on a granted profile that
   verifies access tokens, never on the curator's, and each call needs a
   verified token (a token is valid for one profile only); a profile
   without a token check cannot be granted a credential. Grants follow
   who they name: deleting a profile or signing a device out removes its
   grants. A profile grant and the profile's tokens are bound to the
   profile's generation (new each time a profile is created at a path):
   deleting it revokes its access keys and OAuth sign-ins and drops its
   verifier, a grant counts only in its own generation, a token issued
   before the profile was created is refused, and a grants form loaded
   before the delete cannot save the path again — so a profile re-created
   under the same path inherits nothing.
3. **Binding.** A value is sent only over HTTPS with certificate check, port
   443, to an exact bound host name (no wildcard, no address literal), under
   a bound path prefix. The path is first brought to one spelling (escaped
   unreserved characters decoded, other escapes in upper-case hex, RFC 3986
   §6.2.2) and encoded exactly as the HTTP client sends it (`/v1/ä` and
   `/v1/%c3%a4` are both `/v1/%C3%A4`); that spelling is what binding,
   rules, daily limits, their ranking and the service all see, so
   `/v1/%61dmin` is `/v1/admin` everywhere. Dot
   segments, encoded slashes, `//` and userinfo are refused, so an upstream
   that normalizes paths cannot be walked out of the binding or past a
   rule; a prefix or rule path that could never match is refused when saved
   (issue #965). An explicit port `0` is port 0, not the default (issue
   #933). Only `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS`
   carry a value (issue #938).
   **Addresses (issue #933).** Whoever controls a bound name's DNS chooses
   its address. The hub resolves the name when it connects, refuses it if
   any address is not public (private, loopback, link-local, shared address
   space, an IPv4 one inside IPv6) unless the owner marked the credential's
   service as being on their own network, and connects to exactly the
   address it checked; the two kinds of credential never share a
   connection. A host name cannot be an address in any spelling
   (`0x7f.1`). Behind an outbound proxy (from the
   hub's environment or the network route) the hub checks the name itself and
   asks for a tunnel to the checked address.
   A test-only seam that redirects bound hosts exists only in code, passed
   by the tests' own entry point; `palaia serve` refuses a `config.yaml`
   that names it, in every mode.
4. **Insertion replaces, never appends.** Every incoming copy of the
   credential's headers is removed and the real value inserted; hop-by-hop
   headers, the headers `Connection` names, `Host` and `X-Palaia-*` are
   dropped. The hub's HTTP client keeps
   no cookies: one client serves every caller, so a provider's session
   cookie for one caller can never ride along on another's request.
5. **Redirects are never followed** with the value; a redirect goes back to
   the caller, and its target gets nothing unless it is bound.
6. **Echoes are masked** — every value however short, the rendered header
   values, each with any of its bytes percent-escaped in either hex case,
   and their base64 forms, in response header values and body, across chunk
   boundaries; a response header whose name carries one is dropped, and a
   `Content-Length` or `Content-Encoding` the mask would change is dropped
   rather than sent as stars (issue #955).
   `Accept-Encoding: identity` is requested so a compressed body cannot hide
   one; the encodings the pinned HTTP client decodes are undone before
   masking (the list comes from the client), and an answer in any other
   encoding, aliases such as `x-gzip` included, is refused
   (`upstream_encoding`).
   A response whose `Content-Length` is over the credential's size limit is
   refused before its headers; one that passes the limit without a length,
   or breaks off upstream, is cut off with the downstream connection closed
   and no final chunk, so the caller sees a broken answer, never a short
   one that looks complete.
7. **Rules and the journal** — block, allow up to N per day, pause; every use
   and refusal journaled and published (`credential.used`,
   `credential.refused`), metadata only.
8. **No tool takes or returns a value.** Values are typed only into the
   dashboard's write-only form (`PUT /api/credentials/{name}/value`, only
   for a signed-in owner; a body that does not fit is refused without
   quoting it, `security.quiet_validation`); the routes that set a value, binding, grants, rules
   or pausing have no admin tool, so even a `hub:admin` connection cannot
   widen its own access — it can only prepare a credential's shape
   (`palaia_credential_prepare`). Values sit in the secret store's own
   table for them, which `palaia_secret_set`, `/api/secrets`, outside
   servers' auth, bots and `git push` cannot list, read, write or delete
   under any name; an existing secret never becomes a credential's value.
9. **Nothing logs a value.** The gateway's errors are fixed sentences (an
   HTTP library's exception text can quote the URL); the HTTP library's own
   request logging (the URL at INFO, response headers at DEBUG) is muted
   for gateway traffic.
10. **Backups.** Once a credential exists, every backup archive is encrypted
    with the owner's backup password; no credential can be saved before one
    is set (SPEC-705 "Backup encryption").

*Proven by* `server/tests/credentials/` — every step against a local fake
HTTPS API (the real value reaches it, the caller never sees it; a redirect
carries nothing; blocked path, N+1st request, paused, no grant, revoked
device all refused), a canary scan of every response, log line, journal
entry, event, error and the hub's files, the MCP catalog test, and the
cloud-entry route tests; `server/tests/deploy/test_nginx_template.py` keeps
nginx's and the hub's route lists equal.

**Residual risk, stated:** prompt injection cannot extract a credential, but
it can **use** one — within its grants, binding and rules — through an AI app
or a device it controls. Rules (block what an agent never needs, limit
volume) and the journal are the answer, and the docs page says so in plain
words. A device that is compromised can use its credentials until the owner
revokes its key. A bound service that echoes a value in a form not listed
above (a substring, another transformation such as JSON `\u` escapes or
base64 at another offset) is not masked.

### 7.4 Everything on disk (A3)

One rule, one implementation: **`0600` files inside `0700` directories, for
every store, write-ahead siblings included.** `server/src/palaia_hub/security/files.py`
owns it; every store calls into it; `server/tests/security/test_store_file_modes.py`
exercises every store into one hub home and then walks the tree, so a store
added later is covered the day its first write lands.

Two findings from this pass are fixed there: SQLite's `-wal`/`-shm`
siblings were created under the process umask (world-readable) next to
`0600` databases, and `config.yaml` — which holds the identity provider's
`client_secret` — was created world-readable in a world-traversable home.

### 7.5 The parser (A6)

`parse_note` never raises on user content (format spec invariant 3). That is
fuzzed with hypothesis, seeded from the golden conformance corpus, inside a
stated time budget: `server/tests/security/test_parser_fuzz.py`.

### 7.6 Device sign-in and device keys (B8)

A device signs in once with the RFC 8628 device-authorization flow
(`server/src/palaia_hub/devices/`): `POST /gateway/v1/device/authorize`
opens a sign-in for ten minutes, the owner approves or denies it on the
dashboard's confirm page (`/api/devices/sign-ins/{code}`, owner session and
CSRF token required), and the device's polls of `POST
/gateway/v1/device/token` get the key in exactly one answer.

| Threat | Control | Enforced by / proven by |
|---|---|---|
| A stranger signs a device in | Only the owner's dashboard session approves; the user code shown on the device and on the confirm page lets the owner compare | `devices/api.py`; `server/tests/devices/test_api.py` (confirm page needs the session and CSRF) |
| A device code is guessed or replayed | 256-bit random, stored as SHA-256 only, single use, ten minutes; an unknown or used code is a counted failure in the SPEC-205 `gateway-device` bucket | `devices/registry.py`, `modes/rate_limit.py`; `test_registry.py`, `test_api.py` |
| A device key is guessed | 256-bit random; a refused key is a 401 the `gateway-device` bucket counts, for every route under `/gateway/` | `modes/rate_limit.py`; `test_api.py` |
| Timing tells which keys exist or were revoked | Every miss costs one argon2id run: malformed, unknown or revoked, also a revoked key that was remembered (deterministic digest under a per-hub salt is the lookup key, `auth/hashing.py::lookup_hash`). A valid key costs one run the first time; after that it is remembered in memory by its SHA-256 digest for five minutes and skips argon2, while the device row is still read on every request. Only a caller who already holds a valid key sees that faster answer, so it tells nothing about other keys. argon2 runs off the event loop on a bounded pool | `server/src/palaia_hub/devices/registry.py`; `server/tests/devices/test_registry.py::test_every_kind_of_miss_costs_one_argon2_run`, `server/tests/devices/test_registry.py::test_a_valid_key_is_remembered_so_busy_devices_skip_argon2` |
| A stolen hub disk or backup yields device keys | Only the salted argon2id digest is stored | `test_registry.py::test_only_a_digest_of_the_key_is_stored` |
| A revoked device keeps working | The device row is read on every request, also when the key was remembered as verified; revocation clears the digest | `test_registry.py`, `test_api.py::test_the_owner_revokes_a_device_and_its_key_is_refused_at_once` |
| The key leaks into logs, events or other responses | It appears only in the one token answer (`Cache-Control: no-store`); events carry the device id, name and platform only | `server/tests/devices/test_canary.py` |
| Anonymous sign-in requests fill the hub | At most 20 sign-ins wait at once and 3 per network (an IPv4 address or an IPv6 /64, issue #935); bodies over 4 KiB are refused | `test_api.py` |
| A device's forged `Host` sends the owner's confirmation to another site | The confirm link's address comes only from the public address (Open mode), the address the signed-in owner opened the Devices screen at, or the sign-in issuer; never from a device's request alone, never a loopback name; none known, the device is told to confirm under Settings › Devices (issue #940) | `test_api.py::test_a_forged_host_never_ends_up_in_a_confirm_link` |
| A hub address breaks out of the "Add a device" line | Both lines quote the whole download address for their shell (POSIX single quotes; PowerShell single quotes with every typographic single quote doubled), and are run with hostile addresses in the tests (issue #941) | `test_install_scripts.py` |
| A tampered installer download | The installers pin the hub's version, download from that GitHub release (or `PALAIA_DEVICE_DOWNLOAD`), check SHA-256 against the release's checksum list and install nothing on a mismatch; user-level install, no administrator rights; the hub address is quoted so it cannot break out of its string | `devices/install.py`, `devices/scripts/`; `test_install_scripts.py` (sh, dash), `install_ps1_check.ps1` (PowerShell 5.1 and 7, CI) |

Accepted: the checksum list comes from the same release as the file it
checks, so it proves the download is intact and is the published file, not
who published it; the trust anchor is the HTTPS connection to GitHub (and
to the hub the installer line is fetched from). The confirm link a device
shows points at the address the owner last opened the Devices screen at,
because the hub cannot know its private address otherwise; the screen also
lists waiting sign-ins, so the owner can approve there without the link.

### 7.7 Backup encryption (SPEC-705)

**Boundary:** an archive leaves the hub (download, a target folder on a
share, a copy someone makes of either). From that point the hub controls
nothing, so the archive has to protect itself.

- **Without a password**, an archive is SPEC-604's plain `tar.gz`: the
  secret store and its key in one file. Unchanged, and the reason SPEC-705
  makes the first credential wait for a backup password.
- **With one**, every path (`GET /api/backup`, every backup target, the
  schedule, `palaia backup`, `palaia_backup_run`) goes through
  `palaia_hub.backup.ArchivePlan` and writes an age-encrypted archive to the
  public key. A key file that exists but cannot be read refuses the archive;
  it never falls back to plain.
- **The hub cannot read its own archives.** It keeps the private key only
  under the password (scrypt), and never stores the password; a stolen hub
  home therefore does not open old archives copied elsewhere either, short
  of guessing the password. Minimum length 12, as for the owner password.
- **The password never reaches MCP, a log or an event.** The three routes
  that take it are admin-session only (403 on a hub without sign-in), read
  their bodies by hand so no error echoes it, and have no admin tool
  (`ROUTE_EXCEPTIONS`, kept by the parity test). MCP sees only
  `backup_password_set`. `backup.password_set` carries `{change}` only.
- **Restore checks the password before it touches anything** (`palaia
  restore`): a wrong password exits without creating or clearing the target
  folder. age authenticates every chunk, so a changed payload fails.
- **Not protected:** an attacker who has the archive and the password; and
  an attacker with control of the running hub, who can write later archives
  to a key of their own (they already hold everything such an archive
  would). age has no sender authentication: anyone with the public key could
  build an archive that restores; restoring a file of unknown origin is the
  owner's decision.

*Enforced by* `server/src/palaia_hub/backup_crypto.py`,
`server/src/palaia_hub/backup.py` (`ArchivePlan`),
`server/src/palaia_hub/backup_api.py`, `server/src/palaia_hub/restore.py`.
*Proven by* `server/tests/backup/test_encrypted_backups.py` (every path,
restore with and without the password, the real `age` command, MCP) and
`server/tests/backup/test_backup_password.py` (change, forgot, damaged key
file, routes, the password never echoed or logged).

### 7.8 The device program and its helper (SPEC-705)

`palaia` on a device (`v3/device/`, ADR-009) holds a device key and runs a
local helper for the program `palaia run` starts. Its boundaries:

| # | Boundary | Who is on the far side | What crosses it |
|---|---|---|---|
| D1 | The helper's listener (`127.0.0.1`, random port, only while the child runs) | The child, and any other process on the machine | Proxy requests; for bound hosts, whole HTTP requests the hub then sends with a credential |
| D2 | Device ↔ hub (`/gateway/v1/*`) | The hub, over HTTPS (plain HTTP only directly to loopback, private or tailnet addresses, control 9) | The device key on every request; forwarded requests and their answers |
| D3 | The device CA | Every TLS client started by `palaia run` | Trust: certificates the helper issues for bound hosts |

Controls, each with its test (`v3/device/…`):

1. **No credential value ever reaches the device.** The child's
   environment holds placeholders; the hub inserts the value. The e2e suite
   runs seven clients (Python SDK and `requests`, Node SDK and `fetch`,
   curl, Go, Rust) and checks that the fake API received the real value in
   the header form each client used, while the child's environment, its
   output, palaia's output and every file under the device's home hold
   only the placeholder (`e2e/e2e_test.go`).
2. **Only the child can use the helper (D1).** The proxy URL carries a
   random per-run password; a request without it gets `407` and never
   reaches the hub (`internal/helper/helper_test.go`,
   `TestTheHelperServesOnlyWithTheRunToken`). The one exception is
   `GET /palaia-ca.crl` and its siblings (control 8). A process running as the
   same user can read the child's environment and the device key anyway;
   that user is trusted, as with an SSH key.
3. **The program cannot speak for the device or pick the target.** Every
   `X-Palaia-*` header and every hop-by-hop header the program sends is
   removed; `X-Palaia-Target` is built from the host the program connected
   to (`TestInterceptedRequestGoesThroughTheHubWithTheRealValue`).
4. **Hosts without a credential never pass the hub (D1).** `CONNECT` to
   them is a plain tunnel; the e2e suite checks that the storage host sees
   the device's own connection with the program's own headers and the hub
   sees nothing.
5. **The device CA vouches for the bound hosts only (D3).** Critical X.509
   name constraints permit exactly `intercept_hosts` and exclude every name
   below each of them (a permitted DNS name alone also permits its
   subdomains, RFC 5280 §4.2.1.10; the excluded `.host` form means
   "subdomains only") and every IP address. Hosts where one is below the
   other cannot share such a CA, so they get one each, under names of their
   own. The CA cannot sign sub-CAs (path length 0); it is replaced when the
   host set or its constraints change (a CA from before the subdomain
   exclusion is replaced on the next run) and trusted only through the
   per-run trust files (`SSL_CERT_FILE` etc.), never system-wide. A
   certificate forged with the device CA's own key for another host, or for
   a subdomain of a bound host, is refused by every client in the e2e suite
   on Linux, macOS and Windows with a name-constraint error
   (`internal/devca/ca_test.go`, e2e "forged certificate").
6. **The device key stays where only the user can read it.** OS keychain,
   else a `0600` file; the macOS key is passed to `security` on stdin, never
   on a command line. On Windows mode bits do not keep others out (a file
   inherits its folder's DACL), so the config folder gets a protected DACL
   for the user alone, and the key file and the CA key are created with
   one, whatever the folder allowed before
   (`internal/state/userdacl_windows_test.go`, Windows CI lane). `palaia signout` revokes it on the hub and removes it
   and the CA from the device (`cmd/palaia/main_test.go`).
7. **Redirects are not followed** by the helper's hub client; the program
   gets the redirect as the upstream sent it
   (`TestRedirectsAreReturnedNotFollowed`).
8. **The empty revocation list.** Windows' Schannel, as `curl.exe` drives it
   with a CA file, refuses a leaf whose revocation status it cannot learn
   (curl `lib/vtls/schannel_verify.c`). So every leaf the helper issues
   names one CRL distribution point, `http://127.0.0.1:<helper port>/palaia-ca.crl`,
   and the helper answers it, without the proxy password, with an empty
   CRL signed by the device CA (next update in 7 days). It exists only
   while the helper runs, on loopback, and holds nothing secret: no entry,
   only the CA's signature. If it is unreachable (the run ended, a local
   firewall), Schannel cannot confirm the status and curl refuses the
   connection: it fails closed and nothing is sent. Clients that do not
   check revocation by default (OpenSSL in Python, Node and Linux/macOS
   curl, Go, rustls) ignore the distribution point. A leaf is never
   revoked because it lives for one run; revoking access is the hub's job
   (device revocation, rules). The CRL is signed with the same key as the
   leaves, so it adds no trust the CA did not already have
   (`TestLeavesNameARevocationListTheHelperServes`). With several CAs
   (control 5) each signs its own list, `/palaia-ca-2.crl` and on. On Windows the same run
   sets `CURL_HOME` to its per-run folder, whose `.curlrc` names the trust
   bundle and repeats the person's own curlrc; it is removed with the run.
9. **Plain HTTP stays inside the private network (D2).** For a hub on
   `http://`, the device connects only to addresses it checks are loopback
   or private on every connection, and never through a proxy from the
   environment; a name that now resolves elsewhere is refused before the
   device key is sent (`internal/hub/client_test.go`,
   `TestAPlainHTTPHubIsReachedOnlyAtAnAddressCheckedPrivate`,
   `TestAPlainHTTPHubIsNeverReachedThroughAProxy`).
10. **A broken answer stays broken.** When the service's answer breaks off,
    the hub ends its stream without a clean end and the helper closes the
    program's connection the same way, so no program takes a partial body
    for a whole one (`TestABrokenAnswerReachesTheProgramBroken`, e2e "an
    answer that breaks off", against the real hub).

Accepted on the device side:

- A program that ignores the proxy sends the placeholder straight to the
  service and fails; nothing leaks, but nothing works either.
- Malware running as the user can use the device's grants for as long as
  the device key is valid; revoking the device in the dashboard ends it at
  once. Rules and the journal on the hub are the answer to misuse.
- The macOS binaries are not signed with a Developer ID or notarized. The
  install scripts fetch them with `curl`, which sets no quarantine flag, so
  Gatekeeper does not assess them; the SHA-256 from the release's checksum
  file is the integrity check (`v3/device/gatekeeper-check.sh` records the
  behaviour in CI).

### 7.9 The setup extension (issue #656)

`palaia-setup.mcpb` (`v3/tools/build-mcpb/setup/`) is a Claude Desktop
extension that installs palaia on the person's server from an ordinary
chat. It runs on the person's computer, logs in to their server over SSH
with credentials that can usually become root, and takes its instructions
from a language model. That makes it the most powerful thing palaia ships
outside the hub, so its reach is cut down to the installer and nothing else.

| # | Boundary | Who is on the far side | What crosses it |
|---|---|---|---|
| S1 | Tool calls from Claude Desktop (stdio) | The model, steered by the chat and by anything it read (A5, A6) | Tool names and arguments |
| S2 | The SSH connection | The server, or anyone between the computer and it | The login (key signature or password), fixed commands, their output |
| S3 | The settings | Claude Desktop | Server address, user name, port, key file path; password and key passphrase from the system's secure storage |
| S4 | `https://get.palaia.ai`, fetched by the server | The installer's host, over TLS | The installer text the server runs as root |

Controls, each with its test (`v3/tools/build-mcpb/setup/test/…`):

1. **No free command (S1, S2).** The tools take no command, path or
   script. Every command a server receives is one of four fixed texts in
   `tools/build-mcpb/setup/server/commands.mjs`: the facts read, palaia's check
   (`PALAIA_CHECK=1`), palaia's installer line, and the progress read of
   `/var/log/palaia-install.log`. Option values reach them only as
   `PALAIA_…=value` words of letters, digits and dashes, after a
   per-option pattern; unknown arguments are refused, not ignored
   (`commands.test.mjs`). The SSH layer runs only objects that module
   built, kept in a private `WeakSet`, so a string or a copy is refused
   before anything is sent (`commands.test.mjs`, "only commands built
   here count as fixed").
2. **Proved against a real SSH server.** `server.test.mjs` starts the real
   extension as Claude Desktop does (Node, MCP over stdio, settings in the
   environment) against ssh2's SSH server, records every request, and
   checks that only the four command shapes and only `exec` requests ever
   arrive: no terminal, shell, environment, subsystem or forwarding. Eleven
   hostile arguments (quotes, `$( )`, `;`, unknown options such as a
   securing step) are refused with no connection made at all.
3. **The server's identity is checked before any secret goes out (S2).**
   `tools/build-mcpb/setup/server/hostkeys.mjs` follows OpenSSH's `StrictHostKeyChecking=accept-new`,
   the install guide's setting: the extension's own list decides, else the
   person's `~/.ssh/known_hosts` (plain, hashed and `[host]:port` lines,
   host names matched without regard to case as OpenSSH does, revoked keys
   refused), else the first key is remembered. Known key types narrow the
   algorithms the connection offers, so a server cannot dodge the check
   with another key type. A server a list names only in a way the check
   cannot use (a certificate authority, an unsupported key type, a broken
   line), or a list that cannot be read, stops the connection before it is
   opened: such a server is not new. A changed key is refused with its
   fingerprint. The model cannot accept it: no tool takes a key, and only
   the person can enter the exact fingerprint in the extension's settings
   (`accept_host_key`), after comparing it with their provider's console.
   The tests show the stand-in server with a new key receives no password
   and no command, also when the chat passes the fingerprint back
   (`server.test.mjs`, `hostkeys.test.mjs`). The fingerprint in the
   settings accepts only the change the extension reported (same server,
   port and old key, noted in `key-changes.json`) and only once; left in
   the field, it accepts nothing later. A known_hosts that is a link to
   nothing stops the connection like an unreadable one. The extension's own
   list is changed under a lock shared by every copy of the extension,
   after reading it again, and replaced by a rename, so two first
   connections at once cannot both remember a key (issue #1093).
4. **Secrets stay out of the chat (S3).** The password and the passphrase
   are `sensitive` settings, which Claude Desktop keeps in the system's
   secure storage (Keychain, Credential Manager); they reach the extension
   as environment variables and never appear in a tool's answer or error
   (`server.test.mjs` checks both a good and a wrong password). The tools
   have no argument for a secret. Neither does a command: its text is the
   remote process's arguments, which any user on the server can read, so
   the setup code is made by the installer and read back from its log,
   which only root can read (issue #1093). Keyboard-interactive logins get
   the password for one hidden prompt, once; a server that asks more (a
   one-time code) gets no answer and the login stops.
5. **Keys before passwords.** A key file named in the settings, else the
   person's SSH agent and their usual key files are tried first; the
   password goes out only when no key is accepted (`server.test.mjs`, "a
   key is preferred").
6. **Nothing runs that cannot finish safely.** Before the installer, the
   facts read refuses a login that is neither root nor allowed password-free
   sudo, and a server without curl, so the installer never stops halfway
   on a sudo prompt (`server.test.mjs`, `progress.test.mjs`). The check
   leads to the installer only when it ran through to its closing line;
   a failed download, an error or a timeout says so and stops there. A
   command the server never confirms fails when its time is up instead of
   hanging the chat (`remote.test.mjs`). Starting a
   fresh install (data deleted after a backup) is a separate argument the
   tool description reserves for the person's explicit yes.

Accepted for the setup extension:

- **The model decides when to call a tool.** Text the model read can talk
  it into checking, installing or updating palaia on the configured
  server. Each of those is what the person installed the extension for and
  keeps their data, and every call shows in the chat with its arguments. Deleting palaia's
  data needs `start_fresh`, which the installer only does after a backup.
- **The installer comes from `get.palaia.ai` over TLS (S4)**, exactly as
  the documented `curl -fsSL https://get.palaia.ai | sh` line does; the
  extension adds no integrity check of its own on top.
- **The first connection trusts the key it sees**, as OpenSSH's
  `accept-new` does. A person who wants to rule out a first-contact attack
  compares the fingerprint the check reports with their provider's console.
- **The extension cannot secure a new server.** The securing steps
  (`PALAIA_HARDEN`) change SSH and the firewall and are left out on purpose;
  the install guide offers them from a terminal.
- **The stored password stays until the person removes it.** The docs ask
  them to empty the password field and remove the extension once palaia
  runs.

---

## 8. Accepted risks and open gaps

Each of these is a conscious decision, not an oversight. A reviewer should
argue with them; that is what the list is for.

1. **Prompt injection through tool results and vault content is not
   prevented.** A hostile upstream (A5) or a hostile note (A6) can put
   instructions in front of the user's assistant. The hub's answer is
   containment, not detection: profiles narrow what any client can reach,
   the curator runs under a guard, and installing an upstream is an explicit
   act with a visible permission list. Results of an add-on that declares
   `network`, such as the managed browser, arrive labelled as untrusted
   content written by third parties (§7.2); a label, not a defence a
   determined page cannot talk its way past. No content filtering is attempted,
   because a filter that catches 90% of injections mostly teaches users to
   trust the other 10%.
2. **A marketplace install runs third-party code on the user's machine.**
   Mitigated by digest pinning, a signed index and container posture — not
   eliminated. Sandboxing beyond the container boundary is out of scope for
   3.0.
3. **The failed-attempt limiter is per-process and in memory.** It is a
   first line of defense for a single hub, not a distributed limiter. Every
   endpoint it covers has its own cryptographic defense underneath.
4. **`locked` mode trusts the LAN.** A hub on a private network with no
   sign-in is reachable by anything else on that network (A2). This is the
   zero-config first run the product depends on; the mode table is the
   control, and the dashboard says so in plain language. Add-ons are not part
   of that trust: the hub refuses what comes from their networks (§7.2), as
   far as Docker shows it the address. An add-on with the `network` permission
   can still reach other devices on the owner's network; palaia does not
   change the server's firewall. Dashboard sign-in protects the hub from all
   of them.
5. **The vault is plain files.** Anyone who can read the user's home
   directory can read the vault, with or without palaia. Encrypting it would
   break the "your memory is files you own" promise the product is built on.
6. **Signing-key rotation is manual.** `kid` is the key's thumbprint and the
   JWKS can carry two keys during an overlap, but nothing rotates on a
   schedule. Deciding when to rotate is an operator action.
7. **HSTS is not sent on a plain-HTTP hub, by design.** A LAN hub that
   pinned itself to HTTPS would become unreachable. It is sent as soon as a
   request arrives over TLS — see `docs/exposure.md`.
8. **No hardware-backed key storage.** The signing key and the secret-store
   key are files, protected by file modes and by whatever the host provides.
   Concretely for upstream credentials: `secrets.key` sits next to
   `secrets.sqlite3` in the same owner-only home, and a backup archive
   carries both — so at rest the encryption guards against a copied
   *database file*, not against a reader of the whole home or of a backup.
   That is the intended design (the key has to live somewhere the hub can
   read unattended); treat the home directory and every backup as the
   secret they contain.
9. **A backup is not one atomic snapshot across every store.** Each
   individual file in the archive is internally consistent (every SQLite
   database goes through the engine's own online-backup API; every other
   file is written atomically, so a read mid-write only ever sees the whole
   old or whole new content — see `server/src/palaia_hub/backup.py`'s
   module docstring). There is no cross-store quiesce lock, so two stores
   written to in the same second could land a moment apart in one archive.
   Building a global write-freeze was explicitly out of scope for this pass
   ("use what each store already supports, don't invent" — SPEC-604); for a
   single-operator personal hub with no distributed transaction spanning
   multiple stores, that gap is not a real exposure.
10. **A vault registered at a path outside the hub home is not covered.**
    `GET /api/backup` archives the hub home directory; a vault created at a
    custom absolute path elsewhere on disk (`vault_registry.py` allows this)
    is not inside it. The default "create a vault" flow always places one
    under the home, so this only affects an operator who deliberately chose
    a custom location — documented in `v3/docs/backup-restore.md`, not
    silently missed.
11. **A routed Telegram message is untrusted text a model will read** (B7,
    §7.3a). It is risk 1 with a new and much wider entrance: anyone in a
    group a configured bot sits in can write it, no install and no vault
    access required. The answer is the same one — containment, not detection:
    the text lands only where the operator routed it, arrives framed as
    another party's words, and the agent that reads it has whatever narrow
    profile its client connected with. Two things narrow the blast radius
    specifically: the connector exposes no tool that *reads* Telegram, so an
    injected agent cannot go looking for more; and the send fence is
    per-profile default-deny, so an injected agent cannot answer through a
    bot or into a chat the operator did not grant it. An operator putting a
    bot in a *public* group should assume every message in it reaches the
    destination they configured — and, through a `kind: messenger` route,
    reaches it under the `owner` sender (§7.3a, control 5).

---

## 9. What changed in this pass

Findings from SPEC-502 that are **fixed in the code**, each with its test:

| Finding | Fix |
|---|---|
| SQLite write-ahead siblings world-readable next to `0600` databases | `server/src/palaia_hub/security/files.py`, applied by every store |
| Nine stores never narrowed their files at all | same module; `server/tests/security/test_store_file_modes.py` |
| `config.yaml` (identity-provider `client_secret`) world-readable | `server/src/palaia_hub/config.py` |
| No security headers on any browser surface | `server/src/palaia_hub/security/headers.py` |
| Admin-gate 401/403s never reached the rate limiter | middleware order in `server/src/palaia_hub/app.py`, plus the admin bucket in `server/src/palaia_hub/modes/rate_limit.py` |
| Every caller behind the packaged nginx shared one rate-limit bucket | `server/src/palaia_hub/security/client_ip.py`, and per door which local hop may name the caller: `deploy/nginx.conf.template`, `server/tests/deploy/test_nginx_callers.py` |
| `/oauth/logout` was a state-changing surface with no CSRF token | `server/src/palaia_hub/oauth/routes.py` |
| `session_secret=` matched none of the log-redaction patterns | `server/src/palaia_hub/logging.py` |
| The packaged image's nginx never proxied `/oauth` or `/.well-known`, so the sign-in door was unreachable in the container | `v3/deploy/nginx.conf.template` |

---

## 10. How to re-run the evidence

```bash
cd v3
uv sync
uv run pytest server/tests/security -q      # this document's own suite
uv run pytest server/tests -q               # everything
cd web && npm ci && npm test                # the dashboard's half of the CSRF contract
```
