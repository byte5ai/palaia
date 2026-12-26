# palaia Access Modes & the Exposure Wizard

> **Normative.** Implements [SPEC-205](../specs/SPEC-205-modes-exposure.md):
> the REST surface behind `palaia_hub.modes`, and the dashboard's **Settings ›
> Access & sign-in** page (`v3/web/src/routes/Exposure.tsx`). MASTERPLAN §5.5 is the
> binding policy this document explains, not re-derives.

## 1. The three modes, and what actually changes

| Mode | MCP endpoints | Admin dashboard | Sign-in |
|---|---|---|---|
| **Locked** | your network only | your network only | optional |
| **Cloud** | public (via a tunnel) | your network only | mandatory |
| **Open** | public | public | mandatory + hardening checklist |

This table (MASTERPLAN §5.5) is enforced in code, in two layers:

1. **Config-load time** (`palaia_hub.config.HubConfig`) — `cloud`/`open`
   refuse to load at all without `auth_enabled` or `oauth.enabled`; `cloud`
   additionally refuses a public/wildcard bind address (the dashboard must
   stay off the same public listener a tunnel can reach).
2. **Wizard time** (`palaia_hub.modes.policy.build_candidate_config`) — the
   same rule, checked *before* anything is written to disk, plus two
   wizard-specific checks config-loading has no reason to make: an
   `oauth.enabled` with no `oauth.issuer`, and an `exposure.public_url`
   that is not `https://`.
3. **Request time** (`palaia_hub.admin_session.AdminSessionMiddleware`) — the
   "Sign-in" column of the table above, for the *dashboard* rather than for
   MCP: every `/api/*` route needs a live owner session, mandatory in Open,
   on by default in Cloud, opt-in in Locked. See
   [dashboard-signin.md](dashboard-signin.md), which also covers why Open
   mode is refused on a hub that has no way to sign in at all (issue #242).

**The vendor-cloud reality check, stated plainly:** claude.ai and ChatGPT
connect to a custom connector *from their own vendor cloud*, never from
your device. In Locked mode they cannot reach palaia no matter what your
local network looks like — Cloud mode (a tunnel pointed at the MCP
endpoint) is the sweet spot for "I want claude.ai/ChatGPT/my phone to reach
my memory"; Open mode is only for someone who deliberately wants the
dashboard itself on the internet too.

## 2. The mode-change API

`GET /api/mode` returns two states, not one:

```json
{
  "active_mode": "locked",
  "configured_mode": "cloud",
  "restart_required": true,
  "host": "127.0.0.1",
  "auth_enabled": true,
  "oauth_enabled": false,
  "oauth_issuer": null,
  "dashboard_require_sign_in": null,
  "public_url": null,
  "tunnel": null,
  "fixed_by_environment": {}
}
```

`active_*` is what the **running process** was actually built from;
`configured_*` is what is currently on disk (`config.yaml`). They differ
whenever a change has been saved but the hub has not restarted yet — the
hub does not pretend a running gateway/OAuth server reconfigured itself
live; `restart_required` says so honestly instead.

`fixed_by_environment` names each of these settings that an environment
variable fixes, with the variable (`{"mode": "PALAIA_MODE"}`). The variable
wins over `config.yaml` at every start, so `POST /api/mode` refuses to change
such a setting (400, naming the variable) instead of saving a value that would
never apply, and the dashboard shows the choice as fixed. The compose file and
the app-store packages set no `PALAIA_MODE`: the dashboard decides. Until
3.0.0-rc24 the packages did set it, so a mode stored there may never have been
used. If it cannot run with the other settings (for example `cloud` without
sign-in), an app-store install starts in `locked` and says so under the
start-up problems; every other install refuses to start, as before.

`POST /api/mode` accepts any subset of `mode`, `host`, `auth_enabled`,
`oauth_enabled`, `oauth_issuer`, `dashboard_require_sign_in`, `public_url`,
`tunnel` — omitted fields keep their current value. Two things happen on every call, success or
refusal:

- **An audit entry** is appended to `mode_audit.jsonl` under the hub's home
  directory (`from_mode`, `to_mode`, `accepted`, `reason`, `changed_keys`,
  a stable `id` and timestamp) — a refused attempt is itself a
  security-relevant signal and is kept, not discarded.
- **On acceptance only**, an `hub.mode_changed` event is published on the
  event bus (`from_mode`, `to_mode`, `restart_required`, `changed_keys` —
  see `docs/events.md` §3) and the change is written into `config.yaml` by
  patching only the touched keys — every comment and every untouched
  setting survives byte-for-byte (`palaia_hub.modes.patch`; PyYAML has no
  round-trip mode that preserves comments, so this edits the file as text
  rather than re-serializing it).

A change to `mode`, `host`, `auth_enabled`, `oauth.enabled`,
`oauth.issuer` or `dashboard.require_sign_in` needs a hub restart to take effect (those build the
gateway/OAuth wiring once, at startup). A change to only
`exposure.public_url`/`exposure.tunnel` is live immediately — nothing at
startup depends on either; they exist purely to back the wizard's own UI
(the connect-a-client page's filled-in address, the self-test's target).

The dashboard's Settings › Access & sign-in page sends the mode; for Cloud
and Public also the public address (stored as `public_url` and as the OAuth
issuer, with `oauth.enabled` turned on) and the kind of tunnel; and the two
switches for AI apps' access keys (`auth_enabled`) and the dashboard's
sign-in (`dashboard_require_sign_in`). Only `host` has no form field.

## 3. Tunnel guidance

`POST /api/exposure/tunnel` with `{"kind": "tailscale" | "cloudflared", "hostname"?: string, "local_port"?: number, "mode"?: "cloud" | "open"}`
(without `mode`, the configured one) returns a ready-to-use config plus the commands that apply it. Both
providers scope what they forward to exactly what the current mode needs:

- **Cloud mode** forwards only `/mcp`, `/oauth`, `/.well-known`,
  `/telegram/webhook` and `/gateway` — the MCP endpoint, the sign-in pages a
  remote browser needs to complete an OAuth login, Telegram's webhook and
  the credential gateway for devices (SPEC-705, §5c), nothing else. The
  dashboard and the REST admin API stay off
  the tunnel entirely, matching §1's table even once a tunnel makes the box
  reachable from the internet.
- **Open mode** forwards everything (`/`).

`GET /api/exposure` additionally reports which of `tailscale`/`cloudflared`
were found on the host (a plain `shutil.which` lookup — `palaia_hub.modes.detect`;
neither binary is shelled out to). Detecting neither still offers both
configs, plus "I have my own reverse proxy", which gets no generated
config at all — just the same path-scoping rule stated in prose.

## 4. The public-URL self-test — no fake green

`POST /api/exposure/selftest` with `{"public_url": "..."}` makes the hub
fetch its public address **itself**, the way a cloud AI app does, and
reports each check with the real reason when one fails
(`palaia_hub.modes.selftest`): the sign-in discovery document names this
hub's issuer, the MCP endpoint asks for a token, the credential gateway for
devices answers `/gateway/v1/config` without a device key with its own `401
unauthenticated` refusal (check `gateway`, on a hub that has the gateway;
SPEC-705), and — outside `open` mode — `/api/info` and `/` are refused (404 or 403, as the cloud entry answers
them; a redirect, a sign-in prompt, an error or no answer does not count as
private). Nothing in the wizard claims a public URL works without this check
actually having passed.

Each check's `detail`, and `error` when the test stopped, is an English
sentence. Each also comes as a stable `code` with the values it names in
`params` (`error_code` and `error_params` for `error`; the codes are
`palaia_hub.modes.selftest.SelfTestCode`), so the dashboard words the
result in the reader's language, in the first-run setup too (issue #734).

The address comes from the request, so the hub fetches only an `https` URL
whose host resolves to public addresses — or to Tailscale's, where MagicDNS
answers a Funnel name with the node's own — and connects to the address it
checked. Loopback, private, link-local (cloud metadata) and reserved
addresses are refused before anything is sent; each answer is read up to
64 KiB, and the whole check stops after 20 s.

## 5. Auth-endpoint rate limiting

Mounted only when `mode` is `cloud`/`open` (`palaia_hub.modes.rate_limit.AuthRateLimitMiddleware`,
wired in `palaia_hub.app.create_app`) — `locked` mode has no public attack
surface to throttle. It throttles **failures, not volume**: a
`(client IP, path)` bucket only fills when the endpoint's own response was
itself a failure (status ≥ 400). A legitimate burst of successful traffic
— the exact multi-device refresh fan-out MASTERPLAN §5.5 calls out as the
"mcp-hub daily re-login incident" this hub must not reproduce — is never
throttled; repeated *failed* logins, token requests or registrations are.
Covers `/oauth/token`, `/oauth/login`, `/oauth/register`, `/oauth/revoke`,
`/oauth/logout`, and `POST /api/auth/tokens`. Telegram's webhook has one
shared bucket per caller for every bot: the `401`s under
`/telegram/webhook/` (a wrong secret header) count, Telegram's own
deliveries never do.

**SPEC-502 added two things to this** (see
[security/threat-model.md](security/threat-model.md) §5):

- **The admin surface is covered too.** SPEC-401's session gate refuses an
  unauthenticated caller with a 401, and those refusals now fill a bucket
  of their own — one shared bucket per caller for the whole of `/api/*`,
  so walking routes does not buy ten fresh tries per route. Only a refusal
  of a presented session cookie counts, each distinct value once per
  window (issue #593): a request with no session cookie guesses nothing,
  and a stale cookie is one guess however often the browser sends it, so
  opening the dashboard before signing in never locks the owner out.
  `/api/health` and `/api/info` are never throttled: the sign-in page reads
  them, and a locked-out operator must still be able to see that the hub
  is alive.
- **The caller is identified correctly behind a reverse proxy.** In the
  packaged image nginx is the only public listener and the hub sees
  loopback for every request, which used to collapse every caller into one
  bucket — no per-attacker limit, and one attacker locking out everyone.
  The bucket key now reads `X-Forwarded-For` **only** when the immediate
  peer is loopback, and takes its **last** entry — the one the proxy
  appended, which a caller cannot forge (`palaia_hub.security.client_ip`).

## 5c. The credential gateway on the cloud entry (SPEC-705)

Devices outside the owner's network — a laptop on the road, a rented
server — use their credentials through the cloud entry: `/gateway` is one
more route there, in both `deploy/nginx.conf.template` (its own location)
and `palaia_hub.modes.cloud_entry.CLOUD_ENTRY_PREFIXES`; a test keeps the
two lists identical. No new port, listener or tunnel.

- **Locked mode refuses it** like every cloud-entry request (403
  `cloud_access_off`); on the LAN or tailnet the private door serves it.
- **No key, no matching.** Every request needs a valid device key in
  `X-Palaia-Device`; without one the hub answers `401 unauthenticated`
  before it looks at any credential, and journals nothing (an anonymous
  caller cannot fill the owner's journal).
- **Throttled like failed sign-ins.** Those `401`s count in the SPEC-205
  failure limiter's own bucket for `/gateway/` (`gateway-device`), per
  caller, failures only — a device's successful traffic is never throttled.
- **Its body limit is the largest a credential can allow**
  (`MAX_SIZE_LIMIT_MB`, 1024 MB; the hub enforces each credential's own,
  default 100 MB), not the 16 MB of `/mcp`, and neither direction is
  buffered (`proxy_request_buffering off`, `proxy_buffering off`), so an
  upload streams through instead of piling up in nginx's temp files.
- The protocol is in [credential-gateway.md](credential-gateway.md).

## 5b. Browser-hardening headers, and HSTS

Every response the hub serves carries `X-Content-Type-Options: nosniff`,
`Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`,
`Cross-Origin-Opener-Policy: same-origin`, a `Permissions-Policy`, and a
content-security policy chosen per surface — a strict one for the
dashboard, a stricter "nothing at all" one for the sign-in pages (which
carry no script), and a deny-everything one for `/api/*` and `/mcp/*`,
which nothing should ever render (`palaia_hub.security.headers`). The
packaged image's nginx repeats the same set on the static dashboard it
serves directly.

The sign-in and consent pages' forms may post only to the hub itself
(`form-action 'self'`), with one addition: the origin of the AI app's
redirect address, once the hub has checked it against the app's
registration. Browsers apply `form-action` to the redirect that follows a
form too, and the answer to **Allow** or **Deny** is exactly that redirect
back to the app. An app whose redirect address is an IPv6 literal
(`http://[::1]:…`) cannot be allowed this way: the policy language has no
form for it.

**`Strict-Transport-Security` is sent only when the request actually
arrived over TLS** — learned from `X-Forwarded-Proto` behind a tunnel or
reverse proxy, or from the connection itself. This is the one hardening
header that must not be a default: a browser that pinned
`http://palaia.local` to HTTPS could not reach a LAN hub at all. So it
appears exactly when it should — the moment you put a tunnel in front of
the hub — and never before. If you terminate TLS in your own reverse proxy,
make sure it forwards `X-Forwarded-Proto`, or the header will not be sent.

## 6. The Open-mode hardening checklist

`GET /api/exposure`'s `checklist` array states, per item, whether the hub
verified it itself (`auto: true`, `passed: true|false`) or whether only the
operator can confirm it (`auto: false`, `passed: null`):

| Item | Verified how |
|---|---|
| Sign-in is required | Auto — `auth_enabled` or `oauth.enabled`. |
| Auth endpoints are rate-limited | Auto — whether §5's middleware is actually mounted. |
| The public URL serves valid TLS | Auto once a self-test has run against it (a successful fetch implies a valid handshake); manual, "not checked yet", until then. |
| The owner account has its own password | Auto when the caller has OAuth-store access to check; manual otherwise. Open mode additionally *refuses to load* without it — see [dashboard-signin.md](dashboard-signin.md) §5. |
| You understand the dashboard itself is now public | Always manual — a conscious choice, not a fact to verify. |

## 7. No MCP App

Per `docs/design/principles.md`'s access table and MASTERPLAN §4 rule 8's
standing question ("is an MCP App the right surface for this?"): **no** —
access mode, exposure and token revocation change the attack surface
itself, so the dashboard page is not wrapped as an MCP App.

A key that may manage palaia does reach these settings through plain tools:
`palaia_exposure_status`, `palaia_tunnel_guidance` and
`palaia_exposure_selftest` read and test, and `palaia_settings_set` changes
the same settings as `POST /api/mode`, only with `confirm: true` (without it
the tool answers with what would change).
