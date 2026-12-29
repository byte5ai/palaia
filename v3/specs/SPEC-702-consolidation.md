---
id: SPEC-702
title: Memory consolidation — keep a memory tidy, optionally fully automatic
phase: 7
depends_on: [SPEC-206, SPEC-701, SPEC-111, SPEC-104]
model: opus-5
effort: high
status: ready
---

# SPEC-702: Memory consolidation

## Goal
A memory frays over time: the same fact lands in three notes, imported
notes sit in `imported/<source>/…` instead of where they belong, an old
statement survives next to the one that replaced it, links break. This
SPEC adds a consolidation run that finds such spots, merges, moves,
retitles and marks superseded notes, and — when the user chose it — does
so **fully automatically**, without a review list a human has to work
through (owner, 2026-12-09: "Prüflisten, die ein Mensch abarbeiten soll,
werden früher oder später ein Datenfriedhof … Zumindest optional
vollautomatisch.").

Safety does not come from a human approving each change. It comes from
three things: the model only *decides* (it returns a typed plan and holds
no write tool), plain code checks the plan against hard guards before
anything changes, and every change is journaled with its pre-image and can
be undone.

## The user decides — before anything happens (binding)

Owner, 2026-12-09: "Wann und ob die Konsolidierung läuft, soll der User
einstellen können und muss bei Einrichtung und Migration abgefragt werden,
bevor irgendwas passiert, was der User vielleicht nicht möchte."

1. **No silent default.** A memory starts with consolidation `unset`, which
   behaves exactly like `off`. Nothing in this SPEC changes a note until the
   user has answered for that memory.
2. **Asked at setup.** The dashboard's first-run setup (SPEC-504/605
   onboarding) gets a step that asks, in plain words, whether and when this
   memory is tidied up, and with which model (SPEC-701's detected list).
   The step cannot be passed without an answer; "Nicht aufräumen" is an
   answer.
3. **Asked at every migration/import, before the import writes anything.**
   - Dashboard import: the preview shows the question with the memory's
     current setting preselected; while the memory is still `unset`,
     `suggest` is (`off` without an AI model), with the note that the answer
     becomes the memory's setting. The answer covers this import ("after this import: no /
     suggest only / tidy up automatically") and, when the memory is still
     `unset`, its standing setting.
   - MCP: `<memory>_memory_import_preview` returns the question and its
     options; `<memory>_memory_import_apply` refuses with an explanatory
     error while the memory is `unset` and no `consolidation` argument is
     given. The migration guide (`importers/migration_guide.md`, the
     `palaia-migrate` skill and the docs page) tells the agent to ask the
     user in the user's language before applying, and never to answer on
     the user's behalf.
   - CLI: `palaia import` asks interactively; non-interactive runs need
     `--consolidate off|suggest|auto` and fail without it while the memory
     is `unset`.
   - Large background imports (issue #782) store the answer in the job.
4. **Changeable any time** in the memory's settings; switching to `off`
   stops a running consolidation at the next group boundary.

## Settings (per memory)

| Setting | Values | Meaning |
|---|---|---|
| `mode` | `unset` · `off` · `suggest` · `auto` | `suggest` = today's SPEC-206 MAINTENANCE behaviour (proposals in `review/`); `auto` = this SPEC's automatic apply |
| `after_import` | yes · no | run once when an import finishes |
| `schedule` | off · daily at HH:MM · weekly on a day at HH:MM | standing interval (hub's time zone) |
| `include_human_notes` | no (default) · yes | in `auto`, notes whose last change came from a human (git trailer `Origin: human`, format spec §10) are left untouched unless this is yes; `suggest` may still propose for them |
| `max_changes_per_run` | default 50 | hard cap; the rest waits for the next run |
| `runner` | one of SPEC-701's runners | which model does the judging |

A run can always be started by hand: dashboard button, CLI
`palaia consolidate <memory>`, MCP tool `<memory>_memory_consolidate_run` (write
scope), all honouring `mode` (`off`/`unset` refuse with a pointer to the
setting).

## One run

1. **Find candidates — in the hub, no model, no cost.** Only notes changed
   since the last run, plus their neighbours (linked notes and the top
   search/embedding matches), are looked at; a run over an unchanged memory
   is one query and ends. Candidate groups:
   - exact duplicates (normalised body hash);
   - near duplicates (embedding similarity above a tuned threshold, or same
     normalised title/alias);
   - scattered facts about one entity (several notes whose titles, aliases
     or `[entity]` observations name the same thing);
   - misfiled notes (still under `imported/<source>/` or `inbox/`-style
     paths after an import; folder that contradicts the note's `type`);
   - broken links and orphans (resolution data from SPEC-103/104).
   Groups are bounded (at most 8 notes each, at most 200 groups per run, or
   `max_changes_per_run` when that is more).
2. **Judge — the model, per group.** The runner (SPEC-701) gets one group,
   read-only MCP tools (`search`, `read`, `list`, `build_context`) on a
   dedicated consolidation profile (`/mcp/palaia.consolidation`, a path no
   user profile can take; no OAuth resource; it serves only the live
   short-lived token the hub mints for the run, which reads the one memory
   being consolidated), and must answer with one typed plan
   using the existing operations (`merge`, `move`, `retitle`, `append`,
   `replace_body`, `retire`) plus a reason per operation, or with
   `{"action": "leave"}`. It holds **no write tool**; the hub ignores
   anything but the plan.
3. **Check — plain code, all or nothing per group.** The plan is dropped,
   unchanged and unlogged as an error, if any check fails:
   - every observation, relation and `[source]` line of the notes it touches
     is still present afterwards, or is explicitly carried into a note that
     marks it superseded with a link to its replacement — nothing is lost
     silently;
   - every link that pointed to a moved, retitled or merged note still
     resolves (old permalinks become aliases);
   - it never deletes: `retire` moves a note to `archive/` with
     `status: superseded` and a link to what replaced it;
   - it touches no note outside the group, nothing in `inbox/`, `review/`,
     `meta/` or `archive/`, no note marked `consolidation: locked` in its
     frontmatter, and — unless `include_human_notes` — no note last changed
     by a human;
   - the run stays within `max_changes_per_run`.
4. **Apply — the existing deterministic apply code (SPEC-206 rule 4).**
   Pre-images are written to the run's journal first; every operation is an
   attributed git commit carrying the run id.
5. **Leave what is unclear.** A group the model answers with `leave`, or
   whose plan fails a check, is remembered with the reason and looked at
   again only when one of its notes changes, or once after palaia's
   instructions to the model changed. There is no list for a human
   to work through.

In `suggest` mode steps 1–3 run the same way, and step 4 writes a `review/`
proposal (format spec §8) instead of applying.

## The journal and undo

- One journal entry per run, readable in the dashboard (Memories ›
  Consolidation) and as a note under `meta/consolidation/`: when, which
  model, a one-line summary ("14 merged, 3 moved, 2 marked superseded, 5
  left as they were") and the list of changes, each with its reason.
- The dashboard says each run in the person's language, from its counts: how
  many groups it judged and how many wait, and lists the groups it left with
  the model's reason.
- **Undo per change and per run.** Undo restores the pre-images and the old
  permalinks. When a touched note changed again afterwards, undo of that
  change refuses and says which later change is in the way; it never
  overwrites newer content.
- Events on the bus (`consolidation.run.started|finished|failed`,
  SPEC-201) and a `doctor.finding` when runs keep failing (e.g. the runner
  lost its sign-in).

## Cost control

- Only changed notes and their neighbours are judged; an empty run costs no
  model call.
- With an API-key runner (SPEC-701) a monthly limit applies; when it is
  reached, runs pause and the dashboard says so.
- One run per memory at a time; a run waits for a running import job of the
  same memory to finish.

## Deliverables
1. Settings model + migration of existing memories to `unset`; API, CLI and
   MCP surfaces for reading and changing them.
2. Setup step in the onboarding and the question in all three import
   transports (dashboard, MCP incl. migration guide/skill/docs, CLI), plus
   the job field for #782.
3. Candidate finder, consolidation profile (read-only tools), plan checks,
   apply with journal, undo.
4. Scheduler (after import, interval, by hand), cost limit, events, doctor
   findings.
5. Dashboard: settings, journal with undo, "run now".
6. Docs page (what it does, what it never does, how to undo, what it costs).

## Acceptance criteria
- [x] a fresh memory is `unset`; no consolidation code path writes to it
      (test over every trigger)
- [x] onboarding cannot be finished without an answer; dashboard import,
      MCP apply and non-interactive CLI import refuse while `unset` and no
      answer is given (table-driven test over the three transports)
- [x] check matrix: a plan that drops an observation, a relation or a
      source line, breaks a link, deletes, touches a locked, human-edited
      (with `include_human_notes: no`), `inbox/`, `review/`, `meta/` or
      out-of-group note, or exceeds the cap is rejected and changes nothing
- [x] the model's session has no write tool (profile test) and its free
      text is ignored; only the typed plan is applied
- [x] undo restores pre-images and old permalinks; undo after a newer edit
      refuses without changing anything
- [x] an unchanged memory: a scheduled run makes no model call
- [x] e2e with a scripted fake runner: import with duplicates → `auto` run
      → merged notes, all facts present, links resolve, journal lists the
      changes → undo → original state
- [x] `suggest` mode writes proposals instead of applying (same fixtures)
- [x] real-runner smoke test behind an env flag, excluded from CI

## As built (issue #786)

Where the build differs from or settles what is written above:

- **Code.** `palaia_hub/consolidation/`: `models` (settings, plan, journal
  records), `store` (SQLite `consolidation.db` in the hub's home; a memory
  without a row is `unset`, so existing memories need no migration),
  `candidates`, `prompt`, `checks`, `apply` (journal, undo), `service`
  (runs, triggers, schedule, events), `profile` (the read-only profile's
  guard), `api` (REST), `wiring` (assembly in `serve.py`), `cli`.
- **Profile.** The gateway profile `consolidation` sits next to `curator`
  as a managed model-session profile (`MODEL_SESSION_PROFILE_PATHS`): not
  editable, not offered to clients. `ReadOnlyProfileMiddleware` lists and
  allows only `search`, `read`, `list`, `build_context` (fail-closed for
  every other name); the session token carries read scopes only and the
  session is started with the same four tools allowed.
- **Runner.** `runner: null` uses the model from Settings › Model; a tool
  name (`claude`, `codex`, `agy`, `grok`) runs that AI tool on the palaia
  server; `api` runs the API configured in Settings › Model, with its key
  and monthly limit.
- **Candidates.** Built: exact duplicates, same title or alias, similar
  content (the index's similar-note search, cosine ≥ 0.92), notes still
  under `imported/`, broken links. Not built: grouping by `[entity]`
  observations, folder-vs-`type` contradictions, orphans, and adding linked
  neighbours to a group (only the changed notes and their similar notes
  form groups). Groups hold at most 8 notes. A run ends at its change
  budget, and judges at most as many groups as that budget (one model
  session each), so a model that leaves every group alone cannot start one
  session per note of a large import; the rest waits for the next run.
- **Plan.** The model answers with JSON (`{"action": "plan", "operations":
  [...]}` or `{"action": "leave"}`); `retire` names its replacement as
  `replaced_by`. Free text around it is ignored; an answer without a valid
  plan counts as rejected and the group is left.
- **Checks.** As listed above; "every fact stays" is checked as the union
  of observations, relations and `[source]` lines over the group before and
  after, each with its scope, tags and parenthesized context; a retired
  note counts as keeping what it carries. In `auto` mode a `replace_body`
  must also keep every line of the text it replaces (reordered, regrouped
  and added to is fine): a note of plain prose has no facts to compare, so
  a rewrite that drops text needs a person's approval (`suggest`). Lines
  are compared with their case and counted: a path whose case changes or
  a line written twice that is kept once counts as dropped. Plan
  references are resolved once, before the checks, in the engine's order
  (permalink, path, a title only one group note has); the checks, the
  proposal and the apply all use that resolved plan. Every link written in
  the memory that leads to a group note today must lead to it afterwards,
  resolved the way the vault resolves links (permalink, alias, title, path
  suffix), with the vault's own resolver, so an exact path wins over a
  longer path that ends the same way. A rename keeps the old title as an alias, a move or retire the
  old path. In `auto` without `include_human_notes`, only a note whose last
  commit palaia wrote itself (it carries `Palaia-Operation` and not
  `Origin: human`) counts as a machine's; any other last commit — `Origin:
  human`, or a person's plain `git commit` in a synced vault — is a
  person's. Edits made outside palaia are committed as a person's at the
  start of a run; if that fails, the run changes nothing and the next run
  tries again. A group with a note whose history cannot be read is not
  judged and waits for the next run.
- **Budget.** A plan that passes every check but has more operations
  than the run may still make is not rejected: the group waits for the
  next run with room for it (issue #1095).
- **Seen.** A run remembers as looked at only the versions its scan saw
  and what its own changes wrote (while the note still is that); a note
  created or edited by someone else during the run is looked at next run.
- **Apply.** `retire` reuses the curator's new `supersede` operation
  (`status: superseded`, `superseded_by`, moved under `archive/`). Commits
  are attributed to `palaia-consolidation` with the run id as session.
  Every note of the group must still have the checksum and the path it
  had when the model judged it (a note moved meanwhile, even unchanged,
  was checked at another place), and every write states the checksum it
  expects; a note changed meanwhile defers the group to the next run.
  Each operation is journaled with its pre-images before its first write
  and its progress after each write, taken from that write's own result
  (also when only its git commit failed), never from reading the note
  again. A group's operations stay pending until the whole group is
  applied: a failure rolls back every step, and a stop anywhere in the
  group is rolled back step by step when the hub starts again. Recovery
  restores a note the journal did not catch up with only when the file is
  byte for byte what the run's own last commit wrote (a note edited since,
  also in an editor while the hub was stopped, is left, with a
  `doctor.finding` `consolidation-interrupted`). Undo writes the stored
  pre-image back unchanged (frontmatter comments and formatting included),
  with the checksum the journal recorded, so an edit made while it runs is
  kept; when one of its writes fails, the notes it already restored are
  put back, so a merge is never left half undone. Undoing a move takes two
  writes (the path, then the text): the state between them is journaled
  before the first, and a note found exactly there by path and checksum is
  finished from it, at the next start or when undo is run again. A
  finished undo is closed (`undone_at` set, `pending` off) in one
  transaction.
- **Memory identity.** Runs, the after-import timer of one-shot MCP
  imports, undo and recovery are bound to the memory's durable identity
  (its first git commit, which carries a random `Palaia-Vault-Id`
  trailer): a memory closed and created anew under the same name is never
  changed, run on or undone by the earlier memory's runs.
- **Suggest mode** writes one `review/consolidation-<run>-<n>.md` proposal
  per group in the curator's plan format (a merge becomes `append` plus
  `supersede`), so the curator's apply pass executes it once approved.
  Proposals are not undone from the journal; they are decided in the review
  queue. Each step of a proposal is written from the state the steps before
  it leave (the simulation the checks ran), and the plan carries
  `expected` checksums and `expected_paths`: the curator's apply writes
  nothing when a note changed or moved after the proposal was made, and
  after each step expects what that step's own writes returned.
- **Triggers.** Dashboard "Run now", `POST /api/vaults/<m>/consolidation/run`,
  the MCP tool `<memory>_memory_consolidate_run`, the schedule (checked every
  minute, each slot once, in the hub's local time with its daylight saving
  rules read at every tick), the end of an import job (its answer, else the
  memory's `after_import`), and for one-shot MCP import batches 60 seconds
  after the last batch. `palaia consolidate <memory>` and `palaia import`
  run outside the hub: they leave a request in the store that the hub's
  next tick (within a minute) starts. Switching the mode after a run was
  asked for (also while it waits for an import) stops it before its next
  group. A run waits at most six hours for an import into its memory; when
  the import still writes then, the run stops visibly and changes nothing.
  An import answer that arrives while a run of the memory still waits for
  that import decides that run (`off` stops it, `suggest`/`auto` set its
  mode); one given while a run is already judging runs after it, in the
  mode the answer names. A memory created under the name of an earlier one
  starts unanswered.
- **Surfaces for the setting.** Dashboard (setup step, import screen,
  Memories › Consolidation), REST, CLI (`palaia consolidate <m> --mode`,
  `--runs`, `--undo <run>`, `palaia import --consolidate`). Over MCP a
  memory's tools take the user's answer with an import (`consolidation`)
  and start a run; changing the standing setting, listing runs and undo are
  admin tools (SPEC-703, `hub:admin`): `palaia_memory_consolidation_status`,
  `_set`, `_run`, `_runs`, `_undo`, `_undo_change`, and
  `palaia_memory_import` takes `consolidation` too.
- **Limits.** A model session that reports its usage limit stops the run
  (`stopped`), the memory shows "paused" until a session runs again, and
  the unjudged groups wait for the next run. Three failed sessions in a row
  fail the run; three failed runs in a row raise the `doctor.finding`
  `consolidation-failing`.

## Non-goals (this SPEC)
- Rewriting the wording of single notes for style.
- Asking the user about unclear groups through the chat client (possible
  later via Smart Nudges, docs/nudges.md).
- Consolidating across memories.
