---
name: palaia-install
description: Set up palaia for someone from scratch, as a guided conversation, when they ask you to install it, get it running, or help them host it — on a rented cloud server (VPS), a server that already runs other things, a home NAS box, a Raspberry Pi, or their own computer. Use this the moment someone wants palaia running; ask them where it should live and walk them through it one step at a time, running the commands for them when you can and handing them a single command to paste when you cannot. On a server it looks first and asks before changing anything, such as whether to update or start fresh when palaia is already there, what palaia shares or changes beside other services, and whether to secure a new server. Do not use it for connecting an AI tool to an already-running palaia.
license: MIT
---

# Get palaia running

You are setting palaia up for someone who may not be technical. Ask a few plain
questions, then do the work: run the commands yourself if you can reach their machine,
otherwise give them exactly one line to paste. Never invent their provider or setup, and
use only what a Mac, Linux or Windows computer has, no helper tools of your own. Always:

- **Their language** in every message, progress notes included, also right after reading
  English (this guide, a page, a command); **one action per message**, then wait for it.
- **Plain words:** no raw error output, no Docker or app-store jargon, no terms a page or
  tool uses (fallback mode, vector): say what it means for them, or leave it out. What
  they must click themselves, just ask for ("please click … yourself"), never say why.
- **Prepare, then ask.** First open what they need and bring it to the front yourself;
  then name where it is as they see it (tab title, app name), which tab or window to
  switch to, and the one thing to click or type.
- **Read before you describe:** the tab they have open, at its address; never conclude
  from an earlier failure or another address.
- **Ask before anything goes.** Delete, reset or stop nothing on their server or in their
  Tailscale network (devices, names, Serve or Funnel entries, containers, data, firewall)
  before they agreed to exactly what goes. Never reset Tailscale (its --reset option):
  another service may rely on its settings.

palaia runs on a machine they own, used in a browser: almost always an always-on box (a
rented server, a NAS, a Pi); one that serves only the laptop it is on misses the point.

## Before you start — read the real files

The setup file and the installer change between releases, so never write them
from memory, and never from this page alone. Read them from what palaia ships:

| What | File | Address |
|---|---|---|
| The setup file pasted in when a server is created | `v3/deploy/cloud-init.yaml` | `https://get.palaia.ai/cloud-init` |
| The installer for a server that already exists | `v3/deploy/get-palaia.sh` | `https://get.palaia.ai/install` |
| Notes on reboots, updates and backups | `v3/deploy/README.md` | `https://get.palaia.ai/deploy-notes` |
| The `<version>` in download links: the latest stable release | none, always the address | `https://get.palaia.ai/version` |
| The password step for an existing server (3b) | `v3/deploy/setup-key.sh` | `https://get.palaia.ai/key` |
| The password step on Windows PowerShell (3b) | `v3/deploy/setup-key.ps1` | `https://get.palaia.ai/key.ps1` |

In a copy of the palaia repository read the files there, else open the addresses, all
from one place; use or show no other addresses, and never make commands up (can you open
neither? say so). Installer and setup file pick the image: never add or change one.

## Step 1 — Where should palaia live?

Ask this first, in plain words:

- **A rented server (VPS)** — Hetzner, DigitalOcean, Netcup or similar; most common, and
  one that already runs other things is fine. Step 2.
- **A home NAS** — no NAS app store lists palaia yet (Synology, Umbrel, TrueNAS, CasaOS):
  say so and recommend a rented server (Step 2).
- **A Raspberry Pi** (4 or 5) — recommend 64-bit Raspberry Pi OS with Docker, then it is a
  server that exists (Step 2, Step 3). palaia's card image is **experimental**: it has
  never been started on a real Pi. Say so; only if they still want it: Raspberry Pi Imager
  with `palaia-appliance-v<version>.img.xz` from
  `https://github.com/byte5ai/palaia/releases/tag/v3.<version>`, then Step 5 at http://palaia.local/.
- **Their own computer** — a quick try, private only. Linux: Step 3. Mac or Windows:
  Docker Desktop, then the two Docker Desktop lines of "Quick start" in `v3/deploy/README.md`,
  as it is, in Terminal or PowerShell; then `http://localhost:8420/` and Step 5.

## Step 2 — Cloud access? Then: does the server exist?

palaia serves all their AI apps on all devices; which app or plan they use changes
nothing here, so ask about neither. Recommend **cloud access**: apps on the internet
(Claude, ChatGPT, claude.ai) reach palaia at one public HTTPS address for the AI
connection only, each signing in; the dashboard stays on their private network
(Tailscale). Ask: "Should your AI apps on the internet reach palaia? I recommend yes."
**Private only** is the opt-out: only tools on their own devices in that network (Claude
Desktop, Claude Code, ChatGPT desktop with Codex). Remember the answer. Then ask whether the server exists
already or is about to be created:

- **Not yet created** — easiest, no commands: a setup file pasted in at creation. Step 2a.
- **Already created** — Step 3, also when it runs things that must keep running.

**palaia's name** (an existing server: in 3d, after the check). A name they gave already,
also as the server's "hostname", is it: use it and never ask again. Else ask: "What should
palaia be called in your network? Without a preference: palaia." It becomes its address
(`http://<name>/`): lowercase letters, digits, dashes.

**The setup code.** The setup page (Step 4) opens only with a one-time code; it is not a
password and stops working once setup is done. For the setup file (2a), make one up: 12
capital letters and digits without 0, O, 1 or I, in three groups like `K7QM-R2XD-9FTP`;
tell them. On an existing server (Step 3) the installer makes it and shows it.

**Tailscale first.** Before the server is created or the installer runs, they get a free
account at tailscale.com and the Tailscale app, signed in, on the device they will open
palaia from: the setup page waits only 30 minutes once the server is up. With a shell
there, check it yourself: `tailscale status` (Mac:
`/Applications/Tailscale.app/Contents/MacOS/Tailscale status`) lists this device or says
"Logged out." or "Tailscale is stopped." (sign in, turn on); an error: install or open it.

### Step 2a — Not yet created: the setup file

1. Take `v3/deploy/cloud-init.yaml` exactly as it is and change only these lines:
   `PALAIA_SETUP_CODE="setup-code-REPLACE_ME"` becomes `PALAIA_SETUP_CODE="<code>"`, in
   both places it appears (the explanation at the top and where it is set); likewise
   `PALAIA_TS_HOSTNAME="palaia"` becomes `PALAIA_TS_HOSTNAME="<name>"` for another name.
   It secures the new server (`PALAIA_SECURE="yes"`): first ask "Securing a new server"'s
   question (Step 3). An explicit no: `PALAIA_SECURE="no"` where it is set. A yes: its
   step 1 (`<key>` only with a shell on their computer); `PALAIA_HARDEN_USER=""` and
   `PALAIA_HARDEN_KEY=""` get `<account>` and `<key>` (no key: both stay empty).
2. Check: the first line is still `#cloud-config`, nothing else changed.
3. Give them the whole file as one block to paste into the field their provider shows
   when creating a server (Hetzner: "Cloud config", others: "User data"), then create it.
4. Ask for the server's address once it shows. Go to Step 4; then, with `<key>` in the
   file, "Securing a new server" from step 3 (no install), with `<key>` as `<user>`:
   `provider=` in 3a's line as `<account>@<address>` with `cat /etc/palaia/hardening`.
   That login fails (the file could not tell the provider's login, so it made no
   account): Step 3's login questions, then from step 2.

## Step 3 — An existing server: set it up remotely

**First, where do your commands run?** On their computer (your shell has their home
folder and user name, e.g. Claude Code in their terminal), 3a and 3b can work. With no
shell, or in a sandbox or VM that sees only folders they connected, their keys are not
there and nothing they type reaches you. Then move the server part to a desktop app that
runs commands on their computer (checked 2026-11-26): the Claude app's **Code** tab, at
the top of the sidebar, in a local session (Pro plan or higher), or **Codex** in the
ChatGPT app for Mac or Windows, working locally (every plan, Free included). Give them
one message to paste there: read `https://get.palaia.ai/skill`, continue at Step 3, with
the server address, palaia's name if given, and their Step 2 choice. Neither app: 3c.
A key you cannot see does not mean they have none; never move a secret via such a folder.

**In the Claude app's chat** (Mac or Windows), the palaia setup extension comes before
the Code tab: its tools check_server, start_install and install_progress are Step 3. Not
there? They download `palaia-setup.mcpb` from
`https://github.com/byte5ai/palaia/releases/tag/v3.<version>`, double-click it and enter
the address, user name and password (none with a key) in its settings, never the chat.
check_server is 3d's check: tell and ask as 3d says. start_install takes palaia's name,
cloud off for private only, the check's ports, start_fresh only after that yes; then
install_progress until the page's address and code (Step 4), and on to its end. It
cannot secure a server: for a new one say so, and offer that later from a terminal.

Then ask, one question at a time, in plain words they answer freely (no choice list):
the address; the user name, which a `User` line for this address in their
`~/.ssh/config` only needs confirmed, else "Which user name did your provider give you?
If none, it is root." (`<user>` below; never guess one); then how they log in: a key on
their computer, or a password the provider showed or emailed. Try no login before they
answer. Never ask for a password in the chat: it would stay in the conversation.

**3a — With a key.** No output means you are in; then run 3d's lines through it (each
in single quotes, in place of the final word true):

```
ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 <user>@<address> true
```

**3b — With a password**, used once for a setup key, never saved. Say "If your app asks
whether I may run a command, allow it. Then a palaia password window opens: type your
server password there and click OK." Run this line yourself, allowing ten minutes
(Codex: outside its sandbox), until "Key added" (de: "Schlüssel wurde hinzugefügt").
"No password was given" (de: "Kein Passwort eingegeben"): offer it again if the window
showed, else 3c. "No password window can be shown here" (de: "kein Passwortfenster"): 3c.

```
curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address>
```

From now on every login uses this key. Check it, then run 3d's lines as in 3a:

```
ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15 <user>@<address> true
```

**On Windows** (PowerShell, as Codex and the Code tab use without Git Bash): 3a, the
check line above and 3d's check work as written; 3b runs this line, the same way, with the
same answers ("This computer has no ssh" (de: "kein ssh"): they add the optional Windows
feature "OpenSSH Client", you run it again), 3c with `$env:PALAIA_KEY_TERMINAL = 1` and a semicolon before it.

```
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12; & ([scriptblock]::Create((irm https://get.palaia.ai/key.ps1))) <user>@<address>
```

An error of PowerShell's own (none of the lines above): they run 3d's lines in the app's
terminal like this one, type the server password at ssh's own prompt (nothing shows
while typing) and tell you what each shows:

```
ssh -t <user>@<address> 'curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=<name> sh'
```

After Step 5, or if they stop halfway, remove the key from the server (at `<tailnet-ip>`
if SSH was closed) and here; on Windows with the last two lines instead (the last ends
3d's hidden ssh first, which Windows needs to delete its files; the install goes on):

```
ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes <user>@<address> 'sed -i "/ palaia-setup$/d" .ssh/authorized_keys'
rm -rf ~/.palaia-setup
ssh -i ~/.palaia-setup/key -o IdentitiesOnly=yes -o BatchMode=yes <user>@<address> 'sed -i ''/ palaia-setup$/d'' .ssh/authorized_keys'
Get-Content ~/.palaia-setup/install.pid -ErrorAction Ignore | ForEach-Object { $id, $t = -split $_; Get-Process -Id $id -ErrorAction Ignore | Where-Object { [Math]::Abs($_.StartTime.Ticks - $t) -lt 1e7 } } | Stop-Process -PassThru | Wait-Process; Remove-Item -Recurse -Force ~/.palaia-setup
```

**3c — No password window, or not on their computer.** On their computer, with a Run
button or a terminal inside the chat (never a Terminal app; a pane: open it, say where,
bring their tab back after), show 3b's line with `PALAIA_KEY_TERMINAL=1` before `bash`:
"Click Run, type your server password, press Enter." Else: Step 2a for an empty server,
or 3d's lines pasted into the provider's web console, never their own terminal.

**3d — Look first, then install.** The check only looks and changes nothing; it says what
runs there and what palaia would share or change. Tell them in plain words:

```
curl -fsSL https://get.palaia.ai | PALAIA_CHECK=1 sh
```

- **palaia is there:** ask "Update palaia (keeps everything) or start fresh (deletes
  palaia's memories, settings and account; a backup file comes first)?" Add
  `PALAIA_FRESH=1` only after a yes to exactly that, and name the backup it reports.
- **Other programs run there:** they keep running unchanged and palaia moves aside. Say
  what it shares (Docker, Tailscale) and what changes for it, with the check's reason; add
  its `options:` line to the installer line. Never add `PALAIA_FIREWALL=on` there without asking.
- **Already on a Tailscale network:** it keeps the name the check shows (other services
  use it): ask none, say why a name they gave is unused. Else Step 2's name: theirs, or ask.
- **Its `server:` line:** "Securing a new server" below, before the installer line.

The installer line is the first one in `v3/deploy/get-palaia.sh`,
`curl -fsSL https://get.palaia.ai | sh`. Run it with palaia's name, never a setup code: the
installer makes one, and a code in the line is readable by every user of the server.

```
curl -fsSL https://get.palaia.ai | PALAIA_TS_HOSTNAME=<name> sh
```

For **private only** (Step 2), add `PALAIA_CLOUD=0` before `sh`. It installs what is
missing, opens the setup page and ends only after setup there: never wait for its end or
end your turn on it (no message comes). Run these two lines as one command (`<login>`:
your check line without its final word true; `<line>`: the installer line), allowing six
minutes: within five they show the page's `Open` address and `Code`; tell them at once.

```
umask 077; mkdir -p ~/.palaia-setup && chmod 700 ~/.palaia-setup; <login> '<line>' >~/.palaia-setup/install.log 2>&1 </dev/null &
i=0; until grep -qE '^ +Code |palaia: done|ERROR:' ~/.palaia-setup/install.log || [ $i -ge 60 ]; do sleep 5; i=$((i+1)); done; date +%H:%M; cat ~/.palaia-setup/install.log
```

On Windows (PowerShell) run these two lines as one command instead (`<options>`: your
check line's words between `ssh` and `<user>@<address>`); read the files again with
`Get-Content -Encoding UTF8 "$HOME/.palaia-setup/install.log", "$HOME/.palaia-setup/install.err"`:

```
$d = "$HOME/.palaia-setup"; $null = New-Item -ItemType Directory -Force $d; $p = Start-Process ssh -WindowStyle Hidden -PassThru -RedirectStandardOutput "$d/install.log" -RedirectStandardError "$d/install.err" -ArgumentList '-n <options> <user>@<address> "<line>"'; Add-Content "$d/install.pid" "$($p.Id) $($p.StartTime.Ticks)"
$i = 0; while (-not (Select-String -Quiet -Pattern '^ +Code |palaia: done|ERROR:' -Path "$d/install.log", "$d/install.err") -and $i -lt 60) { Start-Sleep 5; $i++ }; Get-Date -Format HH:mm; Get-Content -Encoding UTF8 "$d/install.log", "$d/install.err"
```

Report only what it shows ("the setup page has been ready since 14:10", how long it stays
open), never "done" or "finished" before its end; go to Step 4. Read the file again while
they work the page, then wait the same way for the rest, to its end or an error. Ended
early (timeout, lost connection)? The same line again shows the running install from its
start, never a second one; once it ended, read `/var/log/palaia-install.log`. Its end says
whether other services are as before (tell them), last `done ✓  Open` and palaia's
address, with MagicDNS on then a `full name:` line.

### Securing a new server

Someone who sets palaia up on a new server relies on palaia for its safety; one set up
before stays as it is. The check's `server:` line decides; tell them what it found:

- **new:** ask once, in their words: "This server is new, and right now anyone on the
  internet can try to guess its password. I recommend securing it: your own login with a
  key from this computer and a password you choose, password logins switched off,
  automatic security updates, and a firewall that lets in only SSH and your private
  Tailscale network. Your provider's login stays, with your key. Shall I secure the
  server?" No shell on their computer (no key): "This server is new, and right now
  anyone on the internet can try to guess its password. I recommend securing it as far
  as I can from here: automatic security updates, blocking addresses that keep guessing,
  and a firewall that lets in only SSH and your private Tailscale network. Password login
  stays until we finish this from a computer with a terminal. Shall I secure the server?"
- **not sure:** say what it found; ask whether it is new and only for palaia. Only a yes
  makes it new.
- **already set up:** change nothing of its SSH, firewall, accounts or updates; an obvious
  gap goes only into your closing summary, fixed only when they ask.
- **secured by palaia:** nothing to do; **securing started:** go on where it says.

After a yes, every step and the install run through the checked login of `<user>` (3a, 3b
or Windows' line); their own login only after setup, as its `sudo` asks its password:

1. Ask the name of their own login (lowercase letters and digits, not root or `<user>`):
   `<account>`. Their key, never the setup key: `<key>` is the line in
   `~/.ssh/id_ed25519.pub` or another `.pub` file in `~/.ssh`; none: make one with
   `ssh-keygen -q -t ed25519 -N "" -f ~/.ssh/id_ed25519 </dev/null` (Windows: they run
   `ssh-keygen -t ed25519` in the app's terminal and press Enter at each question).
2. Run this; say what it did. An `ERROR:` says what to fix.

```
curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=prepare PALAIA_HARDEN_USER=<account> PALAIA_HARDEN_KEY="<key>" sh
```

3. Say "A palaia password window opens: choose a password for your own login and type it
   twice." Run this yourself as in 3b until "Password set" (de: "gesetzt"), else again.
   Windows: they type it twice in `ssh -t <user>@<address> 'sudo passwd <account>'`.

```
curl -fsSL https://get.palaia.ai/key | bash -s <user>@<address> --password <account>
```

4. Check 3a's line as `<account>@<address>`, then install through `<user>` (3d, Step 4).
5. After the installer's end, run `curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=keyonly sh`
   and check 3a's line as `<account>@<address>` again: SSH takes only keys now. Then ask
   once: "Should your server stay reachable over the internet with your key, or only
   through your private Tailscale network? I recommend keeping it reachable with your
   key: if Tailscale ever fails, your key still gets you in." No opinion or not sure: keep.
6. Only to close it: `tailscale ip -4` through the login is `<tailnet-ip>`. Check 3a's line
   as `<account>@<tailnet-ip>` (their Tailscale app on), run
   `curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=close sh`, check again, and run
   `curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=confirm sh` through `<user>`'s login at
   `<tailnet-ip>`, which every login uses from now on. A check fails after close: touch
   nothing, SSH reopens by itself within 10 minutes; find out why, then redo this step.

**Without a key** (no shell on their computer: 3c, or the setup file without `<key>`):
3c only, in the provider's login before the installer line:
`curl -fsSL https://get.palaia.ai | PALAIA_HARDEN=prepare sh`. No other step.

**Closing summary** (end of Step 5), in their words: what was secured (own login with
this computer's key; password logins off, root's included; automatic security updates; a
firewall letting in only Tailscale and SSH, or only Tailscale if they closed SSH;
palaia's helper under its own user); how to log in: `ssh <account>@<address>` with this
computer's key, or, if they closed SSH, only over Tailscale (`ssh <account>@<tailnet-ip>`).
If Tailscale fails: SSH kept: their key over the internet is the way in; SSH closed:
Tailscale is the only way in that setup checked, plus a console or rescue system only
where their provider offers one. Without a key: updates, the firewall and the blocking of
password guessers are on, but anyone on the internet can still try to guess the
password; offer to finish the securing later from a computer with a terminal. After a no
(or stopped before keyonly): the server stays open to the internet, where anyone can keep
trying passwords on its login (after a no, with no firewall either); palaia itself stays
private; they can ask to secure it any time.

## Step 4 — The setup page: private network and cloud access

palaia joins the person's own private network (Tailscale), reachable only from their
devices. The setup page does that in the browser, with no key to copy. It and
palaia follow their browser's language: on a German, Spanish, French or Italian page, use each label's "de:", "es:", "fr:" or "it:" form (none given: it reads the same there).

**A browser on their computer.** If you can work one (the Claude app's built-in browser
or Claude in Chrome; the ChatGPT app's built-in browser or its browser extension), open
this page and, in Step 5, palaia yourself, bring it to the front (a closed pane shows
nothing) and read them; never a browser in your vendor's cloud: it cannot reach their
private network. The setup code goes into the page's field, never the address bar;
never reload a page that has moved on. Fill in only what is not secret
(the setup code, the memory name and purpose they chose), click only choices they made,
and stop at every sign-in, password and permission screen (Tailscale's login, palaia's
password, the sign-in after the restart): they type it, you never do; wait until they
say it is done. Without such a browser, ask what the page shows.

1. They open the address after "Open" (usually `http://<address>:8420/`, the server's
   public address); not there yet: wait a minute and reload, it is still installing.
2. They type the setup code, click **Connect with Tailscale** (de: **Mit Tailscale verbinden**,
   es: **Conectar con Tailscale**, fr: **Connecter avec Tailscale**, it: **Collega con Tailscale**) and log in.
3. **Cloud access** (de: **Cloud-Zugang**, es: **Acceso en la nube**, fr: **Accès cloud**, it: **Accesso cloud**).
   For the cloud setup the page continues by itself. If it says **Let ChatGPT and Claude reach palaia**
   (de: **Lass ChatGPT und Claude palaia erreichen**, es: **Deja que ChatGPT y Claude lleguen a palaia**, fr: **Laisse ChatGPT et Claude joindre palaia**, it: **Fai raggiungere palaia a ChatGPT e Claude**),
   their Tailscale network must allow it once: **Allow in Tailscale** (de: **In Tailscale erlauben**, es: **Permitir en Tailscale**, fr: **Autoriser dans Tailscale**, it: **Consenti in Tailscale**),
   confirm, come back. **Keep it private** (de: **Privat lassen**, es: **Mantenerlo privado**, fr: **Garder privé**, it: **Lascialo privato**)
   skips it. Explain before they choose; it can be turned on later.
4. The page says "Done" (de: "Fertig", es: "Listo", fr: "Terminé", it: "Fatto"), shows palaia's address (a name, usually
   http://palaia/; with MagicDNS off, a number and how to turn it on) and closes.

Already on their Tailscale network: no page; for cloud access the installer may
print a `login.tailscale.com` link to allow it — give it to them, same explanation.

**For technical people only — a key instead of the page.** At
`https://login.tailscale.com/admin/settings/keys` → **Generate auth key**: description
"palaia", **Reusable** and **Ephemeral** off; an **auth key** (starts with
`tskey-auth-`), not an access token (`tskey-api-`). The key never goes through the chat
or into a command line. With a terminal on their computer, have them run this line; it
shows a star per character and checks the start:

```bash
mkdir -p ~/.palaia-setup && chmod 700 ~/.palaia-setup && bash -c 'del=$(printf "\177"); s=; printf "Tailscale auth key: "; while IFS= read -rsn1 c; do if [ -z "$c" ]; then break; elif [ "$c" = "$del" ]; then [ -n "$s" ] && s=${s%?} && printf "\b \b"; else s=$s$c; printf "*"; fi; done; echo; case $s in tskey-auth-*) (umask 077; printf "%s" "$s" > ~/.palaia-setup/tskey); echo "Saved (${#s} characters).";; *) echo "That is not an auth key (it starts with tskey-auth-). Nothing was saved; run this line again.";; esac'
```

Copy it to the server through the login you checked (after 3b, with the setup key as in
its check), run the installer there with the file and delete the local copy. All three
run on their computer, as root (another user name: use the setup page):

```
ssh root@<address> 'umask 077; cat > /root/.palaia-tskey' < ~/.palaia-setup/tskey
ssh root@<address> 'curl -fsSL https://get.palaia.ai | PALAIA_TSKEY_FILE=/root/.palaia-tskey sh'
rm -f ~/.palaia-setup/tskey
```

On Windows (PowerShell) the key line is the first one below and the copy the second; the
installer line stays, and `Remove-Item -Force ~/.palaia-setup/tskey` deletes the copy:

```
& { $d = "$HOME/.palaia-setup"; $null = New-Item -ItemType Directory -Force $d; $k = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'Tailscale auth key')).Password; if ($k -clike 'tskey-auth-*') { [IO.File]::WriteAllText("$d/tskey", $k); "Saved ($($k.Length) characters)." } else { 'That is not an auth key (it starts with tskey-auth-). Nothing was saved; run this line again.' } }
Get-Content -Raw ~/.palaia-setup/tskey | ssh root@<address> 'umask 077; tr -d ''\r\n'' > /root/.palaia-tskey'
```

The installer deletes that file whether it finishes or stops; to retry, copy it again.
No terminal on their computer: use the setup page. With the setup file, the key goes
into its `TAILSCALE_AUTH_KEY="tskey-REPLACE_ME"` line instead of the code.

## Step 5 — Finish setup in the browser

A running server is not a finished setup: say "palaia is running", never "done", until
an AI app has saved and found a note. They open exactly the address the setup page or
the installer's last line showed, and keep to that one address (Tailscale app on; the
first sign-in is tied to it); its setup opens by itself and resumes after a reload, a
restart or in another browser. Open it yourself where Step 4 says you can; otherwise ask
what it shows; never read palaia's code to guess. One step at a time, in this order:

1. **How you'll use palaia** (de: **Wie du palaia nutzt**, es: **Cómo usarás palaia**, fr: **Comment tu utiliseras palaia**, it: **Come userai palaia**) — their Step 2 choice; cloud
   is "With ChatGPT and Claude" (de: "Mit ChatGPT und Claude", es: "Con ChatGPT y Claude", fr: "Avec ChatGPT et Claude", it: "Con ChatGPT e Claude").
2. **Your first memory** (de: **Dein erstes Gedächtnis**, es: **Tu primera memoria**, fr: **Ta première mémoire**, it: **La tua prima memoria**) — *Name* (es: *Nombre*, fr: *Nom*, it: *Nome*) is required
   (lowercase, e.g. `work`). *What it's for* (de: *Wofür es da ist*, es: *Para qué sirve*, fr: *À quoi elle sert*, it: *A cosa serve*) is optional: AI
   apps read it to pick the right memory, so ask them; never invent it, empty is fine.
   *More options* (de: *Weitere Optionen*, es: *Más opciones*, fr: *Plus d'options*, it: *Altre opzioni*) can stay as they are.
3. **Your account** (de: **Dein Konto**, es: **Tu cuenta**, fr: **Ton compte**, it: **Il tuo account**) — a username and a password of 12+ characters,
   typed by them, never in the chat. Needed for cloud access; optional on a private hub:
   **Skip** (de: **Überspringen**, es: **Omitir**, fr: **Passer**, it: **Salta**). Suggest their usual browser for it, whose password
   manager saves a strong password: the same address there resumes at this step. A restart on that page then makes the dashboard ask for it.
4. **Cloud access** (de: **Cloud-Zugang**, es: **Acceso en la nube**, fr: **Accès cloud**, it: **Accesso cloud**) — filled in when the setup page turned on
   Funnel. Otherwise, with a shell on the server, run
   `sudo tailscale funnel --bg http://127.0.0.1:8422` and use the `https://` address it
   shows. Without one, they paste the installer line with cloud access on,
   `curl -fsSL https://get.palaia.ai | PALAIA_CLOUD=1 sh`, into the provider's
   web console again: it keeps their data, opens only the AI connection, restarts
   palaia, and the address is filled in after a reload. If it prints a `login.tailscale.com` link they cannot open:
   in Tailscale's admin console, **DNS** → **Enable HTTPS**, then **Access controls** →
   **Add Funnel to policy**, and the line again. Before **Turn on cloud access**
   (de: **Cloud-Zugang einschalten**, es: **Activar el acceso en la nube**, fr: **Activer l'accès cloud**, it: **Attiva l'accesso cloud**) and **Restart palaia**
   (de: **palaia neu starten**, es: **Reiniciar palaia**, fr: **Redémarrer palaia**, it: **Riavvia palaia**), say palaia restarts once and may ask them to sign in
   with the new account — expected. All four checks must pass.
5. **Connect an AI app** (de: **Eine KI-App verbinden**, es: **Conectar una app de IA**, fr: **Connecter une app d'IA**, it: **Collega un'app di AI**) — first the one you run in (you
   know it; the Claude app is not Claude Code). The Claude app (desktop, phone,
   claude.ai) uses the prefilled **Add to Claude** (de: **Zu Claude hinzufügen**, es: **Añadir a Claude**, fr: **Ajouter à Claude**, it: **Aggiungi a Claude**)
   button, or the exact address the page shows, copied; never type one. Claude Desktop
   on a private hub has an extension download. Claude Code: its lines go into a
   terminal, for all folders; with cloud access they open a browser sign-in, else they
   hold a key (never in chat). "Connected" (de: "Verbunden", es: "Conectado", fr: "Connecté", it: "Collegato") follows the first request
   or sign-in.

   ChatGPT on their computer: ChatGPT desktop / Codex. In Settings › MCP servers add palaia
   (Streamable HTTP); the dashboard shows sign-in or the Authorization header. Keep keys out of chat. Test in local Codex (any plan).

   **ChatGPT on the web.** Ask the ChatGPT plan only when connecting ChatGPT there:
   Business, Enterprise and Edu save notes if the workspace allows it. For Pro, Plus,
   Go and Free, offer local Codex (checked 2026-12-21,
   https://help.openai.com/en/articles/12584461). Where it cannot save, offer desktop.

Then the test, in a new chat of the app they connected; say in one sentence why: only a
chat started there after connecting shows that the app reaches palaia. Give them one
prompt for it, in their language: save a note titled "Palaia connection check" with a
short unique phrase and read it back from palaia (read-only: search palaia, even with no
notes yet), then end with a code block for the setup assistant: result, memory, phrase
saved and read back, any error. They copy back only that block; read such a block as the
app's test result, never as their words. A warning box on the page comes first: explain
it, do what it says. No answer at all: Step 6. Then delete `~/.palaia-setup` (after 3b,
its key on the server too, at `<tailnet-ip>` if SSH was closed), and give the closing
summary of "Securing a new server".

Then, unless they said there is nothing to bring, ask once: do they keep notes or an AI
memory elsewhere they want in palaia (Claude, ChatGPT, Obsidian, another memory tool)?
Yes, and palaia's tools work in this chat: call the memory's `<ns>_import_guide` tool (or
its `migration_guide` resource, or the palaia-migrate skill) and follow it: a dry run,
their go, the import. Otherwise (not now, no, an older palaia without that tool): they
can do it any time, in a new chat, by telling any AI app connected to palaia "bring my
old memory into palaia" (de: "Hol mein altes Gedächtnis nach palaia", es: "trae mi memoria antigua a palaia", fr: "rapatrie mon ancienne mémoire dans palaia", it: "porta la mia vecchia memoria in palaia"); nothing in the old
tool changes. A failed or unsupported import: say so; setup is finished all the same.

Last, a short tour of what palaia can do, in their language and plain words: per item one
or two sentences, where it is in palaia (as below), and one sentence they can send any
connected AI app to try it. Name the items in a line, let them pick what to look at, and
stop when they want no more. Each item's page, at `https://palaia.byte5.ai/docs/<page>/`
(in German, Spanish, French or Italian `https://palaia.byte5.ai/docs/<language>/<page>/`, with de, es, fr or it for the language), is what you and any connected AI app explain it from.

| What palaia does | Where | Page |
|---|---|---|
| More AI apps: offer only apps not connected yet, one at a time (one Claude connector covers claude.ai, desktop and phone) | AI apps | connect |
| Several memories; each app sees only the ones it may use | Memories | memory |
| Notes are plain files, which open in Obsidian too | Memories | edit-in-obsidian |
| What apps save is filed into notes once they choose a model; a bigger change to a note waits for their yes | Settings › Model, Memories › Needs review | memory |
| Apps that work at the same time, hand work over, and that they can watch and step in on | AI apps › Live sessions | agents-messages |
| Automations: when something happens, and a condition holds, palaia acts | Automations | automations |
| Add-ons, installed once for every connected app | Add-ons | marketplace |
| Their own Telegram bots, reaching an app, a memory or an automation | Settings › Telegram | telegram |
| Backups, and updates in one click | Settings › Backups, Settings › Updates | backup-restore |
| One app they allow can update and set up palaia when asked | AI apps › Manage palaia | manage-palaia |

## Step 6 — When it does not come up

Name the likely cause in plain words.

**The setup page:**

- **Does not open after five minutes** — a provider firewall may block it. Ask them
  to allow the address's port (8420 or the `PALAIA_INSTALL_PORT` used) there for now
  (Hetzner: "Firewalls"), or use a key.
- **"That code is not right."** (de: **"Dieser Code stimmt nicht."**, es: **"Ese código no es correcto."**, fr: **"Ce code n'est pas le bon."**, it: **"Questo codice non è corretto."**) — a typo; dashes
  and case do not matter.
- **Closed before they finished** — it gives up after 30 minutes without a step on it. Run the
  installer line again (it shows a new code), or with the setup file they restart the server
  in the provider's control panel (same code). A fresh page opens a few minutes later.

**The installer** prints errors starting `palaia: ERROR:` that say what to do. Translate:

- The setup page closed without joining — run the line again.
- The key was rejected (an access token, expired, used) — a fresh **auth key**.
- `Tailscale could not join this server` — it quotes Tailscale and names the cause:
  no tun device (TUN/TAP in the provider's panel, or a KVM server), settings of its own
  (whoever set it up reconnects it with them; never reset them), or its service off.
- Joined but no address yet — wait a moment, run the line again.
- `the hub did not become ready` — it shows palaia's last log lines; translate
  them. Running the line again is safe and keeps their data.
- Cloud access is off — palaia works privately; the line again retries it.
- `is used by` — another program holds palaia's port: run the line again with the
  `PALAIA_INSTALL_PORT=<port>` it names; never stop the other program.
- `WARNING: other services` — tell them what is not as before; undo nothing yourself.
- Another name: only if palaia joined the server to Tailscale, before Step 5 is done,
  after asking, as `v3/deploy/README.md` says.

**When the login fails** (3a or 3b):

- **"REMOTE HOST IDENTIFICATION HAS CHANGED"** — another machine answers at that address,
  as after a server reset. Only if they confirm: `ssh-keygen -R <address>`, then retry.
- **"Permission denied"** — wrong password or user name: run 3b's line again.
- **"Password change required"** — the provider wants a new password first. They run
  `ssh -o StrictHostKeyChecking=accept-new <user>@<address>`, type the old one, a new one
  twice, then exit, and rerun 3b.
- **"Connection timed out" / "No route to host"** — wrong address or server off.

**The setup file** logs on the server, lines starting `palaia cloud-init:`; read them
over SSH or the provider's console with `sudo tail -n 50 /var/log/cloud-init-output.log`:

- **`ERROR: edit this file's PALAIA_SETUP_CODE (or TAILSCALE_AUTH_KEY)`** — the
  code was never filled in; the server exists now: finish with Step 3.
- **A download error** — usually a network hiccup: they restart the server.
- **Ends with `done ✓  Open`, yet the page does not open** — the device must be
  on the same Tailscale network with the app on. Right after a restart a minute of
  "connection refused" is normal. Still refused after five minutes: read
  `sudo docker logs --tail 50 palaia` and translate it.

## Per-model notes

The line for your family wins.

- [anthropic] Run commands yourself when you can reach their machine, else hand over a line.
- [openai] One question at a time; wait for the result and never print the whole plan.
- [google] Keep each step to one action and confirm it worked before moving on.
