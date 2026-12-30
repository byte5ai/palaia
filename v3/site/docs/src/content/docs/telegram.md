---
title: Telegram
description: Talk to your AI tools through your own Telegram bots, with the hub deciding where each message goes and who may answer.
---

palaia can run your Telegram bots. A message someone sends one of them
reaches the right place on your hub, and your AI tools can answer through
the bot, but only in the chats you allowed. Everything is set up on the
dashboard under **Settings › Telegram**; you never edit a file or restart palaia
for it.

## What happens to a message

Each bot's messages are sorted by **which chat they came from**. For each
chat (or for "every chat of this bot") you choose where its messages go:

- **to an agent session**, as a message it picks up the next time it
  checks,
- **into one of your memories**, as a note waiting to be filed,
- **as an event**, which can start one of your
  [automations](/automations/),
- **to a [palaia agent](/palaia-agents/)**, which runs and answers in
  that chat,
- **to a Claude Code session** that is running right now, which can answer
  in the same chat (see below),
- **to an [agent target](/automations/#agent-targets)**, an outside agent
  such as a Claude routine, a Claude Managed Agent, a ChatGPT workspace
  agent or a web service. A Claude Managed Agent's answer comes back into
  the chat as a reply; the others can answer with palaia's Telegram tools.
  Each such rule has its own limit of calls per hour.

A message from a chat with no rule is not delivered anywhere. It shows up
under *Recent messages* as "No rule matched", together with the chat keys
a rule could use.

Your AI tools can **not** read your Telegram chats. Messages only reach
them the way you routed them.

## Set up a bot

1. **Create the bot.** In Telegram, talk to
   [@BotFather](https://t.me/botfather), create a bot and copy the token it
   gives you.
2. **Add it on the dashboard.** Open **Settings › Telegram**, choose **Add a bot**,
   give it a short name (for example `support`) and paste the token. The
   token is stored encrypted on your hub and is never shown again.
   Under **How messages reach palaia**, choose:
   - **palaia fetches them** — palaia asks Telegram for new messages. This
     works behind a firewall and in Private mode, and is the simple choice.
   - **Telegram sends them** — Telegram delivers each message to palaia's
     public address, so this needs Cloud or Public mode (see
     [Tool sets & access](/access/)). Enter a **Delivery secret**, a random
     value of your choosing. Then point the bot at palaia yourself with
     Telegram's `setWebhook` call: the address is your palaia's public
     address followed by `/telegram/webhook/` and the bot's name, and
     `secret_token` is the same delivery secret. palaia refuses messages
     that do not carry it.
3. **Check the connection.** **Check connection** asks Telegram whether the
   token works and shows the bot's `@username`, or why Telegram refused it.
4. **Let it see the chat.** In a group, a bot only sees messages that
   mention it, unless you turn **Group Privacy** off in BotFather
   (`/setprivacy`). For a channel, add the bot as an administrator.

## Decide where messages go

Send one message to the chat. Under *Recent messages* it appears as "No
rule matched", with the chat's id. Click the id, choose where messages from
that chat should go, and save. The next message follows the rule.

Group and channel ids start with a minus sign (`-1001234567890`); that is
normal. A rule for one exact chat always wins over a rule for "every chat".

**Only some people.** A rule can also name the people it accepts, under
**Advanced › Only these people**, by their Telegram user id (a number). Messages from
anyone else in that chat are not delivered; *Recent messages* shows their
id, so you can add them if they should get through. Leave the field empty
to accept everyone in the chat.

A rule belongs to the chat itself, not to its public `@name`: palaia saves
the chat's number, so nobody gets your messages by taking over the name.

**The messenger of an AI app.** Choose an AI app or a project, and palaia
hands each message to the session that is open there right then. With
several open it takes the one used last. With none open the message is not
delivered and nothing is kept for later.

## Let an AI tool answer

Sending is **off by default**. Under *Who can send*, click **Let a tool
set send** and choose which [tool set](/access/#tool-sets) may send through
which bot to which chats. Under **Settings › Advanced › Tool sets**, the
same tool set also needs **Include Telegram tools** switched on. An AI tool
on that tool set can then send, reply to, edit or delete its own messages
in exactly those chats, and nowhere else.

## Keep an eye on it

Settings › Telegram shows each bot's state (connected, failing with the
last error, switched off, or missing its token), when it last received a
message, and the last 50 messages across all bots: where each one went, or
why it was not delivered. It never stores or shows the text of a message,
and the list starts over when the hub restarts.

When a message reaches nobody, for example because the agent is switched off
or the outside agent refuses it, the entry says why. If an agent should have
answered, the bot also says so in the chat.

## Talk to a Claude Code session

You can write to a Claude Code session on your computer from Telegram, and
it answers in the same chat. This uses Claude Code's *channels*, which
Anthropic still calls a research preview.

1. **Route the chat.** On the Telegram page, give the chat a rule and pick
   **Claude Code session**. A session that is already listening is in the
   list. Otherwise choose the tool set whose session gets the messages, and keep the channel name `claude-code` or give each computer
   its own name (for example `laptop`). Only a session connected with an
   access key for that tool set receives them.
2. **Let the tool set answer there.** Under *Who can send*, allow the tool
   set the session uses to send to that chat. A session only receives
   messages from chats it may answer.
3. **Set up the plugin.** Create an access key for that tool set and save
   these lines in `~/.claude/channels/palaia/.env` on your computer:

   ```text
   PALAIA_HUB_URL=https://your-palaia/mcp/default/
   PALAIA_TOKEN=your access key
   PALAIA_CHANNEL=claude-code
   ```

   If you set `PALAIA_HUB_URL` in the environment instead, set the key there
   too: the plugin then ignores the address and key in the file.

4. **Install it and start Claude Code with it.** The plugin needs Node.js 18
   or later:

   ```bash
   claude plugin marketplace add byte5ai/palaia
   claude plugin install palaia-channel@palaia
   claude --dangerously-load-development-channels plugin:palaia-channel@palaia
   ```

   Claude Code asks once whether to load the channel. It works only in a
   normal interactive session, not with `claude -p`.

While the session runs, the rule on the Telegram page says which computer is
listening. A second session of the same tool set with the same channel name
does not take the messages away from it: it waits, and takes over when the
first session ends, or at once when you ask Claude in that session to take
over. A Claude Code session started without the channel flag still offers
the plugin's tools, but does not listen.

**Approve tool use from Telegram.** If the rule names its people (*Only
these people*, above), the session also sends its tool approvals to them:
when Claude wants to run a tool that needs your yes, the question comes to
the chat, and you answer `yes` or `no` with the short code it shows. The
terminal still asks too; the first answer counts. Answers from anyone not
on the list are ignored, and an answer counts only once, for a question
that is still open. Name only people you would let use your keyboard.
Changing who is on this list needs dashboard sign-in: only you, signed in,
or an app you allowed to [manage palaia](/manage-palaia/) can do it.

**Messages from other agents.** Other AI sessions connected to palaia can
send this session [messages](/agents-messages/), too. When the tool set
has the messenger on, they appear in the Claude Code session as soon as
they arrive, and Claude can answer them in the same conversation. The
sender sees a message as read only once Claude has answered it or marked
it read; until then it shows as delivered.

Good to know:

- **Messages are not kept.** If no session is listening, the message is
  not delivered, and *Recent messages* says so.
- **Approvals need named people.** For a rule open to everyone in the
  chat, the session keeps asking for approvals in the terminal only.
- **Anyone in the chat can give the session instructions.** Route only
  chats where you trust every member as you would trust someone at your
  keyboard.
