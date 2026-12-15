---
title: Back up & restore
description: One button downloads a copy of your memories and settings. Here's what's in that file, and how to bring it back.
---

## Back up

In the dashboard, **Settings › Backups › Download backup** saves one file
with everything palaia has saved on your behalf: every memory in palaia's
data folder with its history, palaia's settings, your owner account, every
AI app's access key, keys saved for add-ons and connected tools, and your
automations and webhooks.

A memory you created in a folder of its own (the **Folder** option when you
create one) is not in that file. Settings › Backups names each such memory
and its folder; back those folders up yourself.

**Without a backup password, store that file like a password.** It includes
private data and access keys: anyone who has it can read everything in it
and, if they restore it somewhere, use those keys. Keep it in a password
manager or an encrypted drive, never in a plain, shared, or public place,
and never send it casually over email or chat. With a backup password (next
section) the file is encrypted, and a copy is useless without the password.

You need to be signed in to the dashboard to download one. If the dashboard
doesn't ask anyone to sign in (the default when palaia only runs on your own
network), Settings › Backups offers **Turn on dashboard sign-in** instead,
and shows how to write the same file on the server: `palaia backup` on
a plain install, or for the Docker install

```sh
docker exec palaia sh -c 'palaia backup --out /tmp/palaia-backup.tar.gz >&2 && cat /tmp/palaia-backup.tar.gz && rm /tmp/palaia-backup.tar.gz' > palaia-backup.tar.gz
```

With a backup password set, the file is a `.zip`: use
`palaia-backup.zip` in place of `palaia-backup.tar.gz` in all four places.

The file comes out through the command's output because the container's
`/tmp` lives in memory, where `docker cp` cannot read it.

Two things are deliberately left out to keep the file smaller. The part that
makes searching fast isn't a record of anything — it's rebuilt
automatically from your actual notes the moment a restored install starts
up. The small model palaia downloads to find notes by meaning (about
90 MB) is downloaded again the first time a restored install needs it.
Leaving them out costs you nothing.

<!-- screenshot: Settings › Backups with the Download backup button and its
     security note visible -->

## Encrypt your backups with a password

In **Settings › Backups › Backup password**, choose a password and type it
twice. From then on every backup is encrypted with it: the download, the
backups palaia writes into folders by itself, and `palaia backup` on the
server. A copy of such a file is useless to anyone without the password.

- **If you lose the password, its backups are lost.** Nobody can open them
  without it, palaia included. Keep it in your password manager.
- **palaia does not keep the password.** It keeps a key that only the
  password unlocks, which is why it can write encrypted backups at night
  without you. Every backup carries that locked key inside it, so the file
  and the password are all you need to restore, on any machine.
- **Change password** asks for the current one. Backups made before the
  change still need the old password.
- **I forgot it** sets a new password with a new key. It protects new
  backups only; the ones made before still need the old password.
- palaia asks for a backup password before it keeps keys for other
  services, because those keys are in every backup.

On a server whose dashboard has no sign-in, `palaia backup-password` sets it
in the terminal (`--change` to change it, `--forgot` to replace a lost one;
in Docker put `docker exec -it palaia` in front).

An encrypted backup is a `.zip` file with three files in it: `key.age` (the
locked key), `backup.tar.gz.age` (your data) and a `README.txt` that
explains how to open it. Without a backup password, nothing changes: the
backup is the same `.tar.gz` as before.

## Have palaia write the file for you

Downloading needs a browser and you. You can instead name a folder once and
have palaia write the very same file there itself — an external drive, or a
folder on your network storage that the machine running palaia can reach.
Nothing goes through your browser, so the size of the file stops mattering.

Add it to `config.yaml` on the machine palaia runs on:

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

`name` is how you'll refer to that folder; `path` has to be the full path,
and the folder is created if it isn't there. `keep_last` deletes palaia's
own older files in that folder once there are more than that many — files
palaia didn't write are never touched. Write `keep_last: null` to keep
every one of them.

Restart palaia. The dashboard's **Settings › Backups** page now lists that folder, when palaia last
backed up into it and whether that worked, with a **Back up now** button
next to it. The file goes straight from palaia into the folder, never
through your browser. Only you can read it, from its first byte on, and
it is fully on the disk before `keep_last` deletes an older one, so a
power cut right after a backup never leaves you without one.

On the machine palaia runs on, the same thing from the command line:

```bash
palaia backup --target nas     # one folder
palaia backup --all-targets    # every folder you've configured
palaia backup --list-targets   # which ones are configured, and how the last backup went
```

Running in Docker, put `docker exec palaia` in front, e.g.
`docker exec palaia palaia backup --target nas`.

### Back up on a schedule

To have palaia back up by itself, add how many hours apart, in the same
`backup` section:

```yaml
backup:
  interval_hours: 24
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

After a restart, palaia writes a backup into every folder you've listed
once a day — `24` hours apart; the shortest you can set is `1`. Together
with `keep_last`, that is a rolling week of daily backups that looks after
itself. Settings › Backups shows when the next one is due.

A few things it takes care of for you:

- **Restarts don't reset the clock.** palaia remembers when it last backed
  up. If it was switched off when a backup was due, it writes one about a
  minute after it starts again.
- **One folder that fails doesn't stop the others.** An unplugged drive is
  reported, and the next folder still gets its backup.
- **Never twice at once.** Pressing **Back up now** while a scheduled
  backup is being written into that folder just tells you it's already on
  its way.

If you used to run `palaia backup --all-targets` from your own
scheduler (a `cron` entry or a timer), remove it once `interval_hours` is
set — two schedulers writing into one folder at the same moment can get in
each other's way.

**Without a backup password, the same warning applies, and more so:** that
file can act as your hub.
Only point this at a place you'd be comfortable storing a password — an
encrypted drive, or a share only you can read. A folder inside palaia's own
saved data is refused outright: every backup would contain every earlier
one, and losing that disk would take all of them at once.

If a backup fails — the drive isn't mounted, the share is full — you'll
hear about it rather than find out later: Settings › Backups shows what
went wrong next to that folder, and the command says exactly what went
wrong and exits with an error. Every backup palaia writes by itself or from
the dashboard also raises an event, which you can route to a notification
like any other — including telling a scheduled one apart from one you
started.

<!-- screenshot: Settings › Backups — the configured folders, each with its
     last backup and a "Back up now" action, and the schedule below -->

## Push a memory to a git repository

Every memory keeps its notes with their full history. palaia can push that
into a git repository you own, for example a private repository on GitHub,
so a copy of your notes lives somewhere else too. Only the notes go there:
no keys, no passwords, none of palaia's own settings. That is why this may
go to a hosted service when a full backup should not.

1. Create an **empty** private repository, and an access token that may
   write to it. On GitHub: a fine-grained token for that one repository
   with **Contents: read and write**.
2. On the dashboard, open **Backups**. Under **memories in git**, choose
   **Push to a git repository** next to the memory.
3. Enter the repository's HTTPS address (for example
   `https://github.com/you/notes.git`), a branch (`main` is fine) and the
   token. Leave the user name empty for GitHub; some other hosts want your
   account name with the token.
4. **Push now.**

After that it is pushed whenever you press **Push now**, and with every
scheduled backup if you have set one up (see above).

- **The token is stored encrypted** in palaia's secret store and never shown
  again. To replace it, type a new one; leave the field empty to keep it.
- **HTTPS only.** An `http://` address, an SSH address (`git@…`) or an
  address with a password in it is refused.
- **Nothing is ever overwritten.** If the branch already has commits that
  did not come from this memory, the push stops and says so. Use an empty
  repository, or a branch only this memory writes to.
- **Stop pushing** forgets the address and deletes the token. What was
  already pushed stays in your repository.
- **A token saved with rc15 or rc16** that an outside server or a Telegram
  bot is set up with as well is used for neither until you say whose it is:
  the memory's row under **memories in git** asks, with **It's this copy's**
  and **It's the tool's**.

## Restore

Restoring is a few manual steps rather than a button, on purpose — bringing
back a full download like this is a bigger, less-frequent action than
anything else the dashboard does day to day, and it's safer to walk through
deliberately than to trigger by accident from a web page.

The idea in three steps: **stop palaia, replace its saved data with what's
in your download, start it again.**

### An encrypted backup (`.zip`)

palaia's own `restore` command asks for the backup password, checks it
before it touches anything, and unpacks the backup into palaia's data. Run
these from the folder the file is in:

```bash
docker rm -f palaia

docker run --rm -it \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  --entrypoint palaia \
  ghcr.io/byte5ai/palaia:stable \
  restore /backup/palaia-backup-YOUR-FILE.zip --into /data --replace
```

`--replace` deletes palaia's current data first, and only after the
password was accepted: a wrong password changes nothing. If the restore is
stopped while it replaces the data (killed, or a power cut), the next
restore or the next start of palaia finishes it, so the folder holds either
the old data or the whole backup, never a mix. Then start palaia
again the way you installed it: `curl -fsSL https://get.palaia.ai | sh` for
the installer, the `docker run -d …` command below for the one-line
install, or `docker compose up -d` for the compose file. With the compose
file, stop it with `docker compose down` instead of `docker rm -f palaia`.

**Without palaia**, the free tool [age](https://age-encryption.org) opens
the file on any computer, with the backup password:

```bash
unzip palaia-backup-YOUR-FILE.zip
age -d -i key.age -o backup.tar.gz backup.tar.gz.age
```

age asks for the backup password. `backup.tar.gz` is then a plain backup,
and the steps below restore it, with `backup.tar.gz` as the file's name.

### A backup without a password (`.tar.gz`)

If you installed on a server with `curl -fsSL https://get.palaia.ai | sh`:

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

curl -fsSL https://get.palaia.ai | sh
```

The last line is the installer again: it starts palaia with the same
settings as before and keeps the restored data. If you kept palaia private
during the first install, run it the same way again
(`curl -fsSL https://get.palaia.ai | PALAIA_CLOUD=0 sh`).

Started palaia fresh with `PALAIA_FRESH=1` (see
[Install it](/install/#update-or-start-fresh))? Its backup of the old data
is in `/var/backups/palaia/`, named `palaia-backup-<date>T<time>Z.tar.gz`, and
only root can read it. It restores with the same steps: run them as root
(`sudo -i`) from that folder, with that file's name in place of
`palaia-backup-YOUR-FILE.tar.gz`. With a backup password set it is a `.zip`
instead, encrypted like every other backup, and restores as described under
[An encrypted backup](#an-encrypted-backup-zip), with the password. palaia's
`restore` runs as palaia's own user, which cannot read that folder, so copy
the file out for it first and run those steps from `/tmp`:

```bash
sudo install -o 1000 -g 1000 -m 600 \
  /var/backups/palaia/palaia-backup-YOUR-FILE.zip /tmp/
cd /tmp
```

If you installed with the one-line command from [Install it](/install/):

```bash
docker rm -f palaia

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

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
second command from [Install it](/install/).

That last command is the Linux one. With Docker Desktop (macOS/Windows),
start it again with the Docker Desktop command from [Install it](/install/)
instead — the same, with `-p 8420:8420` in place of the `--network host`
line.

<!-- rc-channel-note -->
> **Release candidate:** until `3.0.0` is final there is no `stable` image yet. Where a
> command or file on this page says `ghcr.io/byte5ai/palaia:stable`, use
> `ghcr.io/byte5ai/palaia:beta` for now.

If you installed with the docker-compose file:

```bash
cd v3/deploy
docker compose down

docker run --rm \
  -v palaia_home:/data \
  -v "$PWD":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

Replace `palaia-backup-YOUR-FILE.tar.gz` with the actual name of the file
you downloaded, and run these from the folder you saved it in. The `chown`
hands the files back to the user palaia runs as (`1000`); without it,
palaia cannot open its databases after a restore from an older backup.

Open the dashboard once it's back up — everything should look exactly the
way it did when you took the backup, including your connected tools.
Setting this up on a brand-new machine works the same way: install palaia
there first (so the empty saved-data location exists), then run the
restore steps against it before connecting anything.

## Not yet supported

Restoring by uploading a file straight from the dashboard isn't available
yet — the offline steps above are the only path back in this release.

A full backup can only go to a folder (a local drive or a mounted share).
Other kinds of destination, such as a cloud storage bucket, are not built.

To restore from a folder palaia wrote to, use the newest
`palaia-backup-*` file in it (`.zip` with a backup password, `.tar.gz`
without) — it is the same kind of file the **Download backup** button hands
you, and the steps above work unchanged.
