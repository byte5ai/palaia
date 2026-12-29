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
3. **Redirect URI** (extended 2026-12-29): the first of these the hub has
   and the authorization server registers:
   a. `dashboard`: the owner has the dashboard open over HTTPS (the
      request's `Origin`): `<origin>/api/gateway/upstream-oauth/callback`.
      Only the owner's browser has to reach it, so an HTTPS name inside a
      private network works.
   b. `public`: the hub has a public HTTPS address (`exposure.public_url`
      in `cloud` and `open` mode): `<public>/oauth/upstream/callback`. No
      path is opened for it: the cloud entry forwards `/oauth` already.
   c. `paste`: a loopback address
      `http://127.0.0.1:47863/palaia/oauth/callback` (RFC 8252 §7.3).
      Nothing listens there: the browser shows an error page, the owner
      pastes its full address into the dashboard, and the hub completes
      the flow.

   The hub never accepts a code whose `state` is not one of its own pending
   flows. A client registered by hand keeps the address it was registered
   with while that still leads to the hub.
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
  the strict form), compared in one spelling of scheme, host and port. A
  `resource` with a query matches only the same path with the same query.
  The first `authorization_servers` entry is used.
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
  local; for a local server only loopback is allowed besides public
  addresses.
- **Network boundary.** Every request of a sign-in (discovery,
  registration, code exchange, renewal) resolves a name once, checks every
  address it got and connects only to a checked one: a public address, or
  loopback when the MCP server itself is on loopback. The MCP server's own
  host is exempt, since the owner chose it. Behind an outbound proxy of
  the environment the same check holds: the hub resolves and checks the
  name and asks the proxy for a tunnel to the checked address (as for
  credentials, issue #1045). A name with no address is an unreachable
  server.
- **Bounded answers.** Discovery documents, registration and token answers
  are read as a stream and cut at 64 KiB; redirects are not followed. Each
  request has an overall deadline of 8 s however the server paces its
  bytes, the whole discovery one of 20 s. The unauthenticated `initialize`
  that looks for the challenge reads only status and headers, so a server
  that answers with an endless event stream cannot hold it.
- **Errors from servers.** A refused registration, token request or
  authorization answer is reported by its OAuth error code only when the
  code is one RFC 6749 or RFC 7591 defines, else as its status or "an
  error"; `error_description` and any other text from the server is never
  shown.
- **Client credentials are bound to one issuer.** A dynamic registration
  is reused only with the issuer and return address it was made for. With
  `client_secret_basic`, client ID and secret are form-encoded before they
  are joined (RFC 6749 §2.3.1).
- **Step-up.** A `403` with `error="insufficient_scope"`, also on the
  retry after a renewal, records the missing scopes; the next sign-in preselects the union of the granted and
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
2. **Start** (`POST …/sign-in/start` with the chosen scopes and the issuer
   and resource the options showed): discovers again and answers `409`,
   storing and sending nothing, when the server now names another issuer
   or resource; the flow keeps the metadata it was started with. Then it
   registers if
   needed, creates PKCE and a `state` of 32 random bytes, keeps a pending
   flow (one per upstream, at most 32 in all, **10 minutes**) and returns the
   authorization address.
3. **Return:** the dashboard's HTTPS callback
   (`GET /api/gateway/upstream-oauth/callback`, owner session required;
   without one it answers a page that asks the owner to sign in and leaves
   the `state` pending), the public address or the pasted address (`POST
   …/sign-in/complete`).
   **Public address** (`GET /oauth/upstream/callback`, no session there): the
   answer is kept in memory with the pending flow its `state` names, the
   page says to go back to palaia, and nothing is checked, exchanged or
   revealed. The first answer counts; a later one changes nothing. The
   dashboard that started the sign-in asks `POST …/sign-in/finish` (owner
   session) every two seconds and on focus; that call takes the flow out,
   checks the answer and exchanges the code. A dashboard waiting for the
   HTTPS callback asks the same way. It names the sign-in it waits for (its
   `expires_at`), so one completed meanwhile, also by a later start or for
   another dashboard, counts as complete, and one the service or the owner
   refused, or that ran out of time, ends the waiting with the reason. An answer nobody picks up ends
   with the flow after 10 minutes.
   The HTTPS callback passes the session gate without a session (only
   `GET`, `HEAD` and `OPTIONS`, `SESSION_OPTIONAL_PATHS`), so that page also
   appears with an expired session and in the `open` posture.
   The pasted address must be exactly
   `http://127.0.0.1:47863/palaia/oauth/callback` with a query: no user
   info, other spelling of host or port, fragment or whitespace; repeated
   parameters are refused.
   Every pending flow the answer names in a `state` parameter is **taken
   out before anything is checked**, also when `state` is repeated, so a
   state works once even when its answer is refused; an expired one is
   refused.
   A pasted address for another upstream's flow is refused and leaves that
   flow alone. A flow completes only the way it was started to return.
4. **Code exchange** with verifier, `resource` and client authentication
   (`client_secret_basic` or `_post` as the server lists, else none); the
   tokens replace those of every issuer of the upstream in one transaction,
   so a new sign-in that fails keeps the old one. A newly registered client
   replaces the one the current sign-in is renewed with only now, too.

Signing out, saving or removing a client, changing the address and
removing the upstream end every pending flow of that upstream, also one
whose code exchange is running: its tokens are not stored. `PUT
…/sign-in/client` carries the issuer and resource shown, like Start, and
answers `409` the same way.
With `paste` the client is kept for the loopback address instead of the
first one the hub has, for a service that takes no other.
A client registered for a flow that is not complete is kept in memory, while
an earlier sign-in is in use, and used again by the next start.

Both returns answer with a page that closes its own tab (one inline script,
allowed by its hash in the page's own policy): the dashboard gives up its
handle to the tab, so it cannot close it. If the browser keeps the tab open,
the HTTPS callback's page goes on to the fixed address
`/add-ons?signed_in=<key>`, and the public one says the tab can be closed.
No target is taken from the request; on an error the callback shows an
escaped page with status 400 and no script. Access logs keep no query: nginx logs the path and
referrer without it, and the hub's own access logger strips it, so code
and state of a callback are not written to a log.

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
of an earlier one sends nothing, stores nothing and marks nothing lost.
A token within 60 s of expiry is renewed first; a token the server gave
no refresh token for is used until it expires. A `401` renews once and
retries; a second `401` marks the sign-in lost. Requests that need a
renewal at the same time share one per sign-in; each waits at most 9 s
from when it started waiting, and the renewal itself is cut at 9 s.
Outcomes:

- renewal refused by the server (`invalid_grant` and other `4xx`): tokens
  deleted, state **sign-in needed**;
- token endpoint unreachable, `5xx`, `429` or past the 9 s: the request
  fails with "the sign-in service is not answering", tokens kept;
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
  "Asks for more access" with **Sign in**; a signed-in row, and one that
  asks for more access, offers **Sign out** (confirmed). Servers connected by hand (not from Browse) that use a
  sign-in are listed below the installed add-ons.
- Sign-in dialog: who signs in where (issuer), the **"everyone using it
  through palaia acts as you"** notice, the scopes a step-up asked for, and
  under **Advanced** (open for a step-up) the scopes as checkboxes
  (preselected as above, nothing else), a field for more scope names and the
  own-client form (with the return address to register, or the loopback
  one if the service refuses that); that form is shown directly when the
  server needs it. For a client the owner registered, the dialog names the
  return address the service must know, and says so when the dashboard is
  open at another one. When **Sign in** or saving a client
  meets a `409`, the dialog shows the message and the issuer the server
  names now; **Sign in** then confirms that one.
- **Sign in** opens the service's page in a new tab with that one click: the
  tab opens at once (a browser allows it only right after a click), without
  a link back to the dashboard, and goes to the service when the hub has
  answered. If the browser blocks it, the dialog shows a link instead. The
  import (Memories › Import) starts the sign-in with the click on
  **Connect**, with the preselected scopes, and reads on after it.
- With the loopback address, one sentence says
  the error page is expected and the dialog takes the pasted address; in
  the other two cases the dialog notices the return by itself, and offers to
  start again with the loopback address: a service may refuse the address
  only on its own page, where palaia does not see it.
- English and German.

### REST
Under `/api/gateway/upstreams/{key}`: `GET sign-in`, `POST
sign-in/options`, `POST sign-in/start`, `POST sign-in/complete`, `POST
sign-in/finish`, `PUT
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
- [x] an issuer or resource other than the one shown: `409`, nothing
      stored or sent; the dialog shows the new issuer
- [x] sign-out, a new or removed client, a changed address and removal end
      pending flows, also one in its code exchange
- [x] a name that resolves to a private address is not contacted; answers
      are capped and bounded in time; the challenge probe does not wait
      for an event stream
- [x] concurrent renewals share one; each waiter gets its answer within
      9 s; a token without refresh token is used until it expires
- [x] a failed new sign-in keeps the old tokens; repeated `state` values
      are all consumed; `client_secret_basic` form-encodes
- [x] the callback page appears without a session; access logs carry no
      query
- [x] the public address completes nothing without the owner's dashboard,
      takes only its own flows' answers, once, and passes the cloud entry
- [x] a server that registers no HTTPS address falls back to the pasted one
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
