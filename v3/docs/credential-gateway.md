# The credential gateway — protocol

> **Normative.** Implements [SPEC-705](../specs/SPEC-705-credential-gateway.md):
> how a device program (`palaia`, `v3/device/`), an AI app over MCP and the
> dashboard talk to the hub's credential gateway, as built. The hub side is
> `palaia_hub.credentials` (credentials, gateway, `/gateway/v1/config`,
> `/gateway/v1/forward`, MCP tools) and `palaia_hub.devices` (sign-in,
> device keys, install scripts).

**Use, never reveal.** A credential value leaves the hub only inside a
request to a host it is bound to. No response, tool result, log line,
journal entry, event or error contains it.

## 1. Transport

Everything for devices is under `/gateway/v1/`, with JSON bodies. In Cloud
and Open mode a device reaches it through the cloud entry over HTTPS
(`/gateway` is one route of the cloud entry, see
[exposure.md](exposure.md) §5c); plain HTTP is allowed only where `/mcp` is
(loopback, LAN, tailnet). Locked mode refuses the cloud entry. Over plain
HTTP the device program connects only to an address it has just checked is
loopback or private, on every connection, and never through a proxy (one
from `HTTP_PROXY` sits outside that network); a name that now points
elsewhere is refused, not followed.

Every device request carries its device key in the header
`X-Palaia-Device: pld_…` — never in `Authorization`, which belongs to the
forwarded request. A device key is `pld_` plus 43 characters of URL-safe
base64 (32 random bytes), stored on the hub only as an argon2id hash, shown
once, to the device program.

A request with no valid key (unknown, malformed or revoked) is refused with
`401` and the error `unauthenticated` **before** any credential is looked
at, and nothing is journaled. On the cloud entry those `401`s count in the
SPEC-205 failure limiter's own bucket `gateway-device` (prefix `/gateway/`,
failures only), like failed sign-ins. Only the hub's own refusals count
there (they carry a marker the limiter removes); a service's `401` that the
gateway passes on is the service's answer and counts for nothing.

## 2. Signing a device in (`palaia_hub.devices`)

RFC 8628 device-authorization shape:

- `POST /gateway/v1/device/authorize` `{"name": "<hostname>", "platform": "<os>-<arch>"}`
  → `{"device_code", "user_code" ("ABCD-EFGH"), "verification_uri", "verification_uri_complete", "expires_in": 600, "interval": 5}`.
  `verification_uri` is the dashboard's confirm page; it needs the owner's
  dashboard session and shows name, platform, time and Approve / Deny. Its
  address is never taken from the device's own request alone (its `Host`
  is the device's to choose): Open mode uses the public address; otherwise
  the trusted addresses are the one the signed-in owner opened the Devices
  screen at and the sign-in issuer (not the cloud entry), never a loopback
  name. A device that reached the hub at one of them gets that one, any
  other the first of them. With none known, both links are empty and
  `"message"` says to confirm the code under Settings › Devices; the device
  program prints that instead of a link.
  At most three sign-ins wait per network (an IPv4 address or an IPv6
  /64) and twenty in all; more are refused with `429 too_many_sign_ins`.
- `POST /gateway/v1/device/token` `{"device_code"}` → `400`
  `{"error": "authorization_pending" | "slow_down" | "expired_token" | "access_denied"}`
  or `200` `{"device_key": "pld_…", "device": {"id", "name", "platform"}}`.
  A device code works once and expires after 10 minutes.
- `POST /gateway/v1/device/signout` (with `X-Palaia-Device`) → `204`,
  revokes that key.
- Failed attempts count against the SPEC-205 failure limit (own bucket).

Install: `GET /gateway/v1/install.sh` (POSIX `sh`) and
`GET /gateway/v1/install.ps1` (PowerShell 5.1+) download
`palaia_<version>_<os>_<arch>[.exe]` and `palaia_<version>_checksums.txt`
from the hub version's GitHub release, check the SHA-256, install into the
user's bin directory and run `palaia signin --hub <url>`.

The hub-side seams the gateway uses: `averify_device_key(home, presented)`
(argon2 off the event loop) to identify the caller, `list_devices(home)` for
the dashboard's grant picker, and `touch(home, device_id)` after each
request ("last used").

## 3. `GET /gateway/v1/config`

With `X-Palaia-Device`. Answers `200`:

```json
{
  "device": {"id": "dev_…", "name": "laptop"},
  "credentials": [
    {
      "name": "higgsfield-api",
      "purpose": "Video jobs.",
      "hosts": ["api.higgsfield.ai"],
      "env": {
        "HF_KEY": "palaia-higgsfield-api:palaia",
        "HF_CREDENTIALS": "palaia-higgsfield-api:palaia",
        "HF_API_KEY": "palaia-higgsfield-api",
        "HF_API_SECRET": "palaia"
      }
    }
  ],
  "intercept_hosts": ["api.higgsfield.ai"],
  "version": "<opaque>"
}
```

- `credentials`: every credential granted to this device and not paused.
- `intercept_hosts`: every bound host of those credentials. The device
  program intercepts exactly these and tunnels everything else untouched.
- `version` changes whenever any of the above changes; the device program
  refetches when it does.

## 4. `<ANY METHOD> /gateway/v1/forward`

With `X-Palaia-Device` and `X-Palaia-Target: https://<host>[:port]/<path>?<query>`.
Methods: `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`. The
original request's headers and body follow unchanged (the device program
removes hop-by-hop headers and every `X-Palaia-*` but these two). The body
is streamed; send `Content-Length` when it is known (it is passed on as is),
otherwise chunked.

The answer is the upstream response: status, headers minus hop-by-hop ones,
body streamed (an answer that breaks off: §4.1).

### 4.1 What the hub does

1. **Caller and grant.** Only credentials granted to this device count.
   A request with a credential uses `GET`, `HEAD`, `POST`, `PUT`, `PATCH`,
   `DELETE` or `OPTIONS`; any other method is refused (`no_binding`).
2. **Binding.** The target must be `https`, port 443 (an explicit `:0` is
   port 0, not the default), and a host the
   credential is bound to (exact name), under one of its path prefixes
   (`/v1` covers `/v1` and `/v1/x`, not `/v1x`). The path is first brought
   to one spelling (RFC 3986 §6.2.2): an escaped unreserved character
   (letters, digits, `-._~`) is decoded and every other escape gets
   upper-case hex, so `/v1/%61dmin` is `/v1/admin`; then it is encoded
   exactly as the hub's HTTP client puts it on the wire, so `/v1/ä` and
   `/v1/%c3%a4` are both `/v1/%C3%A4`. Binding, rules, daily limits, the
   journal and the service all get that spelling, and the most specific
   prefix or rule is the longest in that spelling, however it was typed. The
   query is passed on as it came. A path with `.` or `..` segments (raw or
   percent-encoded), an encoded slash or backslash, or `//` is refused. A
   binding prefix or rule path that could never match a path that can be
   sent — a raw `?`, `#` or space, `//`, an encoded slash or backslash — is
   refused when it is saved (one saved by an earlier version keeps loading
   and still matches nothing). **Choosing the credential:** among the
   granted credentials whose binding matches host and path, the longest
   path prefix wins; if several remain, the one whose placeholder the
   request carries, form by form: every one of the credential's header
   forms (and its query parameter) that the request has must hold exactly
   that form filled with the credential's placeholders, and at least one
   must be there. So Higgsfield's Python SDK (`Authorization: Key
   palaia-<name>:palaia`) and its JavaScript SDK (`hf-api-key:
   palaia-<name>`, `hf-secret: palaia`) both name their credential;
   otherwise `ambiguous`.
   **Addresses.** A bound name is resolved by the hub when it connects,
   every address it resolves to is checked, and the hub connects to exactly
   the address it checked (no second lookup). A name with an address that
   is not public — private ranges, loopback, link-local, shared address
   space (tailnets), and an IPv4 one inside an IPv6 address — is refused
   with `no_binding`, unless the owner turned on "The service runs on my
   own network" for that credential. A host name in a binding cannot be an
   address in any spelling (`0x7f.0x0.0x0.0x1` is `127.0.0.1` to a
   resolver). Behind an outbound proxy (the `HTTPS_PROXY` of the hub's
   environment, or the network route's proxy or exit node) the hub still resolves
   and checks the name itself and asks for a tunnel to the checked address, so a
   proxy that allows only names refuses it. A SOCKS proxy from `HTTPS_PROXY`
   carries no credential. A credential allowed on the private network is sent by
   name.
3. **Rules.** The most specific matching rule decides — the longest path
   prefix, then a named method over `*`: `allow`, `block`, or `limit` (up to
   N requests per day, counted per credential and rule, day by the hub's
   local date). No matching rule means allowed. A paused credential refuses
   everything.
4. **Insertion.** The credential's header forms are listed in its binding.
   Every form the request carries is replaced with the real value; when the
   request carries none of them, the first form (the service's default) is
   inserted. A query form replaces its parameter. Hop-by-hop headers, the
   headers the request's `Connection` header names, `Host` and every
   `X-Palaia-*` are removed; `Accept-Encoding: identity`
   is set so an echoed value can be masked. A placeholder is never sent
   upstream in a credential's header. The hub keeps no cookies: a
   `Set-Cookie` goes back to the caller, and only the caller's own `Cookie`
   header goes out.
5. **Redirects are never followed.** A `3xx` goes back as it came; the
   device program follows it itself, and the target host gets nothing
   unless a credential is bound to it.
6. **Echoes are masked.** Every value of the credential (however short)
   and every rendered header value — as itself or with any of its bytes
   percent-escaped in either hex case (`+` for a space), and in base64 — is
   replaced with `*` of the same length, in response header values and body
   (across chunk boundaries), so `Content-Length` stays right. A response
   header whose name carries one is dropped, and so is a `Content-Length` or
   `Content-Encoding` the mask would change (a short numeric value): the
   body still ends where the stream ends. A service's own `X-Palaia-*`
   response headers are dropped too, so no answer of a service looks like
   the gateway's. A body in an encoding the
   hub's pinned HTTP client decodes (`gzip`, `deflate`, and `br`/`zstd` when
   their libraries are installed — taken from the client, not listed by
   hand) is decoded first and sent on without `Content-Encoding`; a body in
   any other encoding, aliases such as `x-gzip` included, is refused with
   `upstream_encoding`, since a mask cannot see into it.
7. **Journal and events.** Every use and refusal is journaled — time,
   credential, caller, method, host, path, status, sizes; never a body, a
   header or a query — and published as `credential.used` /
   `credential.refused` ([events.md](events.md) §3.13).

Bodies in both directions are limited per credential (default 100 MB, at
most 1024 MB). A request whose `Content-Length` is over the limit is refused
before anything is sent; a streamed one is cut off when it passes it.

A response whose `Content-Length` is over the limit is refused with
`too_large` before any of its headers go back. A response without a length
that passes the limit, or that breaks off upstream, has already sent its
status and headers; the hub then **aborts the downstream stream**: the
connection is closed without the final chunk (or short of the announced
length), so the client sees a broken answer and never a clean end. The
journal records it as `failed` (`too_large` or `upstream_unreachable`). The
device program passes that break on to the program it serves.

### 4.2 Refusals and failures

The gateway's own answers carry the header `X-Palaia-Gateway: refused`
(the request was not allowed) or `X-Palaia-Gateway: error` (it was allowed
but could not be completed), and the JSON body
`{"error": "<code>", "message": "<plain sentence>", "dashboard_url": "<optional>"}`.
A response without that header is the upstream's own.

| Code | Status | Meaning |
|---|---|---|
| `unauthenticated` | 401 | No valid device key (sign in again: `palaia signin`) |
| `not_granted` | 403 | A credential is bound here, but not granted to this caller |
| `no_binding` | 403 | No credential may be sent to this host and path (or not https, another port, a dot segment, another method, an address on a private network) |
| `ambiguous` | 409 | Several credentials fit equally; give them their own paths, or send the placeholder |
| `rule_blocked` | 403 | A rule blocks this method and path |
| `daily_limit` | 429 | Today's requests under a limit are used up (`dashboard_url` to change it) |
| `paused` | 423 | The owner paused the credential |
| `no_value` | 409 | The owner has not entered the credential's value yet |
| `too_large` | 413 | The body is over the credential's size limit |
| `upstream_unreachable` | 502 | The service could not be reached (`error`) |
| `upstream_tls` | 502 | The service's certificate was not valid; nothing was sent (`error`) |
| `upstream_encoding` | 502 | The service answered in an encoding the hub's HTTP client does not decode (`x-gzip` and other aliases included), so it was not passed on (`error`) |

`not_found` (404) exists only for AI apps, whose `palaia_api_request` names
a credential.

## 5. Placeholders

A placeholder is the fixed, non-secret value a program sees in an
environment variable instead of the credential. Its shape follows the
service's format so the service's SDK accepts it:

- One value: `palaia:<name>`.
- An `id:secret` pair (Higgsfield): `HF_KEY` and `HF_CREDENTIALS` get
  `palaia-<name>:palaia` — **exactly one colon**, because the JavaScript SDK
  (`@higgsfield/client` 0.2.6, `auth.js`) splits the value at `:` and
  ignores it unless there are exactly two parts. `HF_API_KEY` gets
  `palaia-<name>`, `HF_API_SECRET` gets `palaia`. The Python SDK
  (`higgsfield-client` 0.2.0) sends `Authorization: Key <HF_KEY>`; the
  JavaScript SDK sends the halves as `hf-api-key` and `hf-secret`. The
  Higgsfield preset binds all three header forms, so each SDK's own form is
  replaced and no second one is added.

## 6. AI apps (MCP)

On every profile (AI-app connection) the owner granted at least one
credential to — never on the curator's, and never on one that checks no
access token — two tools appear; a grant change rebuilds the profile. The
tools call as their profile, so they need a verified caller: they are
mounted only where the profile has a token verifier (its tokens are pinned
to that one path), each call needs a verified access token (without one
the tool is neither listed nor run), and a profile without a verifier
cannot be granted a credential. A profile path is only a name: each
profile has a *generation*, new whenever a profile is created at that path
(`server/src/palaia_hub/gateway/generations.py`). Deleting a profile ends
it: its grants, token verifier, access keys and OAuth sign-ins go with it,
a grant counts only for the generation it was given to, and a token issued
before the profile was created is refused on it. A profile created again
under the same path starts with nothing.

- `palaia_credentials_list` — name, purpose, hosts, path prefixes,
  environment variable names, paused. Never a value.
- `palaia_api_request(credential, url, method?, headers?, body? | body_base64?)`
  — the same gateway (caller kind `profile`, `via: mcp`); returns `status`,
  the useful response headers, and `body` (text) or `body_base64`, cut at
  1 MB (`truncated`). Request bodies up to 8 MB. Refusals are tool errors
  with the code and the dashboard link.

The admin tool `palaia_credential_prepare` (SPEC-703 family `credentials`,
scope `hub:admin`) creates a credential's shape — name, preset, purpose,
hosts, paths, environment names — granted to nobody, and returns the
dashboard link where the owner types the value. **No MCP tool accepts or
returns a credential value**; the dashboard routes that set a value, the
binding, grants, rules or pausing have no admin tool
(`palaia_hub.admin.catalog.ROUTE_EXCEPTIONS`), so no AI app can widen what
it may use. `palaia_secret_set` cannot reach a credential's value: values
live in the secret store's own table for them (`credential_values`), which
the ordinary secret API neither lists, reads, writes nor deletes, whatever
a secret is called. No secret name is reserved: every name SPEC-302 allows
stays an ordinary secret, as it was before credentials existed.

## 7. The dashboard (`/api/credentials`, only for a signed-in owner)

Every route here, and the device routes under `/api/devices` (list,
confirm, deny, sign out) and the backup-password routes, need a signed-in
owner in every mode: also in Locked mode without dashboard sign-in, and
while no owner account exists yet (the dashboard's sign-in gate then lets
every caller through so the setup wizard stays reachable). Without one they
answer `403`, and the dashboard explains that and offers to turn sign-in
on. The admin session gate records the owner it admitted on the request
(`palaia_hub.admin_session.require_owner_session`); the one other caller is
`palaia_credential_prepare`, run in-process for a connection that holds
`hub:admin`. A body that does not fit is refused with `422` and a plain
sentence that names the field only — never the value sent, never a field
name the caller made up (`palaia_hub.security.quiet_validation`).

| Route | What it does |
|---|---|
| `GET /api/credentials` | Credentials (shape, `has_value`, never a value), presets, signed-in devices, whether a backup password is set |
| `POST /api/credentials` | Create a shape from a preset (`bearer`, `header`, `query`, `higgsfield`); `header_name` for `header`, `query_param` (default `api_key`) for `query`; granted to nobody |
| `PATCH /api/credentials/{name}` | Purpose, hosts, paths, header name, query parameter name, environment names, size limit |
| `PUT /api/credentials/{name}/value` | `{"values": {field: value}}` — the one place a value travels in; every field at once |
| `PUT /api/credentials/{name}/grants` | `{"grants": [{"kind": "device" \| "profile", "id", "generation"}]}`; a device that has signed out since is dropped, an unknown one refused. A connection (`profile`) must exist, and a new grant to it names the `generation` that `GET /api/gateway/profiles` shows: a connection deleted and created again under the same path has a new one, so a page loaded before cannot grant it |
| `PUT /api/credentials/{name}/rules` | `{"rules": [{"method", "path_prefix", "action", "per_day"}]}` |
| `PUT /api/credentials/{name}/paused` | `{"paused": true \| false}` |
| `DELETE /api/credentials/{name}` | Shape and values |
| `GET /api/credentials/journal`, `GET /api/credentials/{name}/journal` | Recent uses and refusals |

**The first credential needs a backup password.** Creating a credential or
saving a value is refused (`409`, with the link to Settings › Backups) until
`palaia_hub.backup_crypto.password_is_set(home)` is true: once credentials
exist every backup archive is encrypted with it (SPEC-705 "Backup
encryption", [backup-restore.md](backup-restore.md)).

## 8. Storage

- Values: the hub's secret store (`secrets.sqlite3`, Fernet, `0600`), in its
  table `credential_values` (credential, field), apart from the ordinary
  secrets. A credential's values are replaced together in one transaction,
  after every field was checked, and read together in one statement, so a
  key pair is never sent half rotated.
- Shapes, journal (last 20 000 entries) and daily counters:
  `credentials.sqlite3` in the hub home, `0600`. No value is ever written
  there.

## 9. Test seam (tests only)

A `TestSeam` — `host_overrides` (bound host → `address:port`, the host
name still used for TLS and `Host`) and `extra_ca_file` (trusted next to the
system CAs) — lets end-to-end tests run the gateway against a local fake
HTTPS API without DNS or the internet. It is **never configuration**: only
code passes it in, through `build_production_app(credential_test_seam=…)`.
The tests do so directly; end-to-end runs start the hub through the test
entry point `server/tests/credentials/seam_hub.py` (`--override
HOST=ADDRESS:PORT`, `--extra-ca FILE`), which is not part of the installed
package, refuses any mode but Locked and any address but loopback, and says
loudly that it is a test hub. `palaia serve` refuses to start when
`config.yaml` names `credential_gateway_test`, in every mode, so a test
target copied by mistake can never receive a credential.
