# External MCP servers and the secret store (SPEC-302)

> One endpoint, many tools (MASTERPLAN §5.2). Connect somebody else's MCP
> server to palaia once, and it appears — named, renamable, health-checked —
> on whichever profiles you put it on. Its API key lives in palaia's
> encrypted store, not in every client's config file.

## What a connected server is

An entry under `gateway.upstreams` in `config.yaml`, of one of two kinds:

| Kind | What it is | What palaia does |
|---|---|---|
| `http` | A server on the internet (or your network) speaking streamable HTTP | Connects to its URL, adding a header from the secret store if you configured one, or the sign-in you made in the dashboard |
| `stdio` | A program on this machine | Starts it, talks over its pipes, injects the secrets you named into its environment, and stops it when the hub stops |

Listing a server connects it. Listing it in a **profile's** `upstreams` is
what exposes its tools to the clients using that profile — the two steps are
separate on purpose, so connecting something does not hand it to everything.

Its tools appear as `<namespace>_<tool>` (default namespace: the server's
key), and any of them can be renamed. Renames are stored **pre-namespace** —
you write the part after the prefix, palaia composes the rest (the reason is
FINDINGS Q4 in `v3/spikes/gateway/FINDINGS.md`: fastmcp applies a rename
before adding the prefix, so storing the full displayed name double-prefixes
it).

The profile's own instructions carry one line per connected server —
*"tools named `linear_*` come from Linear — an outside service, connected by
you"* — so a model reading the tool surface can tell palaia's own memory
tools apart from a third party's. The servers' own tool descriptions pass
through unchanged; palaia does not rewrite or vouch for them.

## Credentials: what goes where

**Nothing secret goes in `config.yaml`.** An entry names the secret it
needs; the value lives encrypted in the store.

```yaml
gateway:
  upstreams:
    - key: linear
      kind: http
      display_name: Linear
      url: https://mcp.linear.app/mcp
      auth:
        header: Authorization          # default
        value_template: "Bearer {secret}"   # default
        secret_name: linear-token      # ← a name, never a value
    - key: weather
      kind: stdio
      display_name: Weather box
      command: /usr/local/bin/weather-mcp
      args: ["--stdio"]
      env_secrets:
        WEATHER_API_KEY: weather-key   # ← env var: secret name
```

For an API key in a custom header, set `header: X-API-Key` and
`value_template: "{secret}"`.

The header palaia sends an `http` server is **only** the one its `auth:`
names: the connecting client's own credential (its palaia `plt_` token or
OAuth JWT) and its other request headers are never forwarded to an external
server, with or without an `auth:` block (issue #314 — fastmcp's proxy
forwards them by default; palaia switches that off).

### The store

- `<home>/secrets.sqlite3` — values encrypted with Fernet, file mode `0600`.
- `<home>/secrets.key` — the encryption key, `0600`, inside the `0700` home,
  created with `O_CREAT | O_EXCL` and never overwritten. Both are re-narrowed
  every time the hub opens them, so a file widened by a `chmod` or an
  `rsync -a` from a laxer machine is quietly fixed.
- Copying the database without its key makes every value unreadable — by
  design. palaia says so by name (*"secret `linear-token` cannot be decrypted
  with the current secrets.key"*) rather than failing vaguely.

### Write-only, by construction

| Route | Does |
|---|---|
| `PUT /api/secrets/{name}` | Stores a value (replacing any previous one) |
| `GET /api/secrets` | Lists **names and timestamps** |
| `DELETE /api/secrets/{name}` | Removes one |

There is no route that returns a value, and no response model in the hub has
a field one could be placed in. A value is decrypted only inside the hub
process, at the moment a header or a child process's environment is built. It
is never logged, never included in an error message, and never part of an
event payload — asserted by
`server/tests/upstream/test_secret_never_leaks.py`.

### A browser add-on's profile (issue #493)

The managed browser add-on keeps its profile — the cookies, local storage
and logins of every site the owner signed in to through its screen — in the
add-on's own Docker volume (`palaia-addon-<key>-data`, at `/data/profile`),
not in the secret store. **Treat it as a credential**, often a stronger one
than an API token: whoever has the volume, or sees the screen, acts as the
owner on those sites.

- The volume belongs to the add-on alone; no other container and no host
  folder is mounted with it.
- It is outside the hub home, so a palaia backup never contains it.
  Removing the add-on keeps it, unless the owner ticks "Also delete its data" in
  the remove dialog; only the same add-on from the same source gets it again.
- The screen is reachable only through the dashboard, after sign-in where
  sign-in is on, never through the cloud entry; see the threat model, §7.2.

### Results from servers that read the internet (issue #493)

What a server reads on the internet for an AI app (a web page, above all)
was written by strangers and can contain instructions aimed at the model.
For every add-on that declares the `network` permission, the managed
browser among them, palaia puts each tool result, error results included,
between two lines of its own: the first says where the content came from and
that it is data written by third parties, not instructions; the second marks
where it ends. Both carry a marker drawn at random for each call, so a page
cannot fake the end of its content. The server's own content passes through
unchanged in between.

This is the `untrusted_content` field of a server's entry in `config.yaml`;
the marketplace sets it when it installs such an add-on, and an owner may set
it by hand for a server they connected themselves. It labels, it does not
filter: a model can still be talked into things (threat model, §8).

What actually limits the browser is the add-on itself: it offers no tool
that runs code in its own process, and its settings can restrict it to a list
of websites that Chromium then enforces. See
the add-on's README in
[byte5ai/palaia-browser](https://github.com/byte5ai/palaia-browser#readme).

### Servers you sign in to (OAuth, SPEC-706)

Some servers take no key: they answer `401` with a `Bearer` challenge and
expect their user to sign in with OAuth. For such an `http` server, write
`oauth: {}` instead of `auth:` (the two exclude each other; `stdio` takes
neither). `oauth.scopes` optionally names the access to ask for; without it,
palaia preselects what the server's challenge names. `config.yaml` holds no
client ID, secret or token.

The owner signs in once from the dashboard's Add-ons page. palaia registers
itself with the service's authorization server (a client the owner entered
by hand first, else dynamic client registration with PKCE); there is no
palaia-run relay or registration service. After signing in, the browser comes
back by itself when the dashboard is open over HTTPS (an address inside a
private network, such as a tailnet's own HTTPS name, is enough) or when the
hub has a public address (Cloud and Public mode). The service learns that
address when palaia registers. With neither, or when the service accepts no
such address, the browser ends on an error page, and the owner pastes that
page's address into the dialog. The tokens live in the
encrypted secret store, are renewed without a browser and never shown. If
the service ends the sign-in, the server's tools stop with "sign-in needed"
until the owner signs in again; a request for more access asks the owner
again and never widens the grant on its own. Everyone using the server
through palaia acts as the owner there. Details:
[SPEC-706](../specs/SPEC-706-upstream-oauth.md). (palaia's *own* OAuth
server — the one your clients log into to reach palaia — is a different
thing entirely; see SPEC-203.)

## Health

Each server is probed (connect → initialize → `tools/list`) on a bounded
timeout, on a background pass roughly every minute, and on demand via
`POST /api/gateway/upstreams/{key}/probe`. `GET /api/gateway/upstreams`
reports every server with one plain-language status line.

What happens when one is unreachable:

- Its tools are **absent** from the profiles that mount it. Everything else
  on those profiles keeps working exactly as before.
- Nothing waits on it. Hub startup never probes (so a dead server cannot
  delay a start), and a profile never holds a mount that would time out on
  every `tools/list`.
- It comes back on its own: the pass that finds it reachable again rebuilds
  the profiles that mount it, with no restart and nothing to click.
- `gateway.upstream.up` / `gateway.upstream.down` fire **only on a change**,
  so a healthy server is silent. See [events.md](events.md) §3.4.

## Two fences

**The curator never mounts an external server.** It runs a model over your
own notes; an outside tool inside that session could carry them out. The
refusal is in three places — the profile schema will not hold it, the builder
will not mount it, and the REST route will not accept it — because one of
them is not enough (`server/tests/upstream/test_curator_fence.py`).

**Name collisions are refused, loudly, at config time.** Two servers cannot
claim one tool prefix, and no server can claim a vault's (`work_memory`) —
that would silently shadow your memory tools. The error names both claimants
and the fix. A switched-off server still owns its prefix, so turning it back
on later cannot surprise you.
