---
id: SPEC-707
title: Crash-safe state changes — one mechanism for every save
phase: 7
depends_on: [SPEC-003, SPEC-604, SPEC-705]
model: opus-5
effort: high
status: in-progress
---

# SPEC-707: Crash-safe state changes

## Goal
Four review rounds before the rc16 test build kept finding the same defect
in different places (issue #981): an operation interrupted or failing at
one step — disk full, read error, process killed, power cut, two requests
at once, a damaged or hand-edited file — leaves state half-written, loses
data, or keeps a right that was not granted. Each round fixed the reported
places, and the next found the pattern elsewhere.

The owner decided (2026-12-13) not to fix the 23 remaining cases one by
one, but through one shared mechanism every state change in the hub uses.
The device program (`v3/device/`) gets the same for its own files.

## Fixed design points (do not weaken)
- **Write aside, verify, publish atomically.** A new version is written to
  a temp file in the target's folder, synced, read back and parsed as the
  reader will parse it, renamed into place, and the folder synced. A
  failure before the rename leaves the old version; nothing reads a
  half-written file.
- **Several parts change together or not at all.** A change that touches
  more than one file (`config.yaml` and the generation record; a push
  target and its token; a job marker and its notes) is one
  `Transaction`: the last published version of every part is kept (hard
  link) until the commit point, and any failure or cancellation before it
  puts every part back. A process end or power cut is rolled back at the
  next start from a journal, before anything reads the state.
- **Non-file parts are journaled before they are made.** A database row,
  a running container, a mounted endpoint: recorded in the journal with
  its kind before the change, undone in-process by the caller's undo step
  and at the start by the area's registered undo handler (idempotent).
  In-memory state (live mounts, OAuth rights) changes only on commit, or
  is restored by the transaction's undo steps — never left ahead of disk.
- **One lock per state object.** A change holds the object's lock from the
  read that decides until publish or rollback; parallel changes never
  decide from the same old state.
- **Missing, unreadable and damaged are different.** Missing applies the
  default. Unreadable (an I/O or permission error) concludes nothing and
  changes nothing — it is never "empty". Damaged (invalid UTF-8 or JSON,
  wrong types, contradicting fields, a link or special file where a file
  belongs) locks the object with a plain message: what is wrong, that
  palaia changes nothing in it, and how to fix it. Nothing writes over a
  damaged file.
- **No link following.** State files are opened with `O_NOFOLLOW` and
  never written through a link; a pipe or device at a state name is
  damage, never opened blocking. The device program binds every mode, ACL
  and removal to a handle it opened without following links.
- **Clean up only what this change created.** Rollback removes files and
  resources the attempt created, never ones that existed before (kept
  volumes, backups with the same second stamp, occupied secret names).

## The mechanism (`palaia_hub.state`)

| Piece | What it does |
|---|---|
| `fs` | The disk steps: `write_new`, `verify`, `link_old`, `publish`, `remove`, `fsync_dir`, `write_file` (one stand-alone file), `read_bytes` (no links, no pipes; missing → `None`, read error → `StateUnreadable`, anything else → `StateDamaged`) |
| `Transaction` | Collects parts (`write`, `delete`, `intent`, `on_rollback`, `on_commit`); `commit()` runs: journal (prepared) → stage + verify → keep old versions → sync folders → publish → sync folders → journal (committed) = commit point → tidy up |
| `recover(root)` | At the start (`palaia serve`, before `config.yaml` is loaded): a prepared journal is undone (old versions back, created files removed, intents undone), a committed one tidied up. A damaged journal or a failing undo stops the start with a plain message |
| `StateFile` | One state object: its file, its lock, `load` (default / unreadable / damaged + lock), `save`, `stage` into a transaction |
| `lock_for(key)` | The process-wide lock of a state object, usable from threads and from the event loop; a cancelled waiter never holds it |
| `faults` | Every disk step calls `faults.point(step, path)` first; production installs nothing |
| `harness.run_matrix` | The shared fault-injection test harness (below) |

Journal: `<home>/.palaia-state/journal/<id>.json`, owner-only, names
every part relative to the hub home. Temp files: `.<name>.<id>.palaia-tmp`;
kept versions: `.<name>.<id>.palaia-old`.

A SQLite database is one state object with its own atomic commit. A change
that spans a database and files journals the database part as an intent
before writing it, so either both stand or both are undone.

## Fault-injection harness
`run_matrix(workdir, Scenario(setup, operation, observe, handlers))`:
1. reads the starting state as a fresh process would (`before`), runs the
   operation undisturbed and reads the result (`after`), counting every
   disk step;
2. for every step and every mode — `error` (ENOSPC, in-process rollback),
   `crash` (process end, disk keeps what was written), `power-cut` (disk
   keeps only what was synced: file content as of its last `fsync`, folder
   entries as of the folder's last `fsync`) — builds the start state anew,
   fails that step, restarts (`recover` + fresh read), and requires
   `before` or `after`, `before` for an error before the commit point, and
   no temp file, kept version or journal left.

The harness is shown not to be circular: the same matrix fails a change
that writes its files one by one (`tests/state/test_transaction.py`).

**Code the Python harness cannot drive.** `run_matrix` runs Python
operations in the test process; it cannot fail a step inside the Go device
program or the installer's shell script (`deploy/get-palaia.sh`, the fresh
start; the restore it documents is Python, `palaia restore`, and runs
under `run_matrix` in `server/tests/backup/test_restore_crash_safe.py`).
Those parts count as covered when their own tests do what the
matrix does: fail each write step in turn, with an error and as the end of
the process, then start again (run the program or script anew) and check
that the state is the last consistent one. For the device program that is
its `state.Fault` hook (`device/internal/state/faults_test.go` for the
sign-in record, `device/internal/devca/save_test.go` for the device CA,
whose three files are written aside and published with `ca.json` last);
for the fresh start, the step gate of the fake commands in
`server/tests/deploy/test_get_palaia_sh.py`
(`test_a_fresh_start_failed_or_cut_off_at_any_step_loses_nothing`). A new
write step in either place gets such a test in the same change.

## Deliverables
1. Core: `palaia_hub.state` (above), `recover` in `palaia serve`, the
   harness, and their tests (`server/tests/state/`).
2. Area migrations, each in its own PR, each operation with a
   `run_matrix` test:
   - backup, fresh start, restore — #952 #963 #977 #982 #983 #984 #985
   - profiles, OAuth, generations, secrets — #964 #970 #986 #987 #988
     #989 #990 #991 #992 #1001 #1002
   - mounts — #1003 #1004
   - import jobs — #998 #999 #1000
   - device program (Go, `v3/device/internal/state`) — #993
   - marketplace — #994 #995 #996 #997 (after #752, which changes
     `market/install.py`)
3. `vault/atomic.py` stays the vault engine's primitive (SPEC-003 kill
   test); `profile_generations._write_atomic` is replaced by `state.fs`.

## Acceptance criteria
- [ ] every sub-issue of #981 closed through this mechanism, not a single
      patch
- [ ] every migrated operation has a `run_matrix` test over all steps and
      all three modes, plus a restart, proving the last consistent state
- [ ] a damaged state file locks its object with a plain message and is
      never overwritten (tests per store)
- [ ] parallel changes of one object are serialised (tests per area where
      #991-style races were found)
- [ ] full suite and `just lint` green

## Non-goals
Distributed transactions across machines; making third-party files the
person edits by hand (the compose file, SPEC-604's `replace_file_bytes`)
transactional; backups taken while a change runs are consistent per store
as SPEC-604 already defines (a journal inside a backup is undone on the
restored hub's first start, which is the right result).
