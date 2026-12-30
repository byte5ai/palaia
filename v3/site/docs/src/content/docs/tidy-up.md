---
title: Tidy up your memory
description: How palaia merges duplicates, files imported notes and marks outdated ones, what it never does, and how to undo it.
---

A memory frays over time. The same fact ends up in three notes, imported
notes stay in `imported/<source>/` instead of where they belong, and an old
note says something a newer one contradicts. palaia can tidy that up for
you. It only does so after you said whether and how, for each memory.

## You decide, per memory

palaia asks in four places, and changes nothing until you answered:

- when you set palaia up (the **When to tidy up** step),
- on the Overview: without a model it says palaia doesn't tidy up yet,
  with **Set up** (which opens **Set up tidying**) and **Don't tidy up**;
  after that answer it says nothing more. With a model, it names each
  memory without an answer to when to tidy up and leads to that step.
  Memories palaia can only read never count,
- before every import (the dashboard's import screen, your AI in the chat,
  or `palaia import` on the command line),
- any time under **Memories › Tidying up**.

There are three answers:

| Answer | What happens |
|---|---|
| **Don't tidy up** | palaia never changes your notes on its own. |
| **Suggest changes for me to approve** | palaia proposes what to do; each proposal waits under **Memories › Needs review** until you approve or reject it. |
| **Tidy up automatically** | palaia makes the changes itself and lists every one of them in the journal, where you can undo it. |

You also choose when: after every import into the memory, every day or
every week at a time you pick, or only when you press **Run now**. Your AI
can start a run too when you ask it to (`<memory>_memory_consolidate_run`), and on
the command line `palaia consolidate <memory>` does the same.

Times are in the time zone chosen under **Settings › Time zone** (without a
choice, your palaia server's own) and follow daylight saving. A run
that comes up while an import into the memory is still running waits for
it, and the answer you gave for that import decides first: with "don't
tidy up" the waiting run stops, with "suggest" it only suggests. If the
import still runs after six hours, the run stops without changing anything.

## What a run does

palaia looks for notes that belong together: exact duplicates, notes with
the same title, notes with very similar content, notes still under
`imported/` and links that lead nowhere. It only looks at notes that changed
since the last run, so a run over a memory that did not change costs
nothing.

For each group, an AI model judges what to do. It can propose to:

- **merge** two notes into one (every fact and link of both is kept),
- **move** a note into the folder where it belongs,
- **rename** a note,
- **add** a missing line to a note,
- **rewrite** a note's text, as long as every fact, link and source stays;
  on its own palaia only reorders and adds, a rewrite that drops text is
  always a suggestion for you to approve,
- **mark a note as superseded** by a newer one.

The model only reads; it cannot write anything. palaia checks every
proposal in plain code before it changes a note and refuses it when it
would lose a fact, a link or a source, break a link to the note, touch
something outside the group, or go into `inbox/`, `review/` or `meta/`.
What the model leaves alone it is not asked about again until one of those
notes changes.

## What it never does

- **It never deletes a note.** A merged or outdated note is marked
  `superseded` and moves to `archive/`, with a link to the note that
  replaces it. Links to the old note keep working.
- **It doesn't touch notes you wrote yourself.** A note a person edited
  last stays as it is, unless you allow it under **Memories ›
  Tidying up**. That includes edits you commit yourself with git: only
  a note palaia itself changed last counts as palaia's. A note with the line `consolidation: locked` in its
  header is never changed.
- **It doesn't touch quick entries that wait to be filed.** Entries under
  **To file** are filed by palaia's background process, see
  [Your memory](/memory/).
- **It makes at most 50 changes per run** (you can set from 1 to 500), and
  asks the model about at most 200 groups, or as many as the changes you
  allow if that is more. The rest waits for the next run, also a group
  whose changes don't fit what is left of a run.
- **It never writes over a newer edit.** If you or one of your apps change
  a note while palaia looks at it, palaia leaves the note and looks again
  next time. A suggestion you approve later is not applied if one of its
  notes changed in the meantime.

## The journal and undo

Every run appears in the journal under **Memories › Tidying up**, newest
first, with how many groups palaia looked at and how many wait for the next
run. A run that changed something is also a note in `meta/consolidation/`.
**Show details** lists each change and what stayed as it was, both with the
model's reason. **Undo** reverts one change or the whole run.

palaia undoes a change only if nobody edited the note since. If you or an
AI app changed it afterwards, the undo is refused and tells you which later
change is in the way, so nothing you did later is lost. An undo puts each
note back exactly as it was, comments in its header included, and either
restores every note of a change or none of them.

## Which model, and what it costs

A run uses the model you chose under **Settings › Model** (see [AI tools on
your server](/ai-tools/)); a memory can also use a model of its own. Without
a model, nothing is tidied up, whatever you answered. With an API key, the
monthly spending limit you set there applies: when it is reached, runs pause
until the next month and the journal says so. Each group of notes is one
short model call; an unchanged memory makes none.

When the chosen model can't work (the AI tool is signed out or no longer
installed, palaia can't run it safely on this server, or the API key reached
its monthly limit), the Overview says **palaia can't tidy up right now**,
with **Fix**.
