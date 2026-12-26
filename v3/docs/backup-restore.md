# palaia Backup & Restore

> **Normative.** Implements [SPEC-604](../specs/SPEC-604-backup-restore.md):
> `GET /api/backup` (`server/src/palaia_hub/backup.py`,
> `server/src/palaia_hub/backup_api.py`), the dashboard's **Download backup**
> button (`web/src/routes/Backups.tsx`, Settings › Backups), and the offline restore path documented here
> — plus the first of issue #297's **backup targets**
> (`server/src/palaia_hub/backup_targets.py`), §5 below, and SPEC-705's
> **backup encryption** (`server/src/palaia_hub/backup_crypto.py`,
> `server/src/palaia_hub/restore.py`), §6 below.
> The user-facing version of this page (no repository-internal terms) is
> [Back up & restore](../site/docs/src/content/docs/backup-restore.md) on
> the docs site.

## 1. What the archive contains, and why

`GET /api/backup` streams a `tar.gz` of the whole hub home — the same
directory every store in this package persists under
(`palaia_hub.config.palaia_home()`, or `PALAIA_HOME` if set):

- `config.yaml`, `vaults.yaml`
- every vault: notes, `.git` history, `meta/vault.md`
- `oauth/oauth.sqlite3`, `oauth/signing-key.pem`
- `secrets.sqlite3` **and** `secrets.key` — the upstream credential store
  and the key it is encrypted under (SPEC-302,
  `server/src/palaia_hub/upstream/secrets.py`). Leaving either one out
  would make a "backup" that cannot restore secrets, which the SPEC states
  plainly is not a backup at all.
- `tokens.yaml`, `hooks.yaml`, `hooks_outbox.sqlite3`,
  `automations.yaml`, `automations_outbox.sqlite3`,
  `notifications.sqlite3`, `stash.db`, `directory.db`, `messenger.db`,
  the marketplace caches, `funnel_stats.json`, `mode_audit.jsonl`
- `credentials.sqlite3`, `targets.yaml`, `agents.yaml`, `agent_rules.json`,
  `setup.json`, `vault-remotes.json` (§5.7), `backup-key.json` (§6) and
  everything else under the home that is not named as left out below

**Excluded on purpose: each vault's `.palaia/index.sqlite3`.** It is
rebuildable state, not a system of record — the notes on disk are the
source of truth. It is left out to keep the archive smaller, and this is
safe *because* the index is already rebuilt from the vault's notes on every
hub start (`VaultIndex.open(build=True)`, the default, called for every
vault in `serve.py`/`cli.py`) — restoring an archive with no index file
puts a vault in exactly the state it is in the first time it is ever
opened, a path already exercised on every boot. Proven by
`server/tests/backup/test_archive.py` (the exclusion itself) and
`server/tests/e2e/test_spec604_backup_restore.py` (the rebuild, end to
end, against a real restored home).

**Also excluded: the downloaded embedding models** (`models/fastembed`,
`models/huggingface`), fetched again on first use, and **the copies of the
network route's proxy password and Tailscale auth key** in the secret store
(`network-proxy-password`, `network-tailscale-auth-key`), which the next
start writes again from the credentials they came from.

**Not included: what add-ons and script steps keep in their Docker
volumes** (an add-on's data volume is `palaia-addon-<key>-data`). They are
outside the hub home. The containers themselves are not included either; the
next start creates them again from the install records (§3, "Add-ons after a
restore").

**Not included: a vault registered at a custom path outside the hub
home.** `VaultRegistry` allows an absolute path anywhere on disk; the
default "create a memory" flow always places one under the home
(`<home>/vaults/<key>`), so this only matters for an operator who chose a
custom location deliberately. Back that vault up separately (it is a plain
git-tracked directory — copy it, or use your own backup tooling on it).

## 2. Consistency claim

There is no cross-store quiesce lock — building one would be new machinery
invented for this feature alone, which the SPEC explicitly asks not to do.
What is actually claimed, and why it holds:

- **Every SQLite database** (found by content — the on-disk magic header,
  not by filename convention, since this repository uses both `.sqlite3`
  and `.db` for the same thing) is captured through SQLite's own online
  backup API (`sqlite3.Connection.backup`) into an in-memory database, then
  serialized. That is correct even while another connection holds the file
  open in WAL mode with committed rows still sitting in `-wal`, unlike a
  raw file copy — see `server/tests/backup/test_archive.py::
  test_a_sqlite_snapshot_includes_wal_resident_data_and_omits_the_wal_file`.
- **Everything else** (`config.yaml`, `vaults.yaml`, notes, the YAML
  stores) is written via `palaia_hub.vault.atomic.atomic_write_bytes` — a
  temp file plus `os.replace` — so a read mid-write can only ever see the
  whole old content or the whole new content.
- **A vault's `.git`** has to agree with itself: every commit a ref names
  must be in the archived object store. The archive takes the repository's
  refs, `HEAD` and other metadata first and its `objects/` last — git
  writes objects before the ref that names them and never changes them
  afterwards, so every object an archived ref can reach is already on disk.
  Objects only disappear through git's maintenance (`git gc`), which git
  serializes with its own `gc.pid` lock; the backup holds that lock while
  it reads the repository, so the vault's automatic gc and the doctor's
  scheduled one skip instead of deleting objects mid-archive (a gc already
  running is waited for, up to two minutes). A commit made during the
  backup is simply not in it. See
  `server/tests/backup/test_git_consistency.py`, which commits and runs
  `git gc` mid-archive and checks the restored repository with
  `git fsck --full`.

**Not claimed:** that the archive is one atomic snapshot *across* stores.
Two stores written to in the same second could land a moment apart in one
archive, and a vault's notes can be a write ahead of its history (the next
write commits the difference). For a single-operator personal hub with no distributed
transaction spanning multiple stores, that gap is not a real exposure —
see `docs/security/threat-model.md` §8, item 9.

## 3. Restore — offline, by design

An encrypted archive (§6) is restored with `palaia restore`, which asks for
the backup password; §6.4 has the commands. What follows is the plain
`tar.gz` of a hub without a backup password (or the `backup.tar.gz` that
`age` decrypts out of an encrypted one).

A dashboard *upload*-restore endpoint is explicitly out of scope for this
pass (SPEC-604 non-goal: "too much risk surface for this pass" — accepting
an arbitrary uploaded archive that gets unpacked over a running hub's own
state is a materially larger attack surface than a download). Restore is a
few manual steps instead:

**stop the hub → unpack the archive into its data volume → start it again.**

Both the one-liner install and the compose file use the same named Docker
volume (`palaia_home` by default) as the hub's home, so the unpack step is
identical either way.

### Unpack the archive into the volume

```bash
# Run once, regardless of which of the two variants below started the hub.
# Replace the filename with the one you actually downloaded.
docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YYYYMMDDTHHMMSSZ.tar.gz -C /data && \
                chown -R 1000:1000 /data"
```

The `chown` hands every file to the container's `palaia` user (uid/gid
1000). Archives written before `3.0.0-rc5` stored the SQLite snapshots as
root-owned; restored as-is, the hub could not open them and never became
ready.

The `rm -rf` clears the volume first (including dotfiles) — omit it only
if you are restoring into a genuinely empty volume (a fresh install), in
which case there is nothing to clear.

### Installer variant (`get.palaia.ai`)

```bash
docker rm -f palaia
# (unpack step above)
curl -fsSL https://get.palaia.ai | sh      # PALAIA_CLOUD=0 for a private hub
```

The installer recreates the container with the flags it chose the first
time (tailnet bind, loopback cloud entry, self-restart) and keeps the
volume. A plain `docker run` would publish port 8420 on every interface and
drop the cloud entry.

### One-liner variant

```bash
docker rm -f palaia          # stop, if it exists
# (unpack step above)
docker run -d --name palaia \
  --network host -e PALAIA_CLOUD_BIND=127.0.0.1 \
  -e PALAIA_INSTALL=docker \
  -v palaia_home:/data -v palaia_addons_control:/run/palaia-addons \
  --restart unless-stopped \
  --security-opt no-new-privileges:true --cap-drop ALL \
  --read-only --tmpfs /tmp --tmpfs /run \
  ghcr.io/byte5ai/palaia:stable
```

The add-on supervisor (`palaia-addons`) is not touched by `docker rm -f palaia`;
it only needs to be running. If you removed it as well, start it again with the
second command from `v3/deploy/README.md`, Quick start.

That is the Linux one-liner (`v3/deploy/README.md`, Quick start); with
Docker Desktop use its `-p 8420:8420` variant instead of the
`--network host` line.

### Compose variant

```bash
cd v3/deploy
docker compose down
# (unpack step above, still pointed at the palaia_home volume this
#  compose file declares)
docker compose up -d
```

On the next start, every store opens exactly as it does on any other
boot — including each vault's search index, which rebuilds itself from the
restored notes. There is no separate "restore mode": a hub that starts
against a home directory built this way behaves identically to one that
grew there naturally.

### Add-ons after a restore

The archive holds the install records (`market_installed.json`), not the
containers or their volumes. When the start finds no container for a record, or
one that was created and never started, it starts the add-on again
(`InstallService._start_again`, issue #1293); one that is merely stopped is
left alone.

- **Exactly what was approved.** The image digest, runtime and settings come
  from the record and must give the fingerprint on record. A record without an
  approved runtime (from before rc16), or one of whose settings is missing or
  changed, starts nothing; today's listing is never asked.
- **Its own data or none.** Without a volume the add-on gets a new, empty one,
  and the dashboard's overview says so until the next restart. A volume that is
  there must carry the id on record; a record that knows no id starts nothing
  on an existing volume.
- **On its network route**, as for every other start of the add-on.
- **Failures** (no internet, no supervisor, a start that fails) are the
  add-on's status under Add-ons › Installed. The start is tried again after a
  minute, then after twice as long each time, at most 15 minutes apart, and
  again at every start of palaia. An unreachable supervisor is asked again at
  the pace of the start check (at most a minute apart).

## 4. Security posture

- `GET /api/backup` is served only to a signed-in owner (issue #317). Where
  the admin session gate (`palaia_hub.admin_session`) is mounted it answers
  401 like every other `/api/*` route; where it is *not* — `mode: locked`
  without a `dashboard.require_sign_in` override, or a hub with no sign-in
  server — the route refuses with 403 and names the two ways out, because
  the archive is key material rather than "the vault" the locked-mode LAN
  posture was written for. `create_app` tells the route which case applies
  (`session_gated`); no opt-in parameter exists to mount it any other way.
- `palaia backup [--out PATH]` writes the identical archive on the
  machine the hub runs on (mode `0600`, via a `.part` file renamed into
  place) — the way to back up a hub whose dashboard has no sign-in. In the
  container, stream it out (its `/tmp` is a tmpfs, which `docker cp` cannot
  read): `docker exec palaia sh -c 'palaia backup --out
  /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm
  /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz`.
- The archive is built and streamed straight into the HTTP response body;
  `server/src/palaia_hub/backup.py` never writes it to a temp file, so
  there is no window where a full copy of a hub's secrets sits in a
  world-readable location server-side.
- `Cache-Control: no-store` is set on the response.
- The **Download backup** card on Settings › Backups carries the warning in
  plain language: *Includes private data and access keys. Anyone with the
  file can use them, so store it like a password.* With a backup password it
  says instead: *Encrypted with your backup password.*

## 5. Backup targets (issue #297)

SPEC-604's floor needs a person at either end: a browser session for the
download, a shell for `palaia backup`. The owner decision on 2026-09-01
is that a hub must also write its archive **itself**, into a destination
named once — starting with a local directory, "which must always work".

### 5.1 The abstraction

`server/src/palaia_hub/backup_targets.py`. A target declares two class-level
facts about what it moves and implements one method that moves it:

| | `carries_full_archive` | `secret_safe` |
|---|---|---|
| `LocalDirectoryTarget` (built) | yes — the whole hub home | yes — a path on the operator's own filesystem, the same place `palaia backup` already writes these bytes |
| user-defined external target (not built) | yes | must be answered by whoever builds it |
| per-vault git push (built, §5.7 — not a `BackupTarget`) | **no** — notes only; no hub secret has ever lived in a vault | n/a |

`BackupTarget.run` refuses, before building a single byte, any target whose
`carries_full_archive` is not matched by `secret_safe`. That is issue #297's
"never pushed to a git remote or any target the operator hasn't explicitly
designated as secret-safe", enforced as an invariant rather than as a
comment — `server/tests/backup/test_targets.py::
test_a_target_that_would_move_the_full_archive_somewhere_unsafe_is_refused`
proves a deliberately misdeclared target class fails on its first call.

### 5.2 The local-directory target

Configured under `backup.targets` in `config.yaml`
(`palaia_hub.config.BackupSettings`):

```yaml
backup:
  targets:
    - type: local_directory
      name: server
      path: /backups
      keep_last: 7
```

- `name` — the handle used by `--target`, by
  `POST /api/backup/targets/{name}/run` and in every `backup.target.*`
  event. Slug-shaped, unique.
- `path` — absolute (the hub runs as a service and in a container, where a
  relative path resolves against an unpredictable cwd). Created on first
  run; `~` is expanded.
- `keep_last` — retention: 7 when the line is left out, `null` to keep
  everything. Only files matching `palaia-backup-*.tar.gz` or
  `palaia-backup-*.zip` are candidates, ordered **by name** (the
  timestamp is fixed-width UTC, so lexicographic order is chronological and
  no mtime a copy rewrote is trusted). Anything else in that directory is
  never touched.

The archive is written through a `.part` sibling renamed into place only
once complete, `chmod 0600` **before** the rename, exactly like
`palaia backup`. A directory inside the hub home is refused: each
archive would contain every archive before it, and none would survive
losing that directory.

### 5.3 Surfaces

| Surface | |
|---|---|
| `GET /api/backup/targets` | the configured destinations (`backup_api.py`), each with `running` and its `last_run` (outcome, trigger, artifact, size, reason), plus `schedule` — `null` when none is configured (issue #438) |
| `POST /api/backup/targets/{name}/run` | writes one now, on a worker thread; 404 unknown, 409 while that target is already being written (by the schedule or an earlier click), 500 with the reason when the destination failed |
| dashboard **Backups** screen (`web/src/routes/Backups.tsx`) | the list above, "Back up now" per folder, and the schedule (issue #438); Home's backup card links to it |
| `palaia backup --target NAME` | the same run on the host (repeatable) |
| `palaia backup --all-targets` | every one, continuing past a failure, exit 1 if any failed |
| `palaia backup --list-targets` | what is configured, the schedule, and each target's last run by the hub (read from the status file, §5.5); writes nothing |

Both REST routes carry the same admin gate as the download itself (issue
#317) and refuse with a 403 naming the CLI on a hub with no sign-in. The
screen is dashboard-only on purpose — no MCP App (MASTERPLAN §4 rule 8,
§5.7): deciding where the full archive goes is security-sensitive
administration.

### 5.4 Events

`backup.target.succeeded` / `backup.target.failed`, origin `backup` — issue
#297's "failures surface as events/notifications, never silently", and
routable by SPEC-307 automations like any other event. See
[`events.md` §3.9](events.md). A publish that itself raises is logged and
never turns a completed backup into a reported failure. The CLI path has no
bus attached (one-shot process): it reports on stdout/stderr and exits
non-zero instead. Runs by the running hub carry a `trigger` —
`manual` (the dashboard) or `schedule` (§5.5).

### 5.5 Scheduling (issue #438)

The interval half of #297's "a simple interval/retention setting" —
retention is each target's `keep_last` above.

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: server
      path: /backups
      keep_last: 7
```

- **Off by default.** Without `interval_hours` a hub writes nothing by
  itself. At least `1` — every run is the full archive. An interval with no
  `targets` is refused at load: it would look scheduled and never write.
- **Inside the hub**, not a second daemon: `palaia_hub.backup_schedule.
  BackupScheduler` is started and stopped with `create_app`'s lifespan,
  like the curator's timer. Each pass runs every target in config order,
  one after another, on a worker thread; a failing target publishes
  `backup.target.failed` and the pass moves on, and anything unexpected is
  logged and the timer waits for the next interval. It never stops the
  timer.
- **Never two writers of one target.** Archive names are stamped to the
  second, so every run by the running hub — scheduled or the dashboard's —
  goes through one `BackupLedger` holding a lock per target. A click on a
  target being written answers 409; a scheduled pass skips a target a click
  is writing. Passes never overlap: the next is scheduled only once the
  current one has finished.
- **The clock survives a restart.** The start of every pass (written
  *before* it runs) and each target's last outcome are kept in
  `backup-status.json` in the hub home — names, times, file names and
  failure reasons, nothing from inside an archive. A starting hub schedules
  its first pass for `last pass + interval`, or, when that has already
  passed or no pass ever ran, 60 s after start so it is not building an
  archive while it reopens its vaults. A damaged status file is treated as
  "never ran", with a warning in the log.
- **Shutdown** cancels the timer first. A run already in its worker thread
  finishes or is cut short by the exit — safe either way, the `.part`
  rename (§5.2) means a killed run never leaves a finished-looking file.

**The CLI is not coordinated with this.** `palaia backup --target`
runs in its own process and takes none of the hub's locks, so a
`cron`/`systemd` wrapper around `--all-targets` (the interim before this
existed) should be removed once `interval_hours` is set — two schedulers
writing into one directory in the same second would share a file name.

### 5.6 Not built

A user-defined external target. Issue #297 names it without saying what it
is, and nobody has asked for one since; a new issue can define it when
someone does. A `config.yaml` naming an unimplemented `type` is refused at
load with a message saying it does not exist yet, rather than validating
into a hub that would never produce that backup.

### 5.7 Pushing a vault to a git repository (issue #438)

Every vault is already a git repository. The owner can have the hub push it
to a repository they own, for example a private GitHub repository: a copy
of the notes, with their history, off this machine.

- **Set up on the dashboard, not in `config.yaml`**: Settings › Backups, card
  **Copy notes to Git**, per vault: the repository's HTTPS address, a branch (default
  `main`), an optional user name and an access token. The token goes into
  the encrypted secret store, in a table of its own that no external
  server, bot or `/api/secrets` call can name, and is never shown again.
  The rest (URL, branch, user name, the token's id, the last push) is kept
  in `vault-remotes.json` in the hub home, `0600`, written in one step, so
  a changed address and a changed token always take effect together (#987).
  Both are inside the full archive like everything else there.
- **Tokens from rc15 and rc16** were kept as the secret `vault-remote.<vault>`.
  At its start the hub moves each one to the token table when nothing else
  names it. One that an external server or a Telegram bot is configured
  with as well is used for neither until the owner says on the Backups
  screen whose it is (#986).
- **Notes only.** Unlike a backup folder, this may go to a third-party host:
  a vault holds no hub secret (§5.1).
- **HTTPS only**, and no credentials in the URL. The image has no SSH
  client, and `http://` would send the token in clear text; both are
  refused when the push is saved.
- **The token never reaches argv, a log or a response.** It is handed to
  the one `git push` through `GIT_CONFIG_*` environment variables as an
  `Authorization` header scoped to the repository's own host; the machine's
  credential helper is switched off for that call; everything git prints is
  scrubbed of the token before it is logged, published or shown.
- **Never forced.** `git push <url> HEAD:refs/heads/<branch>`, no
  `--force`. A branch with commits the vault does not have is left alone
  and the push fails with that reason. Use an empty repository or a branch
  only this vault writes.
- **The vault repository is not reconfigured.** No `git remote` is added, so
  nothing changes for someone who also opens the vault in Obsidian.
- **When:** **Copy now** on Settings › Backups, and on every scheduled pass
  (§5.5) after the folder targets. Scheduling needs at least one folder
  target, because `interval_hours` without `targets` is refused at load.
- **Surfaces:** `GET /api/backup/vault-remotes`,
  `PUT`/`DELETE /api/backup/vault-remotes/{vault}`,
  `POST /api/backup/vault-remotes/{vault}/push` (409 while that vault is
  being pushed, 500 with the reason when the repository refused). Same
  admin gate and 403-without-sign-in as the rest of `/api/backup`; mounted
  only on a hub with a vault registry and a secret store.
- **Events:** `backup.vault_remote.pushed` / `backup.vault_remote.failed`
  ([`events.md` §3.9](events.md)).

`server/src/palaia_hub/vault_remote.py`, `vault_remote_api.py`, tests in
`server/tests/backup/test_vault_remote.py`.

## 6. Backup encryption (SPEC-705)

SPEC-705 §"Backup encryption": once credentials exist, a copied archive must
grant nothing. palaia writes archives without a person present (§5), so it
encrypts without knowing the password.

### 6.1 The key pair

Setting the backup password (dashboard **Settings › Backups › Backup
password**, `PUT /api/backup/password`, or `palaia backup-password` on the
host) makes an age X25519 key pair. `backup-key.json` in the hub home
(`0600`) keeps:

- `recipient` — the public key (`age1…`);
- `key_file` — the private key as a standard age identity file, encrypted
  with the password in age's passphrase format (scrypt), base64;
- `set_at`.

The password itself is never stored. `palaia_hub.backup_crypto.
password_is_set(home)` is true as soon as the file exists; SPEC-705's
credential store refuses the first credential while it is false.

Setting the first password and writing a plain archive exclude each other
through a lock on the hub folder itself (`flock`, so also between the hub
and a `palaia backup` or `palaia backup-password` in another process; it
ends with its holder and leaves no file behind, so a `palaia backup` run as
`root` never locks the hub's own account out):
a plain archive holds a shared lock from the moment it starts reading the
home until its last file is read, and checks under it that no password is
set and no credential stored; setting the first password takes the lock
exclusively. The password is therefore set only after every plain archive
already running is complete (it waits up to 30 seconds, then says a backup
without a password is being written), and nothing written after it, a
credential above all, ever lands in a plain archive. The lock file is empty
and never archived.

| Action | Route | Effect |
|---|---|---|
| set | `PUT /api/backup/password` `{password}` | new key pair; 409 when one is set |
| change | `POST /api/backup/password/change` `{current_password, new_password}` | the same private key, re-encrypted; 400 for a wrong current password. Archives written before carry the old encrypted key and keep needing the old password |
| forgot | `POST /api/backup/password/replace` `{new_password}` | a new key pair; protects new archives only |
| status | `GET /api/backup/password` | `{set, set_at}` — never more |

Passwords: at least 12 characters (the owner password's minimum), at most
1024. Every route sits behind the admin session gate and answers 403 on a
hub without dashboard sign-in, naming `palaia backup-password`. The bodies
are read by hand, so no validation error echoes a password. Each change
publishes `backup.password_set` with `data: {change: "set" | "changed" |
"replaced"}` ([`events.md` §3.9](events.md)).

**MCP never sees the password.** None of these routes has an admin tool;
they are on `ROUTE_EXCEPTIONS` (`admin/catalog.py`) with the reason, and the
parity test keeps it so. `palaia_status` reports `backup_password_set`
(a boolean) and `palaia_backup_list` the targets listing's `password_set`.

### 6.2 The archive

From the moment the key file exists, `palaia_hub.backup.ArchivePlan` makes
every path — `GET /api/backup`, every backup target (dashboard click,
schedule, `palaia_backup_run`), `palaia backup` — write the encrypted
archive instead of the plain one: `palaia-backup-<UTC stamp>.zip`,
`application/zip`, stored (not compressed), with

| member | what |
|---|---|
| `README.txt` | how to restore, in plain words |
| `key.age` | the password-encrypted private key (a passphrase-protected age identity file) |
| `backup.tar.gz.age` | §1's `tar.gz`, encrypted to the public key (age-encryption.org/v1, one X25519 recipient) |

Zip and not tar on the outside because the archive streams: a tar header
states its member's size before the data, a zip member written to a stream
carries it after (a data descriptor, zip64 for large archives). The
`tar.gz` is encrypted as it is built, on one more worker thread behind the
same bounded queue as §1, so nothing is buffered whole and nothing touches
disk. A key file that exists but cannot be read makes every path refuse
with a message; it never falls back to a plain archive. Neither does a key
file that is gone while the hub stores credentials: whether an archive
must be encrypted is read from the credential store too
(`backup_crypto.credentials_stored`: a shape in `credentials.sqlite3` or a
value in the secret store; an unreadable file counts as one), and every
path refuses until the password is set again (archives written before keep
needing the old one). A folder an earlier restore kept in the home
(`.palaia-restore-*`, such as the `.palaia-restore-old-*` folder in which
rc16 kept the files from before a failed restore, and one such folder
inside another) is a whole hub home from before that restore, maybe one
that had a password, and is held to a stricter rule: a secret store
(`secrets.sqlite3`, whatever it holds, a Telegram bot token too), its key
(`secrets.key`), a backup key (`backup-key.json`) or a credential there
makes the archive need a password. The archive holds the whole home, that
folder included, so without a password every path refuses and names the
folder (`backup_check.credential_holders`). The last check right before a
member goes into a plain archive covers those folders as well: such a file
that appeared there meanwhile, or a credential stored in a store's
snapshot, stops the archive.

A hub without a backup password writes §1's plain `tar.gz`, unchanged.
Retention (§5.2) counts both `palaia-backup-*.tar.gz` and
`palaia-backup-*.zip`, ordered by the timestamp in the name.

### 6.3 Library

[pyrage](https://github.com/woodruffw/pyrage) 1.4 (MIT): Python bindings to
rage, the Rust implementation of age. It does key generation, X25519 and
passphrase encryption and decryption, and streams (`encrypt_io` /
`decrypt_io`). palaia has no cryptography of its own here. Chosen because
it writes standard age files (checked: the `age` 1.3.2 command decrypts
them, `server/tests/backup/test_encrypted_backups.py`), is MIT licensed,
maintained (1.4.0, 2026-08), and ships wheels for every platform the hub
image is built for (manylinux x86_64 and aarch64). The pure-Python `age`
package on PyPI was last released in 2023.

### 6.4 Restore

```bash
docker run --rm -it -v palaia_home:/data -v "$PWD":/backup \
  --entrypoint palaia ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YYYYMMDDTHHMMSSZ.zip --into /data --replace
```

A fresh start's backup (`PALAIA_FRESH=1`) lies in `/var/backups/palaia/`,
which only root can read; `restore` runs as palaia's user (uid 1000), so
copy it out for that user first and run the command above from there
(#952; `server/tests/deploy/test_get_palaia_sh.py` runs the user guide's
own commands for this):

```bash
sudo install -o 1000 -g 1000 -m 600 /var/backups/palaia/palaia-backup-YYYYMMDDTHHMMSSZ.zip /tmp/
cd /tmp
```

`palaia restore ARCHIVE --into DIR [--replace] [--password-stdin]` takes
both kinds of archive. For an encrypted one it decrypts `key.age` with the
password first: a wrong password exits 1 and leaves `DIR` untouched.
`DIR` must be empty unless `--replace` is given. The archive is decrypted,
authenticated and unpacked completely into a new private (`0700`) folder
`DIR/.palaia-restore-…` first, with tar's `data` filter (no absolute paths,
nothing outside it, no device files), and read to its very end, so age's
authentication of the last chunk and gzip's checksum are checked too. Only
then are `DIR`'s old contents moved aside, the restored ones moved in, and
the old ones deleted; a move that fails is undone. A damaged or changed
archive, a full disk or a wrong password therefore leaves `DIR` exactly as
it was, with `--replace` too. The private folder sits inside `DIR`, not
next to it, because `DIR` is often a mounted volume (`/data` above) and a
move between file systems would be a copy; the restore needs room for a
second copy of the hub until it is done. Files belong to the user running
the command — `palaia` (uid 1000) in the image, so no `chown` is needed.

A restore that is cut off (the container is killed, the server loses
power) never leaves `DIR` a mix of old and restored files. Before the
first move, everything unpacked is synced to disk and a journal
`DIR/.palaia-restore.json` is written. The next `palaia restore` into
`DIR`, or the next start of palaia on it, finishes the moves the journal
names. A restore cut off before its journal changed nothing in `DIR`, and
its private folder is removed then.

One restore runs into `DIR` at a time: it holds a lock on `DIR` itself
from before it looks for a cut-off run until its files are moved in. The
lock ends with the process that holds it and leaves no file behind, so a
restore cut off as `root` never keeps palaia from starting under its own
account. A second `palaia restore`, or a
start of palaia on `DIR`, while it runs stops with a message instead of
taking the running restore for a cut-off one. A backup of `DIR` holds the
same lock shared while it reads `DIR`: a restore started meanwhile stops
with a message, a backup started while a restore runs stops too, and a
backup finishes a cut-off restore before it reads anything, so no archive
holds a restore's journal or its private folders. A restore never moves a
journal an archive holds into `DIR`. Earlier builds locked a file
`DIR/.palaia-restore.lock` instead; while a restore of such a build holds
it (an upgrade in the middle of a restore), the start, a restore and a
backup stop with a message too. A folder an earlier restore
left that both the backup and `DIR` hold under one name is kept twice: the
one from the backup gets a new name ending in a short random suffix.

Without palaia, the standard `age` command:

```bash
unzip palaia-backup-YYYYMMDDTHHMMSSZ.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age   # asks for the backup password
```

age decrypts a passphrase-protected identity file given to `-i` after
asking for its passphrase on the terminal (age README, "Passphrase-protected
identity files"). `backup.tar.gz` then restores as in §3.

## 7. Verifying this yourself

```bash
cd v3
uv run pytest server/tests/backup -q
uv run pytest server/tests/e2e/test_spec604_backup_restore.py -q
uv run pytest server/tests/security/test_threat_model_coverage.py -q
```
