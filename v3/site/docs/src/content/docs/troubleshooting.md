---
title: Troubleshooting & FAQ
description: The specific things that actually go wrong, and what to do about each one.
---

This page covers real, observed issues — not a generic "check your
connection" list. If something else goes wrong, the exact behavior matters
more than a guess, so start with what you actually saw.

## First: let the hub check itself

On the machine that runs your hub, one command checks the whole hub: your
memories, search, connected AI tools, the model that tidies up, the
configuration and the storage. It says what it found and what to do about each finding:

```bash
palaia doctor
```

With `--fix` it also performs the repairs that cannot lose anything, such as
clearing a lock left behind by a crash or rebuilding search from your notes,
and then reports what it did. In the container, run it as
`docker exec palaia palaia doctor`.

## "Sign-in fails immediately, every time, for every AI tool"

If your hub runs somewhere that routes its own outbound internet traffic
through a company or organizational proxy, the built-in safety check that
fetches a signing-in tool's published details can mistake that proxy for a
risk and refuse to fetch them — so every sign-in fails at the very first
step, for every tool, not just one.

If that describes your setup, set this in your hub's environment before
starting it, next to the `HTTPS_PROXY` that names your proxy:

```bash
FASTMCP_SSRF_TRUST_PROXY=1
```

Only set this if you actually run behind a proxy you trust — it tells the
safety check to trust the one already configured in your environment,
rather than turning the check off generally.

## "I forgot my password"

This is the password of your palaia account, the one the sign-in page asks
for. Set a new one on the machine that runs your hub (the sign-in page shows
the same commands under **Forgot your password?**):

```bash
palaia oauth set-password --username <name>
```

With Docker:

```bash
docker exec -it palaia palaia oauth set-password --username <name>
```

The command asks for the new password twice. The password that encrypts your
backups is a different one: see [Back up & restore](/backup-restore/).

## "ChatGPT can look things up but won't save anything"

OpenAI sets the permissions for direct cloud connections. Its help page
[Connecting custom MCP servers in ChatGPT](https://help.openai.com/en/articles/12584461)
(checked 2026-12-21) lists full support, saving included, for Business,
Enterprise and Edu. In a Business workspace only an admin or owner can add
palaia; in Enterprise and Edu an admin can allow other members to. Add the
cloud connection on [chatgpt.com](/connect/clients/chatgpt/).

On a personal plan, Free and Go included, use the
[ChatGPT desktop connection](/connect/clients/codex/) from a computer that
can reach your hub, and test it in a new local Codex chat. If it still
cannot save, check that the chosen tool set allows saving. With an access
key, also check the key's permissions and that the Authorization value
starts with `Bearer `.

## "`palaia.local` doesn't resolve on my network"

First check the address: for a Docker install it is
`http://palaia.local:8420/`, with the port — without `:8420` the browser
knocks on a door of the machine that palaia does not answer at. If that
still doesn't open, it is expected in a couple of
common setups: Docker Desktop on macOS/Windows runs containers inside a
hidden VM that this kind of network announcement can't reach past; a
container started with `-p 8420:8420` on Linux (rather than the Linux
command on [Install it](/install/), which shares the machine's own network)
can't reach past Docker's own network either; and some routers keep the
name from crossing between separate networks, such as a guest Wi-Fi. See
[Install it](/install/#finding-it-on-your-network-palaialocal) for exactly
which setups it works on. It's always a convenience, never a requirement —
your hub's regular address (shown in its startup log, and in the dashboard)
always works. On a server set up with the `get.palaia.ai` command, use the
address the setup printed instead (usually `http://palaia/`); that
server is reached over your tailnet, not by this name.

## "Is my AI app still using palaia?"

Open **AI apps**. **Manage palaia** lists every connection — each access
key, and each app that signed in with your palaia account, under the name it
gave itself — with its **Last request**: when it last reached palaia. *No
request yet* means it got its key or signed in, but has not asked palaia
anything since. palaia saves this time at most once a minute, so right after
a restart it can be up to a minute behind. An app you removed on its own
side keeps its sign-in in palaia until it runs out; its last request then
stops moving.

## "How do I know a save actually happened?"

Ask the AI tool directly — a well-connected one tells you in one short
line what it saved, right after saving it. To check independently, open
your memory in the dashboard under **Memories**: what an AI app notes down on
its own shows up in its `inbox` folder first (listed at the top of the tree, as **To file**), and stay
there until a background step files them into a proper note; that step
runs once you choose a model under **Settings › Model** — see [Your
memory](/memory/) for what it does. If
something you expected to be saved isn't showing up anywhere, the tool
likely didn't call the save action at all — [Connect your AI](/connect/)'s
"teach it to look things up and save things on its own" section for that
tool is worth revisiting.

## "Two AI tools I connected don't seem to know the same things"

Check that both are actually pointed at the *same* memory — if you kept
more than one (work and personal, say), it's easy to connect one tool to
each by mistake. In the dashboard, **AI apps** › **Manage palaia** shows the
tool set each connection uses, and **Settings › Advanced** shows which
memories each tool set includes.

## "After the update to rc17, an AI app can no longer use a credential"

Earlier versions did not tell tool sets apart when you granted a
credential to one. On its first start after the update, palaia keeps every
grant where it can tell it is the same tool set. A grant to a tool set that
was deleted or created anew since is no longer used. The dashboard's
**Overview** says so under "palaia found this while starting", with a button
to **Settings › Credentials**, and that page lists each credential to grant
again under "Grant these credentials again". Open the credential there, tick
the tool set under **Who may use it › AI app connections** and save.

The same update also stops using a saved git push key that a connected tool
names too. Under **Settings › Backups › Copy notes to Git**, the memory says
so: click **It's this copy's** or **It's the tool's**.

## "Claude shows a placeholder instead of palaia's icon"

That is Claude's doing, and it does not affect the connection. Claude
takes a custom connector's icon from Google's favicon service for the
last two parts of its address. palaia's cloud address ends in `ts.net`,
Tailscale's domain, so Claude looks up `ts.net` and shows its placeholder,
as it does for every connector on a `ts.net` address. Claude does not yet
read the icon a server announces itself
([anthropics/claude-ai-mcp#152](https://github.com/anthropics/claude-ai-mcp/issues/152)).

## Still stuck?

The project's issue tracker is the right place for anything not covered
here: [github.com/byte5ai/palaia](https://github.com/byte5ai/palaia).
