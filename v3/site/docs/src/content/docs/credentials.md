---
title: Credentials
description: Enter an API key once in palaia. Your AI apps and your scripts can use it from then on, without ever seeing it.
---

Agents keep asking for the same API keys, and a key must not sit in a
`.env` file or a chat. With **Credentials** you enter a key once, in the
palaia dashboard. From then on every AI app and every computer you allow
can call that service. None of them ever holds the key: palaia adds it to
each request on the way out. To change the key, you replace it once in the
dashboard, and it changes everywhere at once.

This is about calling a service's API with your key. A service's own
connector for AI apps is a different offer with its own sign-in; you do
not need this page for it.

## What palaia promises

- **Your key never leaves palaia except to its service.** It goes out only
  inside a request to the exact addresses you entered, over a secure
  connection. No answer palaia gives, no log, no history entry and no
  error message contains it. If the service sends the key back in an
  answer, palaia blanks it out.
- **Nobody can use a new key until you choose.** You pick the computers and
  AI app connections that may use each one.
- **You decide what it may be used for.** Rules block requests your agents
  never need, or allow only so many a day. You can pause a key at any time.
- **You see every use.** The Credentials screen lists who used which key,
  for what, and what was refused; never what was sent or received.
- **A copied backup gives nothing away.** Before the first key, palaia asks
  you for a backup password, and from then on every backup is encrypted
  with it.

## What it cannot prevent

An agent that is tricked by text it reads, a web page or a document, cannot
get your key out of palaia. But it can still **use** the key, within what you
allowed. That is why the rules and the history are there: allow only the
addresses and requests the agent needs, set a daily limit, and look at the
history now and then. A computer you no longer trust: sign it out under
**Settings › Devices**, and it can no longer use anything.

## Add a credential

1. Open **Settings › Credentials** in the dashboard. Credentials and
   devices need dashboard sign-in, so that nobody else on your network can
   decide who may use your keys: if it is off, the screen offers to turn it
   on. If palaia asks for a backup password first, set it under
   **Settings › Backups** and come back.
2. Click **Add a credential** and pick the kind:
   - **Bearer token** — most services: the key is sent as
     `Authorization: Bearer …`.
   - **Key in a header** — the service names its own header, like
     `X-Api-Key`.
   - **Key in the URL** — the service takes the key only as a parameter in
     the address, like `?api_key=…`; enter the parameter's name.
   - **Higgsfield API** — Higgsfield's key ID and key secret.
3. Give it a name (for example `github`), say what it is for (your AI apps
   read this), and enter where it may be sent: the exact address of the
   service, like `api.github.com`.
4. Under **Environment variables**, enter the name your program reads the
   key from, for example `GITHUB_TOKEN` (several: separate them with
   commas). Only programs on your computers need this, and only the names
   you enter here get a stand-in value; without one, `palaia run` gives your
   program nothing to read. Names palaia needs itself, such as `PATH`,
   `HOME`, `SSL_CERT_FILE` or `HTTPS_PROXY`, are refused. The Higgsfield
   kind has its names built in and shows no such field.
5. Paste the key. It is stored encrypted and never shown again; to change
   it, you enter a new one.
6. Under **Who may use it**, tick the computers under **Devices** and the
   [tool sets](/access/#tool-sets) under **AI app connections** that may use
   it.

An AI app with permission to manage palaia can prepare a credential for
you. It then gives you the link to this screen, where you type the key
yourself. No AI app can enter, read or change a key, or give itself access.

## Use it from an AI app

On the credential, under **Who may use it › AI app connections**, tick the
[tool set](/access/#tool-sets) the AI app connects through (most apps use
the default one). Every app on that tool set then has two more tools:
one that lists the credentials it may use, and one that calls the service
with one of them. Ask your assistant to use it, for example: "Use my
`github` credential to list my open issues."

## Use it from your scripts

Programs on your computer use the key through the small `palaia` command.

1. In the dashboard, open **Settings › Devices**. Under **Add a device**,
   copy the line for the computer's system and paste it into its terminal.
   It installs `palaia` and signs the computer in; you confirm it in the
   dashboard after checking that the code matches.
2. Grant the credential to that computer.
3. Start your program through palaia:

   ```sh
   palaia run -- python make_video.py
   ```

Your program sees a stand-in value in the environment variables you named
for the credential (for example `GITHUB_TOKEN`, or `HF_KEY` for
Higgsfield), and its requests to the service go through palaia, which puts the
real key in. Requests to any other address go out directly, untouched. A
program that bypasses palaia sends only the stand-in, which the service
refuses, so nothing leaks.

Outside your home network, this works through your cloud access (see
[Tool sets & access](/access/)) once it is turned on.

## Walkthrough: Higgsfield

1. **Settings › Credentials › Add a credential**, kind **Higgsfield API**.
   The address `api.higgsfield.ai` is filled in; keep the name
   `higgsfield-api`.
2. Paste your **Key ID** and **Key secret** from Higgsfield's API settings.
3. Tick the computer you make videos on, and, if you like, the tool set
   your AI app connects through.
4. Optional: add a rule **POST to /** with a daily limit, so a runaway
   script cannot spend your credits.
5. On the computer: `palaia run -- python make_video.py`. Higgsfield's
   Python and JavaScript libraries find the stand-in values in `HF_KEY`,
   `HF_CREDENTIALS`, `HF_API_KEY` and `HF_API_SECRET` on their own; you change
   nothing in your script.

## When a request is refused

Your program or AI app gets a short answer saying why, and the Credentials
screen shows it in the history:

| Answer | What to do |
|---|---|
| not allowed for this caller | Tick the computer or AI app under **Who may use it** |
| not an address it may be sent to | Add the address, or the path, under **Where it goes** |
| the address is on a private network | The service's name points into a private network (a home or office network, a VPN or tailnet). If it is a service you run yourself, switch on **The service runs on my own network** under **Where it goes** |
| could not be reached through the hub's outbound proxy | Your palaia reaches the internet through a proxy, and the proxy refused the connection. See [Behind an outbound proxy](#behind-an-outbound-proxy) |
| blocked by a rule / today's limit is used up | Change the rule, or wait for tomorrow |
| paused | Switch **Paused** off |
| no value entered yet | Paste the key |
| the device is not signed in | Run `palaia signin` on that computer |

## Behind an outbound proxy

If your palaia reaches the internet only through a proxy (the **Proxy** route
under [Settings › Network route](/network-route/), or the `HTTPS_PROXY` setting,
common in company networks), keys still go only to addresses outside your
private networks. palaia looks up where the
service's name points itself, checks that address, and asks the proxy
to connect to exactly that address, not to the name. Otherwise the proxy
would look up the name on its own and could end up inside your network.
A key for which you switched on **The service runs on my own network**
is sent by name, because there is no address to hold the proxy to.

palaia must be able to look up the service's name for this. A proxy
that only allows connections to names it knows refuses a connection to
a bare address. The request then fails with "could not be reached
through the hub's outbound proxy", and the key goes nowhere else. Allow
connections to the service's addresses on the proxy. A SOCKS proxy
named in `HTTPS_PROXY` cannot carry keys: use an HTTP or HTTPS proxy there, or
enter the SOCKS proxy under **Settings › Network route** instead.

## The `palaia` command on your computer

The line from **Settings › Devices** downloads the `palaia` command of your
palaia's own version, checks that it is the published file, and installs it
into `~/.local/bin` (Mac and Linux) or your user's `Programs\palaia` folder
(Windows). Then it signs the computer in. After that:

| Command | What it does |
|---|---|
| `palaia run -- <command>` | Starts a program that can use the credentials granted to this computer |
| `palaia status` | Shows your palaia, this computer and the credentials it may use, never their values |
| `palaia signin --hub <address>` | Signs the computer in again, for example after it was signed out; `<address>` is the one you open the dashboard at |
| `palaia signout` | Signs the computer out and removes its key. If palaia cannot reach your hub or read the key, nothing changes and it tells you; remove the computer under **Settings › Devices**, then run `palaia signout --local` |
| `palaia version` | Shows the version |

The computer's own key, which proves to palaia that it is this computer, is
kept in the system's keychain where there is one (the macOS Keychain, the
Windows Credential Manager, or an unlocked keyring on a Linux desktop),
otherwise in a file only your user can read.

Two kinds of program cannot use credentials through `palaia run`: programs
built with Go older than 1.27 on a Mac or on Windows, and `curl -q`. Their
requests fail, and the real key is never sent.
