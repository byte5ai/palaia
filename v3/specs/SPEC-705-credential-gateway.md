---
id: SPEC-705
title: Credential gateway — agents call APIs with centrally kept credentials they never see
phase: 7
depends_on: [SPEC-302, SPEC-203, SPEC-205, SPEC-604, SPEC-703, SPEC-704]
model: opus-5
effort: high
status: ready
---

# SPEC-705: Credential gateway

## Goal
Owner, 2026-12-10: "Ich habe so oft das Problem, dass Agents
ssh-Zugangsdaten oder API-Zugriffsdaten von mir wollen, die ich schon so
oft gegeben habe. Da diese natürlich nicht lokal in einer .env oder .md
Datei liegen dürfen, ergibt sich hier ein Problem." And: "Hier geht es
eben nicht um MCP-Konnektoren, sondern API-Call mit zentralem
Zugangsdaten-Handling."

A user enters an API credential once, in the palaia dashboard. From then
on every agent they allow (in any connected AI app, in scripts on any of
their machines, and palaia agents on the palaia server) can call that API.
No agent, script, file or chat ever holds the credential itself: palaia
puts it into each request on the way out. Rotating a key is one change in
the dashboard, effective everywhere at once.

A provider's MCP connector and its API are different offers with
different accounts and credentials; this SPEC is only about API calls.

## Principle (binding)
**Use, never reveal.** A credential value leaves the hub only inside a
request to a host it is bound to. No tool result, REST response, log line,
journal entry, event, backup listing or error message contains it. What an
agent or a machine holds is a palaia identity that is useless outside
palaia and revocable at once.

## Terms
| Term | Meaning |
|---|---|
| **Credential** | A named entry: one or more secret values plus how and where they are used |
| **Binding** | The hosts (HTTPS only, exact names) and optional path prefixes a credential may be sent to, and the form it takes there |
| **Rule** | A limit on method and path for one credential: allowed, blocked, or allowed up to N per day |
| **Grant** | Who may use a credential: named devices, AI-app connections (profiles), palaia agents (SPEC-704) |
| **Device** | A machine that runs scripts or command-line tools for the user, signed in to palaia once |
| **Placeholder** | A fixed, non-secret stand-in value a program sees instead of the credential, e.g. `palaia:higgsfield-api` |

## The credential
Stored in the existing secret store (SPEC-302: Fernet-encrypted values,
write-only, names-only listing), in a table of its own beside the ordinary
secrets, so no secret name is taken from SPEC-302 and no existing secret can
become a credential's value. New per credential:

- `name`, `purpose` (shown to agents so they pick the right one)
- `values`: one or more fields (e.g. key ID and secret)
- `binding`: hosts, optional path prefixes, and the **form**: a header
  template (`Authorization: Key {key_id}:{secret}`), a bearer token, a
  custom header, or a query parameter
- `env`: names of environment variables that programs read the credential
  from (e.g. `HF_KEY`, `HF_CREDENTIALS`), each filled with the
  placeholder; the placeholder's shape follows the service's own format so
  SDKs accept it (Higgsfield SDKs split `id:secret` at the colon)
- `rules`, `grants`, `paused` (a paused credential refuses every request)

**Entry only in the dashboard.** The value is typed into a form and never
shown again; replacing it is the only edit. Over MCP an agent can create
the entry's shape (name, binding, env, rules) and gets back a dashboard
link where the person types the value; no MCP tool accepts or returns a
credential value. Presets fill binding and env for common forms (bearer,
custom header, a key in a URL query parameter for services that take it
only there) and for known services; the Higgsfield API is the first
preset, because it is the reference case of this SPEC. The header or
query parameter name of the custom forms is set when the credential is
created (dashboard, REST or MCP) and can be changed in the dashboard.

## The gateway (hub)
One component in the hub, built in the hub's own stack (Python, ADR-004)
and used by all three ways in below. OneCLI (Apache-2.0), which uses the
same placeholder-and-proxy pattern, is prior art only: no code from it and
no runtime dependency on it.

1. Identify the caller (device key, AI-app token, agent run token) and
   check the grant.
2. Match host and path against the credential's binding; anything else is
   refused, never forwarded with a credential. Paths are compared, ruled on
   and sent in one spelling (RFC 3986 §6.2.2: escaped unreserved characters
   decoded, other escapes in upper-case hex).
3. Apply the rules; a daily limit counts per credential and rule.
4. Remove any incoming value of the credential's header, insert the real
   one, send the request, stream the response back.
5. Never follow a redirect with the credential: a redirect is returned to
   the caller as it is.
6. Mask the credential's values (however short, with any percent-escape
   of them, and their base64 forms) if a response echoes them; drop a
   header whose name carries one, and refuse an answer in an encoding the
   hub cannot undo. Hop-by-hop headers, and every header a `Connection`
   header names, stay behind in both directions.
7. Journal every use (time, credential, caller, method, host, path,
   status, size; never bodies or headers) and publish
   `credential.used` / `credential.refused` on the event bus (SPEC-201),
   so automations can notify on refusals or unusual volume.

Request and response bodies are streamed, with a size limit per
credential (default 100 MB). A response known to be over it is refused
before its headers; one that passes it unannounced, or breaks off, reaches
the caller as a broken stream, never a clean end. The gateway's HTTP client
keeps no cookies between requests. Hosts without a credential never pass
through the gateway at all (see the local helper), so large up- and
downloads to storage hosts go directly.

## Three ways in

### 1. AI apps without a shell (MCP)
For claude.ai, ChatGPT, mobile apps and any client that cannot run
programs: two tools on the profiles the owner chooses.
- `credentials_list`: name, purpose, hosts, env names; never values.
- `api_request(credential, method, url, headers?, body?)`: the gateway
  call above; returns status, chosen headers and body (text or base64,
  size-capped).
When a credential is missing, `api_request` answers with the dashboard
link to create it.

### 2. Programs on a device: `palaia run`
`palaia run -- <command>` starts the command with:
- `HTTPS_PROXY` / `https_proxy` pointing at a local helper on loopback
- the trust bundle: `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`,
  `CURL_CA_BUNDLE` (system CAs plus the helper's CA) and
  `NODE_EXTRA_CA_CERTS` (the helper's CA)
- `NODE_USE_ENV_PROXY=1`, because Node's built-in `fetch` otherwise
  ignores the proxy (measured, see Verification)
- the placeholders in the `env` names of every credential granted to this
  device

The **local helper** (part of the `palaia` command, runs only while the
command runs):
- passes connections to hosts without a credential straight through,
  untouched (a plain tunnel; no interception);
- for hosts with a credential, terminates TLS with its own CA and sends
  the request over HTTPS to the hub's gateway endpoint, authenticated with
  the device key; the hub inserts the credential;
- its CA is created per device, carries X.509 name constraints limited to
  exactly the bound hosts (each host permitted, every name below it
  excluded; hosts where one is below the other get separate CAs), is
  renewed when bindings change, and is trusted only by processes started
  through `palaia run`, never system-wide.

If a program ignores the proxy, it sends only the placeholder to the
provider and fails; the credential is never on the device, so nothing
leaks.

### 3. palaia agents on the palaia server (SPEC-704)
A run uses the same gateway with its short-lived run token; its grants
are part of the agent's definition. This is the "network access only
through the tools it was given" of SPEC-704's safety rules.

## Devices
- **Add a device** (dashboard): shows one line to paste into the
  device's terminal. It needs nothing else on the device (no language
  runtime to install first), installs the `palaia` command and signs the
  device in: with a browser sign-in where the device has a browser, otherwise
  with a one-time code shown in the terminal and confirmed in the
  dashboard (the code expires after 10 minutes and works once).
- The resulting **device key** is the only palaia secret on the device. It
  is kept in the OS keychain where one exists (macOS Keychain, Windows
  Credential Manager, Secret Service on a Linux desktop), otherwise in a
  file readable only by the user (`0600`, like an SSH key; on Windows a
  DACL that lets only the user in, since mode bits do not keep others out
  there).
- A device key can use the gateway with that device's grants, nothing
  else: no memory, no tools, no admin. The dashboard lists devices with
  last use; revoking one is immediate.
- The gateway endpoint for devices, `/gateway`, is reachable wherever
  `/mcp` is (SPEC-205): on the LAN or tailnet in Locked mode, and through
  the cloud entry in Cloud and Open mode, so a device outside the user's
  network (a laptop on the road, a rented server) can use its credentials.
  The cloud entry gets this one more route; no new port, listener or
  tunnel. Its body limit there follows the credential's size limit, not
  the cloud entry's 16 MB for `/mcp`. Requests to it without a valid
  device key are refused before any matching; repeated failures are
  throttled like failed sign-ins (SPEC-205 rate limit, which counts
  failures only).

## Safety (binding)
1. No credential value in any tool result, response, log, journal, event
   or error (tests scan all of them with a canary credential).
2. A credential reaches only its bound hosts over HTTPS; no redirect is
   followed with it; incoming copies of its header are removed.
   Unless the owner allowed the credential on the private network, the
   hub resolves a bound name itself, refuses it when any address is not
   globally routable, and connects to exactly the address it checked
   (issue #933). Behind an outbound proxy from the hub's environment
   (`HTTPS_PROXY`) the same holds (issue #1045): the hub asks for the
   proxy's `CONNECT` tunnel to the checked address, never to the name,
   and TLS still runs end to end with the name. A proxy that refuses a
   bare address fails the request; the credential is not sent by name
   instead. A credential allowed on the private network asks for its
   tunnel by name. Only `http://` and `https://` proxies carry credentials;
   another kind fails the request, not the hub.
3. Prompt injection cannot extract a credential; it can only use one
   within its grants and rules. The docs page says so in plain words, and
   rules plus the journal are the answer to it.
4. Grants are explicit: a new credential is granted to nobody until the
   owner picks devices, AI apps or agents.
5. A backup archive holds the secret store and its key (SPEC-604), so
   once credentials exist every archive is encrypted with the owner's
   backup password (next section). A copied archive without that password
   grants nothing.
6. **These features need dashboard sign-in.** Managing credentials
   (create, value, where it may go, grants, rules, pause, delete, the
   list and journal), confirming, denying or signing out a device, and
   setting, changing or replacing the backup password need a signed-in
   owner in every mode — also in Locked mode, where the rest of the
   dashboard trusts the private network, and while no owner account
   exists yet (the first-start window, in which the dashboard's sign-in
   gate lets every caller through so the setup wizard stays reachable).
   Without one the hub refuses those requests (403), and the dashboard
   explains why and offers to turn sign-in on, or to create the owner
   account first, like SPEC-604's backup download. The one other caller
   is the admin tool that prepares a credential's shape, whose connection
   holds `hub:admin`.
7. **The MCP tools call only for a verified connection.** They act as the
   AI-app connection (profile) they are mounted on, so they are mounted
   only on a profile that checks access tokens (a token is valid for one
   profile only), and each call needs a verified token. A profile anyone
   can reach without a token gets no credential tools and cannot be
   granted a credential.
8. **Grants follow who they name.** Deleting an AI-app connection removes
   its grants (a connection created later under the same path starts with
   none); signing a device out removes its grants. A grant the dashboard
   still sends for a device that has signed out is dropped, not an error.
9. **Errors never repeat what was sent.** A request to these routes that
   does not have the expected form is refused naming only the field, never
   the value or a field name the caller made up.

## Backup encryption (extends SPEC-604)
palaia writes archives without a person present (scheduled backups to a
backup target, issues #297 and #438), so it must encrypt without knowing
the password:
- **Set once, in the dashboard.** The owner chooses a backup password
  (typed twice; the page says plainly that a lost password makes every
  archive written under it unrecoverable). palaia then creates a key pair,
  keeps the public key, keeps the private key only encrypted with that
  password, and forgets the password.
- **When.** The first credential cannot be saved until a backup password
  is set. The owner may set one earlier; from then on every archive is
  encrypted: the dashboard download, scheduled runs of every backup
  target, `palaia backup` on the command line, and `palaia_backup_run`.
  A hub with neither credentials nor a backup password keeps SPEC-604's
  plain archive, unchanged. Whether an archive must be encrypted is also
  read from the credential store itself: with a credential stored and the
  key file gone, every archive is refused until a password is set again.
  Setting the first password waits for a plain archive being written to
  finish, so no plain archive holds anything written after it.
- **Format.** The open age format (age-encryption.org/v1): the archive is
  encrypted to the public key, and the password-encrypted private key
  travels with every archive. Restoring needs only the archive and the
  password, with palaia's own restore command or the standard `age` tool
  (it accepts a password-encrypted key file with `-i`; checked against
  the age README, 2026-12-12). No palaia server is needed to decrypt.
- **Change.** Changing the password asks for the old one and re-encrypts
  the private key; archives written earlier keep needing the old
  password, and the page says so. A forgotten password can only be
  replaced by a new key pair, which protects new archives only.
- A backup finishes a restore a process end cut off before it decides
  whether and with which key it encrypts, and checks that key again under
  the lock it reads the hub folder with; a key that changed in between
  refuses the archive.
- The password is never accepted or returned by any MCP tool and never
  logged; MCP can only report whether one is set.

## MCP App question (MASTERPLAN §4 rule 8)
Entering a credential is never an MCP App surface (security-sensitive).
A usage view (which credential was used by whom, refusals) could be one;
not in this SPEC.

## Verification already done (2026-12-11)
Design check for way 2, in an isolated container, with an intercepting
proxy standing in for helper plus gateway, the provider host pinned to an
unreachable address and a canned response:
- With only the environment variables listed under way 2, all five
  clients sent their request through the proxy over intercepted TLS,
  carrying the placeholder, and accepted the response: Python
  `higgsfield-client` 0.2.0 (httpx 0.28.1), Python `requests` 2.34.2, Node
  `@higgsfield/client` 0.2.6 (axios 1.22.0), Node 24.11.1 `fetch`, curl
  8.5.0 (OpenSSL).
- Without the CA variables all five refused with certificate errors.
- Without `NODE_USE_ENV_PROXY=1`, Node's `fetch` connected directly and
  bypassed the proxy; axios used the proxy on its own.
Not yet checked: macOS and Windows runtimes (system curl, Python, Node),
Go, Rust and Java programs, Node versions below 24.11.1. These are
acceptance criteria below.

## Deliverables
1. Credential model in the secret store, presets (bearer, custom header,
   Higgsfield API), dashboard screens: credentials, devices, journal.
2. Gateway in the hub: matching, rules, insertion, redirect and echo
   handling, streaming, journal, events; the `/gateway` route on the cloud
   entry (`deploy/nginx.conf.template` and the hub's own
   `CLOUD_ENTRY_PREFIXES`, kept identical as before), the exposure
   self-test and `docs/exposure.md` updated.
3. Device sign-in (browser and one-time code), device keys, revocation.
4. The `palaia` command for macOS, Linux and Windows: `palaia run`, the
   local helper and its per-device CA.
5. MCP tools `credentials_list`, `api_request`, and the admin tool that
   creates a credential's shape and returns the dashboard link (SPEC-703
   family).
6. Gateway grants for palaia agents (SPEC-704).
7. Backup encryption: the backup password screen, encrypted archives on
   every backup path, the restore command, `docs/backup-restore.md` and
   its site page (restore with the password, with palaia or with `age`).
8. Threat model update (`docs/security/threat-model.md`): credentials,
   device keys, the helper CA, the gateway endpoint on the cloud entry and
   the backup key pair as assets and boundaries.
9. Docs page "Credentials": what it does, what it cannot prevent, setup
   per AI app and per device, the Higgsfield walkthrough.

## Acceptance criteria
- [ ] e2e: a credential bound to a fake API host; a Python script using
      the official Higgsfield SDK, run with `palaia run` on a device, gets
      the fake API's answer; the fake API saw the real value, the script's
      environment and output only the placeholder
- [ ] the same with Node (SDK and `fetch`) and curl, on Linux, macOS and
      Windows runners; Go and Rust HTTP clients on Linux
- [ ] a request to a host without a credential bypasses the gateway (fake
      storage host sees the device's own connection)
- [ ] canary test: the credential value never appears in any tool result,
      REST response, log, journal, event, error or the helper's files
- [ ] a redirect from the bound host to another host carries no credential
- [ ] rules: a blocked path is refused; the N+1st request of a daily limit
      is refused with a dashboard link; a paused credential refuses all
- [ ] grants: a device, AI app or agent without a grant is refused; a
      revoked device key is refused at once
- [ ] `api_request` works from a connected MCP client; no MCP tool accepts
      or returns a credential value (test over the whole tool catalog)
- [ ] a certificate signed by the helper CA for a host outside its name
      constraints is rejected by the clients (test with a forged leaf)
- [ ] cloud entry: in Cloud mode a device outside the LAN and tailnet
      uses a credential through `/gateway`; in Locked mode the cloud entry
      refuses it; a request without a device key is refused before
      matching; the route lists of nginx and the hub stay identical (test)
- [ ] backup: with a credential saved, every backup path writes an
      encrypted archive; the archive holds no readable secret-store file;
      e2e restore onto a fresh home with the password brings the
      credential back and it works; the wrong password restores nothing;
      the standard `age` tool decrypts the archive with the password
- [ ] backup: no credential can be saved before a backup password is set;
      a hub without credentials and without a password still writes
      SPEC-604's plain archive
- [ ] owner test: one credential used from an AI app, from scripts on two
      different machines and from a palaia agent; key rotated once in the
      dashboard, all three keep working
- [ ] cross-provider security review before merge of the gateway and the
      helper

## Non-goals (this SPEC)
SSH keys and other non-HTTP credentials (own SPEC if wanted); website
logins and passwords for the managed browser; OAuth flows against
third-party APIs (only static keys and tokens here); a system-wide proxy
or system-wide trust of the helper CA; changing `palaia_secret_set`
(SPEC-703), which keeps its current behaviour for upstream credentials.

## Owner decisions (2026-12-12)
1. Devices outside the LAN or tailnet can use credentials: the gateway
   path is added to the cloud entry in Cloud and Open mode (see Devices).
2. The gateway is built in the hub, in its own Python stack (ADR-004);
   OneCLI is prior art only (see The gateway).
3. Once credentials exist, backup archives are encrypted with a password
   the owner chooses (see Backup encryption).
