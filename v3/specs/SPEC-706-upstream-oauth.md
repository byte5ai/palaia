---
id: SPEC-706
title: Sign in to third-party MCP servers — palaia as an OAuth client for its upstreams
phase: 7
depends_on: [SPEC-302, SPEC-303, SPEC-304, SPEC-703]
model: opus-5
effort: high
status: ready
---

# SPEC-706: Sign in to third-party MCP servers

## Goal
Many remote MCP servers no longer take a pasted API key: they answer
`401` with a `Bearer` challenge and expect the client to sign the user in
with OAuth (MCP authorization, revision 2026-07-28). SPEC-302 left that
out ("manual token paste into the secret store is the v1 path"). This SPEC
makes palaia an OAuth client for its upstreams: the owner connects such a
server once, signs in on the service's own page from the dashboard, and
from then on every profile that carries the server can use its tools.
palaia keeps the sign-in encrypted, renews it without a browser, and says
plainly when the owner has to sign in again. Issue #752.

## Owner decisions (2026-12-14, fixed)
1. **No relay, no central palaia service, no CIMD.** Every installation
   registers itself with each authorization server. palaia runs nothing
   on its own domains for this, and it publishes no Client ID Metadata
   Document.
2. **Registration order:** (a) a client the owner registered by hand
   (client ID, optional secret, entered in the dashboard, kept in the
   SecretStore); (b) Dynamic Client Registration (RFC 7591) as a public
   client with PKCE. With neither available the dashboard says which return
   address to register and asks for the client.
3. **Redirect URI:** when the dashboard has an HTTPS address
   (`dashboard_link_base(config)`, i.e. `exposure.public_url` in `open`
   mode), the hub's own HTTPS callback. Otherwise a loopback address
   `http://127.0.0.1:47863/palaia/oauth/callback` (RFC 8252 §7.3). Nothing
   listens there: the browser shows an error page, the owner pastes its
   full address into the dashboard, and the hub completes the flow. The hub
   never accepts a code whose `state` is not one of its own pending flows.
4. **Scopes:** the owner chooses. Preselected is the scope of the
   `WWW-Authenticate` challenge, else the resource's `scopes_supported`;
   the dashboard shows what is chosen. A `403 insufficient_scope` (step-up)
   asks the owner again; palaia never widens a grant on its own.

## Protocol (binding; MCP authorization 2026-07-28)
Read from the live specification
(`modelcontextprotocol/modelcontextprotocol`,
`docs/specification/2026-07-28/basic/authorization/`) and the RFCs it
cites.

- **Protected resource metadata (RFC 9728).** From the challenge's
  `resource_metadata`, else the well-known address with the server's path
  inserted, then the root. The document's `resource` must name the server:
  identical, or the same origin with a path prefix ending on a segment
  boundary (RFC 9728 §3.3 asks for identity; both real servers below pass
  the strict form). The first `authorization_servers` entry is used.
- **Authorization server metadata (RFC 8414, OpenID Connect Discovery).**
  For an issuer with a path: `oauth-authorization-server` path-inserted,
  `openid-configuration` path-inserted, `openid-configuration`
  path-appended; for one without: the two well-known documents in that
  order. The document's `issuer` must be **identical** to the issuer
  asked for, compared as strings with no normalisation.
- **PKCE S256.** The hub refuses an authorization server whose metadata
  lacks `code_challenge_methods_supported` or does not list `S256`, before
  any request reaches it. Verifier: 64 random bytes, URL-safe.
- **Resource indicators (RFC 8707).** `resource` goes into the
  authorization request, the code exchange and every refresh.
- **Issuer in the response (RFC 9207 §2.4).** When the response carries
  `iss`, it must equal the issuer exactly; when it does not and the
  metadata sets `authorization_response_iss_parameter_supported`, the
  response is refused. On a mismatch the hub shows no `error` or
  `error_description` from the response (it may come from another server).
  `state` and `iss` are checked before any token request.
- **Endpoints.** Every authorization-server endpoint is HTTPS; plain HTTP
  only on loopback when the MCP server itself is on loopback (tests).
  Addresses with user info or a fragment are refused, and an IP literal
  outside the global range is refused for a server that is not itself
  local. Discovery documents are capped at 64 KiB and redirects are not
  followed.
- **Client credentials are bound to one issuer.** A dynamic registration
  is reused only with the issuer and return address it was made for.
- **Step-up.** A `403` with `error="insufficient_scope"` records the
  missing scopes; the next sign-in preselects the union of the granted and
  the requested scopes.
- **Token type.** A token answer must say `token_type` `Bearer`; a refresh
  answer without a new refresh token keeps the old one.

Real servers, checked read-only on 2026-12-15 (only GETs and an
unauthenticated `initialize`; no registration or token request was sent):

| Server | Challenge | Resource metadata | Authorization server |
|---|---|---|---|
| `api.inference.sh/mcp` | `401`, `resource_metadata` path-inserted, long `scope` list | `resource` `https://api.inference.sh/mcp` | `https://api.inference.sh`: S256, `iss` supported, DCR and CIMD offered |
| `mcp.snag.ac/mcp` | `401`, `resource_metadata` at the root | `resource` `https://mcp.snag.ac/mcp` | `https://api.snag.ac` (RFC 8414 only): S256, DCR, `token_endpoint_auth_methods` `none`, scopes `["mcp"]`, no `iss` flag |

**Unverified:** whether these servers accept a dynamic registration with
an HTTPS return address on an arbitrary host, or with the loopback
address; checking it would mean registering with them, which was out of
bounds.

## Why not the SDK's `OAuthClientProvider` (decision)
The hub writes a focused client (`upstream/oauth_protocol.py`,
`upstream/oauth.py`) and reuses nothing of `mcp.client.auth` (mcp 1.30.0,
read in the installed package):

- It runs the browser step **inside the live request**: `async_auth_flow`
  holds a lock and calls `redirect_handler` and then `callback_handler`,
  which waits for the code. In a hub, the request is an agent's tool call;
  it would hang until the owner happened to sign in. The hub needs the
  opposite: the request fails at once with "sign-in needed", and the sign-in
  happens later, on the dashboard.
- It never checks `code_challenge_methods_supported`; it sends S256 to any
  server.
- It has no RFC 9207 `iss` check: `callback_handler` returns only code and
  state.
- Its metadata models parse the issuer as pydantic `AnyHttpUrl`, which
  normalises it (`https://api.inference.sh` renders as
  `https://api.inference.sh/`, checked in the venv), and its issuer
  comparison deliberately tolerates that root slash. The specification asks
  for identical strings.
- It falls back to `<origin>/authorize` and `<origin>/token` when metadata
  is missing, and sends `resource` only when resource metadata was found or
  the protocol version is new enough. The hub refuses instead.

What the hub does keep: fastmcp's `StreamableHttpTransport(auth=…)` takes
any `httpx.Auth`, so the client plugs in as `UpstreamOAuthAuth` without
touching the transport.

## Design

### Configuration
`UpstreamConfig.oauth: UpstreamOAuthConfig | None` for `http` upstreams,
exclusive with `auth`; `stdio` refuses it. `UpstreamOAuthConfig.scopes`
is an optional preset (RFC 6749 scope-token syntax, deduplicated). The
config holds no client ID, secret or token.

### Storage
A table `upstream_oauth` in the SecretStore (`secrets.sqlite3`, Fernet,
the SPEC-705 pattern of a separate table so no secret name is taken), keyed
by **upstream, issuer, record**:

- `client`: the registration (client ID, client secret if any, the
  authentication method, the return address it was made for, and whether
  the owner entered it or palaia registered it);
- `tokens`: access token, refresh token, expiry, granted scopes, the
  issuer's metadata and the resource, and the scopes last chosen.

The newest issuer of an upstream is the one in use. Removing the upstream
deletes all its records; signing out deletes the tokens and keeps the
client. Changing its address deletes the tokens, its pending flows and a
client palaia registered itself, and keeps a client the owner entered.
Another spelling of the same address (the case of scheme or host, a
default port written out, an escaped unreserved character in the path) is
no change. While palaia keeps tokens or a client for an upstream,
changing its address, removing it and uninstalling its add-on end that
sign-in and need a signed-in owner in every mode, like signing out;
an upstream without one stays as open as before.
The store's names-only listing does not include this table. A row in it
makes every backup encrypted, like a credential (SPEC-705). A plain backup
also checks the snapshot of the secret store that goes into the archive,
so a first sign-in stored after the backup started stops it instead of
being written unencrypted.

### Flow
Every step below that starts, completes, changes or ends a sign-in needs a
signed-in owner in every mode, like managing credentials (SPEC-705
"Safety" 6); the state (`GET …/sign-in`) stays as readable as the add-on
list that shows it.

1. **Options** (`POST …/sign-in/options`): discovery as above; returns
   issuer, resource, offered and preselected scopes, the registration path
   (`pre-registered`, `dynamic`, `needs-client`) and the return address.
2. **Start** (`POST …/sign-in/start` with the chosen scopes): registers if
   needed, creates PKCE and a `state` of 32 random bytes, keeps a pending
   flow (one per upstream, at most 32 in all, **10 minutes**) and returns the
   authorization address.
3. **Return:** either the HTTPS callback
   (`GET /api/gateway/upstream-oauth/callback`, owner session required;
   without one it answers a page that asks the owner to sign in and leaves
   the `state` pending) or the pasted address (`POST …/sign-in/complete`).
   The pasted address must be exactly the loopback return address; repeated
   parameters are refused.
   The pending flow is **taken out before anything is checked**, so a state
   works once even when its answer is refused; an expired one is refused.
   A pasted address for another upstream's flow is refused and leaves that
   flow alone. A loopback flow cannot be completed through the HTTPS
   callback.
4. **Code exchange** with verifier, `resource` and client authentication
   (`client_secret_basic` or `_post` as the server lists, else none); the
   tokens replace the old ones.

The callback answers with a fixed redirect to `/add-ons?signed_in=<key>`
and takes no target from the request; on an error it shows an escaped
page with status 400.

### Use and renewal
`UpstreamOAuthAuth` puts the access token on every request to the
upstream, and only there: the request's address must be the sign-in's
`resource` as discovery accepts it (same origin, path on a segment
boundary, compared in one spelling) and HTTPS, plain HTTP only on
loopback. A path a server on the way could read differently (a dot
segment, raw or encoded, an encoded slash, a backslash, an empty segment)
is refused before that comparison, and so is a `Host` header configured on
the upstream that names another host or port than the address. Anything
else fails with "sign-in needed" before it is sent. One request uses one
sign-in: the token, a `401` retry and a renewal belong to the sign-in its
address was checked against. A new sign-in, a sign-out, a changed address,
a lost sign-in or a removed upstream starts a new one; a retry or renewal
of an earlier one sends nothing, stores nothing and marks nothing lost. A token within 60 s of expiry is renewed first; a `401` renews
once and retries; a second `401` marks the sign-in lost. Renewal runs
under a per-upstream lock with an overall limit of 9 s. Outcomes:

- renewal refused by the server (`invalid_grant` and other `4xx`): tokens
  deleted, state **sign-in needed**;
- token endpoint unreachable, `5xx` or `429`: the request fails with
  "the sign-in service is not answering", tokens kept;
- no tokens: the request fails at once with "sign-in needed", **without
  contacting the server**; the health probe reports the same without
  network.

No request waits for a browser. A lost sign-in and a step-up re-run the
probe in the background so profiles drop or regain the tools.

### Marketplace
The registry is no longer a source (rc16). A remote entry from the
curated index or added by hand, with no secret field, is probed with an
unauthenticated `initialize` while its plan is built: a `401` with a
`Bearer` challenge sets `plan.sign_in`, which is part of the plan hash.
Installing it writes `oauth: {}` instead of a header; the consent panel
says a sign-in follows, and the dashboard opens the sign-in right after
the install.

### Dashboard (Add-ons page)
- Installed list: a row that needs a sign-in shows "Sign-in needed" or
  "Asks for more access" with **Sign in**; a signed-in row offers **Sign
  out** (confirmed). Servers connected by hand (not from Browse) that use a
  sign-in are listed below the installed add-ons.
- Sign-in dialog: who signs in where (issuer), the **"everyone using it
  through palaia acts as you"** notice, the scopes as checkboxes
  (preselected as above, nothing else), a field for more scope names, the
  scopes a step-up asked for, and the own-client form (with the return
  address to register) — open by default when the server needs it.
- After **Continue**, a link opens the service's page in a new tab. With
  the loopback address, the dialog explains the error page and takes the
  pasted address; with the HTTPS address, the tab comes back to the
  Add-ons page by itself and the dialog checks on focus or on **I've
  signed in**.
- English and German.

### REST
Under `/api/gateway/upstreams/{key}`: `GET sign-in`, `POST
sign-in/options`, `POST sign-in/start`, `POST sign-in/complete`, `PUT
sign-in/client`, `DELETE sign-in/client`, `DELETE sign-in`; plus the
callback above. `UpstreamOut` and `InstalledAddonOut` carry `sign_in`
(state, issuer, granted and requested scopes, expiry, client kind,
`acts_as_owner`). The mutating routes are dashboard-only
(`ROUTE_EXCEPTIONS` in the admin catalog): a sign-in needs the owner's
browser, and an agent must not be able to point it at another account.
`palaia_server_connect` takes `oauth: {}` and says the owner signs in on
the Add-ons page.

## Known limit (stated in the UI)
The upstream sees one account: the owner's. Every AI app, person and
palaia agent that reaches the server's tools through a profile acts as the
owner there, with the scopes the owner allowed. Per-user sign-ins are a
non-goal.

## Deliverables
1. `upstream/oauth_protocol.py`: challenge parsing, discovery, endpoint
   rules, DCR, PKCE, authorization address, response check, token requests.
2. `upstream/oauth.py`: `UpstreamOAuth` (pending flows, storage, renewal,
   states) and `UpstreamOAuthAuth`.
3. `upstream/oauth_api.py`: the routes above.
4. `upstream_oauth` table in the SecretStore; `oauth` in `UpstreamConfig`;
   the transport and probe wiring in `UpstreamService`.
5. Marketplace detection and install (`market/install.py`).
6. Dashboard: `routes/AddonSignIn.tsx` and the Add-ons page wiring.
7. Tests against a fixture authorization server and protected MCP
   resource (`tests/upstream/oauth_fixture.py`).

## Acceptance criteria
- [x] end to end against the fixture: discovery, DCR (native, public,
      `none`), authorization with S256 and `resource`, code exchange with
      verifier and `resource`, tools callable through `UpstreamService`
- [x] an authorization server without `code_challenge_methods_supported`,
      or with only `plain`, is refused before any request reaches it
- [x] metadata whose `issuer` differs from the issuer asked for is refused
- [x] a response whose `iss` differs is refused without a token request and
      without showing its error; a missing `iss` is refused when the server
      advertises it
- [x] `state`: single use (also after a refused answer), unknown refused,
      expired after 10 minutes; a pasted address for another server's flow
      is refused and leaves that flow alone; a loopback flow does not
      complete through the HTTPS callback
- [x] renewal without a browser, before expiry and after a `401`
- [x] a revoked refresh token: sign-in needed in under 5 s, the probe says
      so, and no further request reaches the server
- [x] step-up: the missing scopes are recorded, the grant is not widened,
      the next sign-in preselects the union
- [x] a client the owner registered is used with its secret and no DCR
- [x] redaction: no access token, refresh token, verifier or client secret
      in any REST answer, log line (DEBUG), `config.yaml` or the secrets
      listing; the stored values are encrypted
- [x] the HTTPS callback redirects only to the Add-ons page, ignores
      `next`/`redirect_uri` parameters, refuses a replay without a
      `Location`, and reflects no markup
- [x] marketplace: a remote entry behind a `Bearer` challenge installs with
      `oauth`, reports sign-in needed, and works after signing in
- [x] dashboard: preselection, chosen scopes sent, paste completion, the
      return flow, own client, step-up notice, sign-out, German
- [ ] owner test against a real server (see "Unverified")

## Unverified
- Whether `api.inference.sh` and `api.snag.ac` accept a dynamic
  registration with the loopback or an HTTPS return address on an
  arbitrary host (no registration was sent to them).
- The full sign-in against any real authorization server.

## Non-goals
Per-user sign-ins (each hub user with their own account upstream); CIMD
and any palaia-run relay or registration service (owner decision 1);
revoking tokens at the authorization server on sign-out (RFC 7009; the hub
forgets them); `private_key_jwt` and other asymmetric client
authentication; the client-credentials grant; sign-ins for `stdio`
upstreams.
