---
title: Edit in Obsidian
description: Your memory is a folder of Markdown files in a git repo — so you can open it in Obsidian. Here's how to read it from a hub on your network, and how to edit it when palaia runs on your own machine.
---

palaia stores every memory as plain Markdown files in a git repository — not
inside a database only palaia can read. That is what lets you open your memory
in [Obsidian](https://obsidian.md) (or any Markdown editor) and edit the same
notes your AI tools do. Nothing is exported or copied: you are editing the
real files.

There are two ways to work with your memory by hand, and palaia is built for
both:

- **The default path — the dashboard.** **Memories** in palaia's dashboard
  (for example `http://palaia.local:8420`) reads and shows your notes in the browser, wherever
  the hub runs. Nothing to install. This is covered on [Your memory](/memory/).
- **The power path — Obsidian.** Open your memory as an Obsidian library:
  a copy that git brings to your machine for reading, or, when palaia runs
  on that machine, the real folder for editing. This page is about that
  path.

## The normal setup: hub on your network, Obsidian on your machine

palaia earns its keep as an always-on hub — a shared memory that every AI tool
and every device reaches at one endpoint, the way Home Assistant sits on your
network. So it almost always runs on a **separate box** (a NAS, a homelab
server, a Raspberry Pi), not on the laptop you happen to be typing on. Obsidian
runs on that laptop.

Obsidian only opens **local** folders, and palaia deliberately does **not**
expose that memory as a network drive — that would work against its local-first,
files-are-the-source-of-truth design. The bridge is **git**, which is exactly
why palaia makes every memory a real git repository with attributed
auto-commits.

The shape of the setup:

1. **Have palaia copy the memory to a Git repository.** In the dashboard,
   **Settings › Backups › Copy notes to Git** copies a memory's notes and
   their history to a private repository you own, for example on GitHub
   (see [Copy notes to Git](/backup-restore/#copy-notes-to-git) for the
   steps). It copies whenever you press **Copy now**, and with every
   scheduled backup.
2. **Clone that repository to your laptop and open it in Obsidian** —
   `Open folder as vault` on the cloned folder.
3. **Install the [Obsidian Git](https://github.com/Vinzent03/obsidian-git)
   community plugin** and point it at the clone. Set it to pull on startup
   (or on an interval), so palaia's newest notes come down to you.

**This copy is for reading.** It goes one way, from palaia to the
repository; palaia never takes changes from it. An edit you commit there
does not reach palaia, and once the branch has a commit that did not come
from palaia, palaia stops copying to it rather than overwrite anything. So
turn off Obsidian Git's commit and push for this clone. To change a note,
ask one of your AI tools, or run palaia on the machine you edit on (next
section).

## The shortcut: palaia on the same machine as Obsidian

Running palaia on the very machine you edit from is uncommon — a hub that only
serves the one laptop it lives on gives up most of what palaia is for (always
on, reachable from your phone and your other tools). But if that is your setup,
skip git entirely: the memory is already a local folder.

1. Find the memory's folder. palaia lists every memory with its folder in
   `vaults.yaml` in its data folder; on the usual setups it is
   `vaults/<name>` inside that data folder. A memory you created with the
   **Folder** option is in the folder you chose, which Settings › Backups
   also names.
2. In Obsidian: `Open folder as vault` → choose that folder.

Edit freely — palaia watches the folder and re-indexes a changed note within
moments, and still auto-commits every change to git in the background, so you
keep the same browsable history.

## Good to know

- **Editor state stays out of your history.** palaia's memory `.gitignore`
  ignores Obsidian's own `.obsidian/` workspace files (and `.trash/`), so
  Obsidian's constantly-rewritten config never becomes a commit in your memory
  history and is never mistaken for a note you wrote.
- **It is not a second backup.** Having a clone on your laptop is convenient,
  not protective — a real backup is a separate, restorable copy. See
  [Back up & restore](/backup-restore/).
- **Formatting.** palaia and Obsidian share the same Markdown dialect
  (`[[wikilinks]]`, tags). Obsidian-specific extras render fine in Obsidian; palaia
  reads the plain Markdown underneath.
