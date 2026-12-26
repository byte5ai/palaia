# `palaia` on a device

The program people install on their own machines (laptops, servers, CI
runners) to use the credentials kept in their palaia hub without ever
holding them (SPEC-705, "Programs on a device"; language: ADR-009).

```
palaia signin [--hub URL]      sign this device in (browser or one-time code)
palaia signout [--local]       sign out and remove the device key
                               (--local: forget the sign-in here only)
palaia status                  hub, device, granted credentials (never values)
palaia run -- COMMAND [ARG…]   run a command that can use the credentials
palaia agents …                AI apps' rules, instruction files and hooks
palaia version
```

## How `palaia run` works

1. Fetches `GET /gateway/v1/config` with the device key (`X-Palaia-Device`).
2. Loads or creates the device CA in the config folder (`ca.pem`,
   `ca-key.pem` readable only by you, `ca.json`). Its X.509 name
   constraints permit exactly the config's `intercept_hosts`: each host,
   with every name below it excluded (a permitted name alone would also
   permit its subdomains, RFC 5280 §4.2.1.10), and no IP address. Hosts
   where one is below the other (`example.com`, `api.example.com`) cannot
   share one such CA, so they get one each; `ca.pem` and `ca-key.pem` then
   hold several. The CA is replaced when that host set changes or 30 days
   before it expires.
3. Starts the helper on `127.0.0.1` on a random port, for as long as the
   child runs. The proxy URL carries a random per-run password, so other
   users of the machine cannot use it.
   - `CONNECT` to an intercepted host: TLS under a leaf from the device CA,
     HTTP/1.1 only (ALPN), every request sent to `/gateway/v1/forward` with
     `X-Palaia-Target`; hop-by-hop headers and any `X-Palaia-*` header the
     program sent are removed. Redirects come back to the program as they
     are. A refusal (`X-Palaia-Gateway`) also prints one line on stderr.
     An answer the hub ends without a clean end (the service's answer
     broke off) reaches the program broken too: the helper closes the
     connection, so a partial body never looks complete.
   - `CONNECT` to any other host: a plain tunnel, never looked into.
   - `GET /palaia-ca.crl` (and `/palaia-ca-2.crl` … for further CAs; no
     password; public data): an empty revocation list signed by the
     device CA, named in every leaf it signs. Windows' Schannel,
     as curl drives it with a CA file, refuses a leaf whose revocation
     status it cannot learn.
4. Writes the per-run trust files into a fresh temporary folder (removed
   after the run): the system's roots plus the device CA, and the device CA
   alone.
5. Starts the child with exactly these variables set, everything else
   inherited:
   `HTTPS_PROXY`, `https_proxy`, `SSL_CERT_FILE`, `REQUESTS_CA_BUNDLE`,
   `CURL_CA_BUNDLE` (roots + CA), `NODE_EXTRA_CA_CERTS` (CA),
   `NODE_USE_ENV_PROXY=1`, and each granted credential's `env` names with
   their placeholders. On Windows also `CURL_HOME` (next section). A
   credential's `env` name never replaces one of these, a proxy variable
   (`HTTP_PROXY`, `ALL_PROXY`, `NO_PROXY`), `SSL_CERT_DIR`, `PATH` or
   `HOME`, in any case of the name (`run.Reserved`, issue #942): such a
   name is left out with a notice on stderr.

6. Passes `SIGINT`, `SIGTERM`, `SIGHUP`, `SIGQUIT`, `SIGUSR1`, `SIGUSR2` on
   to the child (a Ctrl+C typed at the terminal already reaches it, so it is
   not sent twice); on Windows the console delivers Ctrl+C to both. Exits
   with the child's exit code (`128 + n` when a signal ended it); `125` when
   palaia could not prepare the run, `126`/`127` when the command cannot run
   or does not exist.

`palaia signout` says the device is signed out only when the hub no longer
accepts its key. If the key cannot be read (a locked keychain) or the hub
cannot be told, nothing changes on the device and the error says so; after
removing the device in the dashboard, `palaia signout --local` forgets the
sign-in on the device without the hub (issue #934). Refusal notices on
stderr name method, host and path, never the query (issue #939).

The "system roots" are the file `SSL_CERT_FILE` already names, if set;
otherwise the OS bundle (Linux: the same files Go's `crypto/x509` reads;
macOS: `/etc/ssl/cert.pem`, else the system root keychain; Windows: the
`ROOT` certificate store).

## curl on Windows

Windows' own `curl.exe` uses Schannel, and curl deliberately ignores
`CURL_CA_BUNDLE` and `SSL_CERT_FILE` with Schannel (curl's
`src/tool_operate.c`, `cacertpaths`). It does read `cacert` from its config
file, the same as `--cacert`, and looks for that file in `CURL_HOME` first
(`src/tool_findfile.c`). So on Windows `palaia run` sets `CURL_HOME` to the
per-run folder, whose `.curlrc` names the per-run bundle and then repeats
your own curlrc word for word (found in curl's own order), so your settings
still apply; a `cacert` of your own wins. `.netrc` does not depend on
`CURL_HOME` (`lib/netrc.c`). `curl -q` skips every curlrc, and then the
request fails without anything reaching the service.

## Go programs built with an older Go

Go programs built with Go older than 1.27 use the OS verifier on macOS and
Windows and ignore `SSL_CERT_FILE` (Go 1.27 reads it there too). They fail
without sending the real value.

## Where the device key is kept

The OS keychain where one is usable: the macOS Keychain (through
`/usr/bin/security`, the key never on a command line), Windows Credential
Manager, the Secret Service of a Linux desktop session (only when the
default keyring is unlocked; palaia never pops up an unlock prompt).
Otherwise the file `device-key` in the config folder, readable only by
you: mode `0600`, and on Windows, where mode bits do not keep others out, a
protected DACL for you alone, set when the file is created. The config
folder gets the same (`0700`, or that DACL, which files inside inherit); on
Windows palaia refuses a folder it cannot set it on.
`PALAIA_KEYSTORE=file` or `=keychain` forces one.

## Talking to the hub

Over https as usual, through a proxy from the environment if you have one.
A hub on plain `http://` is accepted only on this machine or in a private
network (LAN, tailnet), and then palaia connects directly: never through a
proxy, and only to an address it checks is private when it connects, so a
name that later points elsewhere does not get the device key in clear text.

Config folder: `PALAIA_DEVICE_DIR`, else the OS's user config folder
(`~/.config/palaia`, `~/Library/Application Support/palaia`,
`%AppData%\palaia`).

## Agent rules and files (`palaia agents`)

SPEC-710: palaia keeps the rules agents must follow, an agent text for the
instruction files, and hooks in one place in the hub. `palaia agents`
brings them to the AI apps on this computer: Claude Code (CLI), Codex,
Gemini CLI and Antigravity. Nothing happens on a computer until
`palaia agents setup` ran there, and palaia installs no background service.

```
palaia agents setup [--app A …] [--hook|--no-hook] [--files|--no-files] [--yes]
palaia agents sync [--dry-run] [--quiet]
palaia agents status
palaia agents diff
palaia agents resolve FILE --take-palaia | --keep-mine
palaia agents approve [HOOK-ID …] [--yes]
palaia agents repo add [FOLDER] [--yes] | repo remove [FOLDER]
palaia agents remove [--app A …]
palaia agents hook briefing --app A | HOOK-ID     (run by the apps)
```

- `setup` finds the apps here (their config folder, or the program on
  `PATH`) and asks per app: rules by a hook at each session start
  (recommended) or inside the app's instruction file, and whether the agent
  text goes into that file; then, for every existing file palaia did not
  create, whether it may add its block there (default no). Without a
  terminal it needs `--yes` with `--hook`/`--no-hook` and
  `--files`/`--no-files`; `--yes` then also allows adding the block to
  existing files. The choices go to `agents.json` in the config folder
  (readable only by you, like `device.json`), then a first sync runs.
  They belong to that sign-in: after the device signs in again or to another
  hub, `sync` stops and asks for `palaia agents remove`, then `setup`; until
  then the hooks do nothing.
- `sync` tells the hub which apps and modes, file slots and registered repos
  (with their git remotes) this computer serves, writes what comes back, and
  reports each file's and hook's state to the hub. The remotes are read
  again each time. It fails when a hook config could not be written.
  `--dry-run` only says
  what would change. Run it by hand or from your own scheduler; the
  session-start hook also syncs when the last sync is older than 10 minutes.
- `status` shows apps, files, hooks and repos from the last sync; `diff`
  fetches palaia's blocks and shows how the files differ.
- `repo add` registers a git repo (default: the current folder), so palaia
  writes its project block into the repo's files; `repo remove` takes it
  out again.
- `remove` takes out palaia's blocks and hook entries, deletes the files and
  folders palaia created (when nothing else is in them), undoes its
  `.git/info/exclude` lines and forgets the choices, approvals and saved
  briefings. Files that existed before are byte for byte as they were.
  `--app` removes only those apps.

Which files palaia writes (a fixed table in the program; the hub sends
content only, never paths):

| App | Instruction file | In a registered repo | Hook config |
|---|---|---|---|
| Claude Code | `$CLAUDE_CONFIG_DIR/CLAUDE.md`, else `~/.claude/CLAUDE.md` | `CLAUDE.local.md` | `…/settings.json` next to it |
| Codex | `$CODEX_HOME/AGENTS.md`, else `~/.codex/AGENTS.md` | `AGENTS.md` | `…/hooks.json` next to it |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` | `~/.gemini/settings.json` |
| Antigravity | `~/.gemini/GEMINI.md` when Gemini CLI is set up too, else `~/.gemini/AGENTS.md` | `AGENTS.md` when Codex is set up, else `GEMINI.md` when Gemini CLI is, else `AGENTS.md` | `~/.gemini/config/hooks.json` |

A file two apps read carries one block for both. `setup` and `status` warn
when a non-empty `AGENTS.override.md` next to Codex's `AGENTS.md` would win.

**The block.** palaia writes only between
`<!-- palaia:begin — managed by palaia (Agent rules). … -->` and
`<!-- palaia:end -->`; the rest of a file is never changed. A new block goes
at the end of an existing file after one blank line; line endings (CRLF),
the file's mode and a link to a dotfiles folder are kept. A file palaia
creates in a repo gets one line in that repo's `.git/info/exclude` (the
shared one for worktrees, where it stays until the last registered worktree
goes), so it never lands in a commit.

**Local edits.** palaia remembers a hash of each block as it wrote it. A
block changed by hand is left as it is and shown as changed here and on the
dashboard; `resolve FILE --take-palaia` writes palaia's version, `--keep-mine`
pauses the file until then. A block you deleted is not added again; broken
or doubled markers leave the file alone ("damaged"). The same holds for
palaia's entries in a hook config; a config that is not valid JSON is never
touched.

**Hooks.** In hook mode each app gets one session-start entry,
`"<palaia>" agents hook briefing --app <app>`: it finds the repo and its
remotes from the session's folder (reading `.git` itself, no `git` needed),
asks the hub for the briefing within 5 seconds and prints it in the app's
format. When the hub cannot be reached it prints the last copy it got for
that app and project, marked with its date, or nothing; it always exits 0.
Which project a folder belongs to is remembered for each working folder with
its remotes; a folder the hub was never asked about gets the copy without a
project.
JSON hook configs are edited in place: palaia's entries are added at the
end and taken out again exactly, the person's entries, their order and
formatting stay.

**Approval.** Your own hooks from the dashboard run as
`"<palaia>" agents hook <id> --app <app> --sha <binding>`, which runs the command approved on this
computer (`sh -c`, Windows `cmd /c`) with the app's stdin, stdout, stderr
and exit code. A new or changed hook (event, matcher, command, timeout or
apps) waits for `palaia agents approve`, which shows all of it; until then
the version approved before keeps running, or nothing. The command is never
fetched at run time, so a changed hub cannot run anything new here. Events
an app does not have are reported as not supported.

Codex runs a hook entry only after the person trusted it in `/hooks`, and
asks again when the entry changes. The briefing entry is the same whatever
changes in rules, texts or hooks (only another path of the palaia program
changes it), so that is once per computer. The entry of one of your own hooks
changes with its binding, a hash over the hook's id, the app, event, matcher,
command and timeout: Codex asks again after each approved change of one of
these. A new name, or another choice of apps, leaves the entry as it is.

**Stop.** "Stop on this computer" on the dashboard removes everything palaia
put here at the next sync, forgets the approvals and saved briefings and
keeps the choices; after "Resume", run `palaia agents sync`, then
`palaia agents approve` for your own hooks.

## Development

```bash
cd v3/device
go test -race ./...                    # unit tests, incl. the built binary against the fake hub
go test -tags e2e -v ./e2e/            # end to end: real clients through `palaia run`
./build-release.sh 3.1.0 /tmp/out      # the six release binaries + checksums
```

The e2e suite needs Python (uv), Node, curl, Go and Rust; pick a subset with
`PALAIA_E2E_CLIENTS=curl,python,node`. It runs against the fake hub in
`e2e/fakehub` (written from the SPEC-705 build contract) or, with
`PALAIA_E2E_HUB=real`, against the hub from this checkout. It builds
`palaia` with the `e2etest` tag (never used for a release): then
`PALAIA_E2E_RESOLVE=host=ip,…` points the helper's own connections for
those names at a test server, so the unbound-host and forged-certificate
tests run on every OS without a hosts file or DNS.

Dependencies: `github.com/godbus/dbus/v5` (BSD-2-Clause, Secret Service) and
`golang.org/x/sys` (BSD-3-Clause; also the Windows DACLs). Everything else
is the standard library.
