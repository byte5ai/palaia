---
title: Agent rules
description: Write the rules your AI agents must follow once, in palaia. Every app gets them at the start of each session, and your AGENTS.md and CLAUDE.md files stay in sync on every computer.
---

You tell your AI agents the same things again and again: commit messages in
English, never push to main, run the tests before you say you are done. With
**Agent rules** you write them once, in the palaia dashboard. Every AI app
you connect gets them at the start of each session, without being asked.
The instruction files your apps read, such as `AGENTS.md`, `CLAUDE.md` and
`GEMINI.md`, are written in palaia too and kept the same on every computer.

## What palaia promises

- **Only you change a rule.** Changing a rule, an agent text or a hook needs
  your dashboard sign-in, or an admin tool that first shows you exactly what
  will change. An agent can read its rules; it cannot write them.
- **Every change is a version.** Each rule and each text keeps its history,
  with who changed it and when, and you can go back to any version.
- **Each app gets its rules once per session**, in the way that app actually
  reads them, and never more than it takes in at once. palaia checks every
  change against that limit and tells you which app and project would go
  over.
- **Your own text stays yours.** In an instruction file, palaia writes only
  inside its own marked block. What you wrote around it is never touched,
  and if you edit palaia's block by hand, palaia reports it and leaves it as
  it is until you decide.
- **Nothing happens on a computer until you set it up there.** palaia
  changes no file and adds no hook on a computer before you ran
  `palaia agents setup` on it, and you can stop it per computer at any time.

## Write your rules

Open **Agent rules** in the dashboard. A rule is one instruction, up to
1,000 characters. For each one you choose:

- **For which apps**: every app, or only some (for example only Codex).
- **For which project**: every project, or one. A project is a repository,
  recognised by its git remote, or by its folder if it has none. Add your
  projects on the **Projects** tab.
- **Always, or in a situation**: an *always* rule is sent whole. A
  *situational* rule takes one line, says when it applies and what to look
  up in palaia's memory first, for example "Before a release: look up the
  release checklist". Use it for long procedures: they stay in your memory,
  and the agent reads them when it needs them.
- **A reason and a review date**, if you like. A rule past its review date
  is marked on the page.

When two rules disagree, the more specific one wins: a rule for one project
in one app comes after a rule for every app, and the agent reads it last.
A rule can also **replace** a less specific one: "Answer in German" for one
project can replace "Answer in English" there, while every other project
keeps the general rule.

Already have rules in a file? Paste it under **Import from text**: palaia makes one
rule per bullet point or paragraph, shows you the list, and adds them only
when you confirm.

The preview on the page shows exactly what an app gets for a project, and
how long it is.

## How each app gets them

| App | How the rules arrive |
|---|---|
| Claude Code | at session start, through its hook (or in `CLAUDE.md`, if you prefer) |
| Codex | at session start, through its hook (or in `AGENTS.md`) |
| Gemini CLI | at session start, through its hook (or in `GEMINI.md`) |
| Antigravity | at session start, through its hook (or in `GEMINI.md` or `AGENTS.md`) |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio and other connections | a short summary of the general rules in the server's instructions, and every rule that applies with the `rules_briefing` tool |

The first four apps run on your computer and need the `palaia` program
there (see below). The others read no files on your computer. For them there
are two ways:

- **A short summary when they connect.** The instructions palaia sends then
  contain your *always* rules for every app and every project, as many as
  fit, and ask the agent to fetch the rest. You can switch this off on the
  tab **How each app gets the rules** with **Send the rules for every app
  when an AI app connects**; the instructions then contain no rules.
- **The `rules_briefing` tool.** It returns every rule that applies, also
  the situational ones and those for one app or one project.

Whether an app follows the server's instructions is up to that app.

If an agent still starts without its rules, tell it once: "Get your rules
from palaia." The palaia skill tells it the same.

## Keep AGENTS.md and CLAUDE.md in sync

On the **Agent files** tab you write a **global agent text**, for every
session, and on the **Projects** tab one text per project, each up to 8,000
characters. On each computer
you set up, palaia writes them into the files each app reads:

| App | For every session | In a project you registered |
|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` |
| Codex | `~/.codex/AGENTS.md` | `AGENTS.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` |
| Antigravity | `~/.gemini/GEMINI.md` or `~/.gemini/AGENTS.md` | `AGENTS.md` or `GEMINI.md` |

palaia's text sits between two marker lines:

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Everything outside them is yours. A file palaia creates in a repository is
kept out of your commits: palaia lists it in that repository's local
exclude file, never in `.gitignore`.

If a block was edited by hand or removed on a computer, palaia leaves it as
it is and shows it on the **Computers** tab. You decide on that computer:

```
palaia agents diff
palaia agents resolve ~/.codex/AGENTS.md --take-palaia
palaia agents resolve ~/.codex/AGENTS.md --keep-mine
```

`--take-palaia` writes palaia's version back; `--keep-mine` keeps yours and
pauses palaia for that file until you take palaia's version again.

## Hooks for every app

On the **Hooks** tab you add commands that your apps run at fixed moments:
when a session starts, before or after a tool runs, when the agent stops.
palaia sets each hook up for every app you choose that has that moment, in
that app's own format.

A hook is a command that runs on your computer, so **each computer runs a
new or changed hook only after you approved it there**:

```
palaia agents approve
```

shows each waiting hook with its command and asks you. Until then, the
version you approved before keeps running, or none.

Codex also runs a hook entry only after you trust it in `/hooks`, and asks
again when the entry changes:

- **palaia's own entry**, which brings the rules at the start of a session,
  stays the same when your rules, texts or hooks change. You trust it once
  per computer.
- **The entry of each of your own hooks** changes when you approve a new
  event, tool filter, command or timeout for it. Codex then asks you again,
  and does not run the hook until you trust the new entry.

## Set up a computer

First install the small `palaia` program and sign the computer in: in the
dashboard, open **Settings › Devices** and, under **Add a device**, copy the
line for the computer's system into its terminal. Then run:

```
palaia agents setup
```

It finds the apps on that computer and asks for each one whether the rules
come by hook or in the file, whether palaia may write the agent text, and,
for every instruction file that already exists, whether palaia may add its
block. Register a repository for its project text with:

```
palaia agents repo add ~/code/my-project
```

For an app that gets its rules by hook, palaia also brings the files up to
date when a session starts, if the last sync was more than ten minutes ago.
Otherwise, and whenever you like, run
`palaia agents sync`, by hand or from your own scheduler;
`palaia agents status` shows each file and hook with its state. `palaia agents remove` takes out everything palaia
added on that computer.

To stop palaia on a computer without going to it, use **Stop on this
computer** on the **Computers** tab: at its next sync palaia takes its
blocks and hooks out there, and the computer gets no rules, files or hooks
until you choose **Resume**. Then run `palaia agents sync` on it once, to
set everything up again. Stopping also removes your approvals there, so
approve your own hooks again with `palaia agents approve`.

## Let your AI manage the rules

With the admin tools on, an AI app can list, add, change and remove rules,
projects and hooks for you, write the agent texts, and import rules from
your old notes. It can bring back an earlier version of a rule or an agent
text, but not of a project or a hook. Each change shows you first what will change, and waits for your
confirmation. See [Let your AI manage palaia](/manage-palaia/).
