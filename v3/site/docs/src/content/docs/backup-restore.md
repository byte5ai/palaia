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

What an add-on saves for itself (for example a portfolio or a watchlist you
keep in it) is not in that file either: it is kept outside palaia's data
folder. It stays on the machine it is on, so on a new machine that add-on
starts empty.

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

Don't back up by archiving palaia's data volume yourself (with `tar`, for
example). Such a copy holds palaia's stored keys and the key that unlocks
them unencrypted, even when a backup password is set; only palaia's own
backup is encrypted with it.

Two things are deliberately left out to keep the file smaller. The part that
makes searching fast isn't a record of anything — it's rebuilt
automatically from your actual notes the moment a restored install starts
up. The small model palaia downloads to find notes by meaning (about
90 MB) is downloaded again the first time a restored install needs it.
Leaving them out costs you nothing.

![The Backups page in Settings with the Download backup button, the note that the file includes access keys, and the backup password below](./images/backup-download.webp)

## Encrypt your backups with a password

In **Settings › Backups › Backup password**, choose a password of at least
12 characters and type it twice. From then on every backup is encrypted with it: the download, the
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
- A folder named `.palaia-restore-old-…` in palaia's data holds the files
  from before a restore that failed in an earlier version. Backups include
  it. If it holds stored secrets or keys (keys for other services, a
  Telegram bot token, the backup key of a password), palaia writes no
  backup until you set a backup password, or move back what you need from
  that folder and delete it.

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

Add it to `config.yaml` in palaia's data folder:

```yaml
backup:
  targets:
    - type: local_directory
      name: nas
      path: /mnt/nas/palaia-backups
      keep_last: 7
```

`name` is how you'll refer to that folder: lowercase letters, digits and
dashes. `path` has to be the full path as palaia sees it (in Docker, the
path inside the container; see below), and the folder is created if it
isn't there. `keep_last` deletes the oldest backup files in that folder
once there are more than that many; without a `keep_last` line, palaia keeps
the newest 7. Every file named
`palaia-backup-….tar.gz` or `palaia-backup-….zip` counts, also one you put
there yourself, so give palaia a folder of its own; other files are never
touched. Write `keep_last: null` to keep every one of them.

**palaia in Docker.** palaia's container sees only its own data, not the
folders of the machine it runs on. Hand it the folder first, as `/backups` inside the container,
and write `path: /backups` in `config.yaml`. palaia runs as user ID `1000`
in its container, so that user must be allowed to write into the folder
(for a local folder, `sudo chown 1000:1000 /mnt/nas/palaia-backups`; for a
network share, the matching option of the share).

- **Compose file**, also a Synology project: add the folder under the
  hub's `volumes:`, then run `docker compose up -d` in the folder with your
  compose file.

  ```yaml
      volumes:
        - palaia_home:/data
        - palaia_addons_control:/run/palaia-addons
        - /mnt/nas/palaia-backups:/backups
  ```

- **The `docker run` commands** from [Install it](/install/): remove the
  hub's container with `docker rm -f palaia` (your data stays in its
  volume), then run its command again with
  `-v /mnt/nas/palaia-backups:/backups` added after
  `-v palaia_home:/data`. Add it again whenever you run that command
  again, after an update too.
- **Installed with the `get.palaia.ai` line, or the Raspberry Pi image**:
  palaia has a folder for this already, `/var/lib/palaia/backups/palaia`
  on the server, which palaia sees as `/backups`. Only palaia's user can
  write into it. Write `path: /backups` in `config.yaml`; there is nothing
  to hand over. The folder stays through every update and every new run of
  the installer. An install made before the folder came gets it with its
  next update.

  That folder is on the same disk as palaia's data: it protects you from
  mistakes, not from losing that disk. To put the files on an external
  drive or a network share instead, mount it at that folder, writable for
  user ID `1000`, and restart palaia: `docker restart palaia`, or
  `sudo systemctl restart palaia` on the Pi. Installed under another name
  with `PALAIA_CONTAINER_NAME`? Then the folder has that name in place of
  the last `palaia`.

  A Pi written from an image of `3.0.0-rc17` or older does not have the
  folder, and its updates do not add it: it comes only with a newer Pi
  image. Until then, run the `docker exec palaia …` command from
  [Back up](#back-up) there, by hand or from a timer, and have it write
  into a folder; it does not delete old files the way `keep_last` does.

`config.yaml` is in palaia's data volume, at `/data/config.yaml`. The
container has no text editor, so copy the file out, edit it, and write it
back:

```bash
docker exec palaia cat /data/config.yaml > config.yaml
# edit config.yaml: add the backup section, with path: /backups
docker exec -i palaia sh -c 'cat > /data/config.yaml' < config.yaml
docker restart palaia
```

Without Docker, `path` is simply the folder on that machine.

Once palaia has restarted, the dashboard's **Settings › Backups** page lists
that folder, when palaia last backed up into it and whether that worked,
with a **Back up now** button next to it. The file goes straight from palaia into the folder, never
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

![Automatic backups with one folder: its last backup, the Back up now button and the next run](./images/backup-folders.webp)

## Copy notes to Git

Every memory keeps its notes with their full history. palaia can copy that
into a Git repository you own, for example a private repository on GitHub,
so a copy of your notes lives somewhere else too. Only the notes go there:
no keys, no passwords, none of palaia's own settings. That is why this may
go to a hosted service when a full backup should not.

This needs the dashboard's sign-in: only a signed-in owner can set it up,
because the access token entered here can write to your repository.

1. Create an **empty** private repository, and an access token that may
   write to it. On GitHub: a fine-grained token for that one repository
   with **Contents: read and write**.
2. In the dashboard, open **Settings › Backups**. On the **Copy notes to
   Git** card, choose **Set up** next to the memory.
3. Enter the repository's HTTPS address (for example
   `https://github.com/you/notes.git`), a branch (`main` is fine) and the
   token. Leave the user name empty for GitHub; some other hosts want your
   account name with the token. **Save.**
4. **Copy now.**

After that the notes are copied whenever you press **Copy now**, and with
every scheduled backup if you have set one up (see above). The copy goes
one way, from palaia to the repository: palaia never takes changes from it.

- **The token is stored encrypted** in palaia's secret store and never shown
  again. To replace it, click the pencil (**Change**) and type a new one;
  leave the field empty to keep it.
- **HTTPS only.** An `http://` address, an SSH address (`git@…`) or an
  address with a password in it is refused.
- **Nothing is ever overwritten.** If the branch already has commits that
  did not come from this memory, the copy stops and says so. Use an empty
  repository, or a branch only this memory writes to.
- **Stop copying** forgets the address and deletes the token. What was
  already copied stays in your repository.
- **A token saved with rc15 or rc16** that an outside server or a Telegram
  bot is set up with as well is used for neither until you say whose it is:
  the memory's row under **Copy notes to Git** asks, with **It's this
  copy's** and **It's the tool's**.

## Restore

Restoring is a few manual steps rather than a button, on purpose — bringing
back a full download like this is a bigger, less-frequent action than
anything else the dashboard does day to day, and it's safer to walk through
deliberately than to trigger by accident from a web page.

The idea in three steps: **stop palaia, replace its saved data with what's
in your download, start it again.**

### Where palaia's data is

The steps below restore into the Docker volume `palaia_home`, the name the
installer and the `docker run` commands use. Compose puts its project name
in front of it: started from `palaia/v3/deploy`, palaia's data is in
`deploy_palaia_home`. Restoring into `palaia_home` there would fill a new,
empty volume, and palaia would start on the old data without any error.
Ask Docker for the real name first, while palaia's container still exists:

```bash
docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}'
```

If it prints nothing, the container is gone already: `docker volume ls`
lists the volumes, and palaia's is the one ending in `palaia_home`. Use
that name wherever a step below says `palaia_home`.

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
restore, the next backup or the next start of palaia finishes it, so the
folder holds either the old data or the whole backup, never a mix. A backup
started while a restore runs stops with a message instead. Then start palaia
again the way you installed it: `curl -fsSL https://get.palaia.ai | sh` for
the installer, the `docker run -d …` command below for the one-line
install, or `docker compose up -d` for the compose file. With the compose
file, stop it with `docker compose down` instead of `docker rm -f palaia`,
and use the name of its data volume in place of `palaia_home` (see
[Where palaia's data is](#where-palaias-data-is)).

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
settings as before and keeps the restored data. It remembers the choices
of your first install, such as keeping palaia private with
`PALAIA_CLOUD=0`, so the plain line is enough.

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

If you installed with the docker-compose file, the first lines look up
the name of its data volume (see
[Where palaia's data is](#where-palaias-data-is)):

```bash
cd palaia/v3/deploy     # the folder with your docker-compose.yml
VOLUME=$(docker inspect palaia --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}')
echo "$VOLUME"          # for example deploy_palaia_home
docker compose down

docker run --rm \
  -v "$VOLUME":/data \
  -v "$HOME/Downloads":/backup \
  alpine sh -c "rm -rf /data/* /data/.[!.]* /data/..?* 2>/dev/null; \
                tar xzf /backup/palaia-backup-YOUR-FILE.tar.gz -C /data && \
                chown -R 1000:1000 /data"

docker compose up -d
```

`"$HOME/Downloads"` is the folder your backup file is in; change it if you
saved it somewhere else. Run these from the folder with your compose file,
so `docker compose` finds it.

Replace `palaia-backup-YOUR-FILE.tar.gz` with the actual name of the file
you downloaded; run the steps for the other installs from the folder you
saved it in. The `chown` hands the files back to the user palaia runs as (`1000`); without it,
palaia cannot open its databases after a restore from an older backup.

Open the dashboard once it's back up — everything should look exactly the
way it did when you took the backup, including your connected tools. The
exception is what add-ons saved for themselves, which is not in a backup
(see [Back up](#back-up)).

Add-ons that run on palaia's server come back by themselves: palaia downloads
each one again and starts it in exactly the version you approved, with the
same settings and on the same network route. The server needs the internet for
that, and it can take a few minutes. Meanwhile **Add-ons › Installed** says
what palaia is doing. If an add-on cannot be downloaded or started, it says
why, and palaia tries again by itself. An add-on palaia cannot start exactly
as you approved it stays off, and the same place says what to do.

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
