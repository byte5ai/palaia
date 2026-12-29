---
id: SPEC-304
title: Marketplace v1 — install flows, add-on lifecycle, marketplace MCP App
phase: 3
depends_on: [SPEC-302, SPEC-303]
model: sonnet-5
effort: high
status: ready
---

# SPEC-304: Marketplace v1

## Goal
The P3 pillar's first shippable slice: browse (SPEC-303's merged model:
the curated index with palaia's official add-ons, and manual entries; the
official MCP registry is no source since the owner decision of 2026-12-12,
see SPEC-303),
install with one click, configure through a generated form, see health and
updates — in the dashboard AND as a marketplace MCP App. "Like Home
Assistant's add-on store."

## Deliverables
1. Install flows per entry kind, each landing in existing machinery:
   - `remote` → creates a SPEC-302 `http` upstream (secret prompts from
     `config_schema`, values into the secret store, never echoed back);
   - `container` → amended by [ADR-008](../decisions/008-addon-container-runtime.md):
     the add-on supervisor (its own container, the only palaia component
     with the docker socket) pins the declared image to its digest, runs it
     as a long-running MCP server over HTTP on the port the entry's
     `container` block declares, with its env and secrets and only its own
     volume at `/data` (no server folders), then the hub connects it as a
     SPEC-302 `http` upstream marked `stateful`: each client session with
     palaia keeps one session to the add-on, so what a call leaves behind
     (the browser's open page) is there for that client's next call, and a
     session the add-on lost by restarting is renewed on the next call
     (#493); Docker restarts it on crash; uninstall removes container and
     network, and keeps the volume unless the owner chooses to delete it
     (amendment 2026-12-23 below). An entry whose `container` block declares
     `web_port` has a screen (VNC over a WebSocket, #493): the Installed
     list offers "Open screen", and the dashboard's own VNC client shows it
     through the hub's relay (`/api/market/installed/{key}/screen`, session
     plus one-time ticket). `memory_mb` (128 to 4096) is the memory limit the
     add-on needs; without it, the limit is 1 GiB (#1351);
   - ~~`stdio` command entries → SPEC-302 `stdio` upstream~~ (withdrawn
     2026-12-12 with the registry, SPEC-303: no marketplace entry names a
     package for a runner to fetch and start; a stdio server is still
     connected directly through SPEC-302);
   - `skill`/`mcpb` → hand off to the connect page (SPEC-207's skill panel /
     SPEC-306's bundle download) — the marketplace lists them, it does not
     reinvent their delivery.
2. Config UIs generated from the entry's `config_schema` (JSON Schema
   subset: string/number/boolean/enum/secret — fixed here; a `secret` field
   writes to the secret store by name). Jargon-free labels come from the
   schema's `title`s; the form renderer is one shared component.
   **Ordered list** (2026-12-23): a string property with
   `"format": "ordered-list"` and
   `"options": [{"value", "title", "description"?, "secret"?}]` is a choice
   of several options in an order (Finance's market data services). Its
   value stays one comma-separated string of option values in that order,
   which is what the add-on reads; the hub stores it as `a, b, c` and
   refuses a value that is not an option or is chosen twice. `secret` names
   the property of the key that option uses, or lists several (a key and its
   secret, 2026-12-24), so the form shows those fields next to its choice; a
   hub without ordered lists (rc23 and older) shows the setting as text and
   ignores `options`. Unticking an option drops what was typed since the form
   opened into the fields no ticked option uses any more (a plain field goes
   back to its value from before); a field another ticked option shares keeps
   it, and a stored key stays until the owner removes it. An install sends
   only the plan's fields the form shows and the defaults of the others, and
   never an empty secret or number. Titles, descriptions and option texts come in the
   owner's language (SPEC-303, amendment 2026-12-23).
3. **Consent screen before every install** (dashboard-only, per §5.7's
   "security-sensitive administration stays dashboard-only"): shows kind,
   source, `verified` flag, declared permissions, and — for containers —
   the image pinned to its digest (ADR-008); the confirm button names the action ("Install and
   connect"). An unverified/manual entry gets a visibly stronger warning.
   The consent token is bound to the hash of what would run (the address or
   the pinned image), the declared permissions, which `config_schema`
   fields are secrets or folders (rc16 review, for every installable kind) and
   who stands behind the entry (`provenance`, `verified`, `maintainer`; rc24
   review). Translated texts are not part of it;
   an install whose plan changed in between is refused with 409. A refused
   install carries a `code` next to `detail`: `plan_changed`, or `kept_data`
   for data of another add-on or of nobody known (final rc24 review); only
   `plan_changed` replaces the plan on screen, any other refusal shows its
   message and keeps what was typed. The consent screen
   renders target, permissions and the form from that plan, not from the
   list entry; the plan, the consent and the update preview carry `entry`,
   the listing they were made from, and the origin mark, the "not reviewed"
   notice and the texts come from it alone.
   **Amendment 2026-12-28 (owner decision).** Before an install the screen
   shows only what the owner has to know or fill in: where the add-on runs or
   connects to, its permissions and the fields `config_schema` requires.
   Optional fields keep their defaults and are changed after the install; the
   add-on goes into the standard tool set, and tool sets are asked for only
   when there is no standard one. palaia's own add-ons are the normal case and
   carry no mark; a listed or hand-added entry names its origin, gets the "not
   reviewed" warning and shows the pinned image or the whole address. For
   palaia's own add-ons the image, pinned by the signed catalog, is shown only
   when it changed while the screen was open. It shows a changed plan again (typed secrets cleared) before
   it installs. Title, mark and panel show the same plan. An answer counts
   only for the open panel that asked for it: closing the panel before the
   consent came installs nothing, and a late answer changes nothing in a
   panel opened since.
   Browse says in plain words what it offers and how to add a tool by hand
   (an AI app allowed to manage palaia, SPEC-703), in the dashboard's five
   languages (issue #718).
4. Update surface: `addon.update_available` event (curated index version vs
   installed), one-click update for containers after the owner confirmed
   the newly pinned image (ADR-008), dashboard badge. No auto-update in v1.
   When an update fails, its dialog stays open with the reason and a fresh
   preview. When that preview fails too, both reasons stay, the used consent
   token is not sent again and the button asks for a new preview.
   **Settings after install** (#844): `POST /api/market/installed/{key}/settings`
   takes new values for the fields of the installed version's form (kept in
   the install record), validated like an install, and the form's required
   fields keep a value; the dashboard sends only the fields the owner
   changed (#1092); a secret left empty keeps
   its value and a replaced one goes under a new name, the old one deleted
   after the commit. A container add-on restarts with them and keeps its
   volume; a remote add-on's server gets the new headers and key. Crash-safe
   like an update (pending change in the record, rollback to the previous
   settings, settled at the next start). The dashboard's "Settings" action
   on an installed add-on reuses the install form; the admin tool is
   `palaia_addon_settings`. An add-on palaia keeps a sign-in for needs the
   owner's session (like uninstall, #1054).
5. Marketplace MCP App (§5.7 table): browse/search as a card grid inside
   the client, detail view; **Install itself always deep-links to the
   dashboard consent screen** — the app never performs the install (same
   security rule as #3). Shares the SPEC-208 app shell; plain-text
   fallback lists top results.
6. Lume adherence for all dashboard screens (normative source
   `v3/docs/design/lume/`, serif only for memory content — none here).

## Amendment 2026-12-23: removing keeps data; what the Installed list says
Owner decisions after the second review of the Add-ons page.

- **Remove keeps data unless the owner chooses to delete it.**
  `DELETE /api/market/installed/{key}?delete_data=true|false` (default
  `false`). The container and its network go either way, and so do the keys
  and secrets the install stored (a new install asks for them again); the
  add-on's volume stays unless `delete_data`. Installing the same add-on
  again uses it again. `installed_at` names the installation the owner saw:
  409 when the add-on was installed anew since, and nothing is removed;
  required with `delete_data=true` (rc24 review).
- **Whose data it is.** The volume is named by the add-on's key, which
  several entry ids share (`acme.tool`, `acme-tool`), so the name decides
  nothing. One rule says whether a listing is the add-on that left the data
  or runs on it (`is_same_addon`, used for the offer of an update, the update
  and the takeover of kept data): the same entry id, and for palaia's own
  add-ons its official catalog, which may move them to another image; for
  everything else the same source (`provenance`) **and** the same image
  repository, whatever its version. An
  add-on recorded as `curated` by rc23 or earlier with an image of palaia's
  own counts as official. An install that would mount data of another
  add-on, or data nobody is recorded for (left behind by an earlier
  version, or the lists were lost), is refused with 409 before anything
  starts; the message names the data and where to delete it. Data nobody is
  recorded for is then listed as kept data with an empty `entry_id`, so it
  can be deleted; it is never handed out. When the supervisor cannot say
  whether there is data, the install is refused with 503, unless the kept
  data is known to be the add-on's own. An update to an entry that is not the installed add-on
  by the rule above is refused with 409 and not offered: it would get the
  data and the keys. Install, removal and deletion of the data under one key run one
  after the other.
- **The volume says which it is** (ADR-008, final rc24 review). The
  supervisor labels a data volume with an id and the entry it was made for
  when it creates it; the install record and the kept-data record keep the
  id (`volume`). The hub compares them before it mounts kept data and before
  it deletes any, and the supervisor compares again in the same step. The
  hub's records may be older than the volumes, because a backup holds the
  records and not the volumes. A kept-data record whose volume is another by
  now becomes one of data nobody is recorded for; an installed add-on whose
  volume is another is not started, updated or removed with its data (409,
  the message says to remove it keeping the data, which then is listed). A
  volume without an id, from rc23 or earlier, is still the one of a record
  without an id, because every later one has an id; `palaia restore` turns a
  kept-data record that says nothing about an id into data nobody is
  recorded for. A supervisor that does not know ids yet keeps working on one
  hub; it proves no record that names an id.
- **Kept data.** The hub remembers the data a removal kept
  (`market_kept_data.json` in the hub home, a SPEC-707 state file).
  Each record also has the add-on's `provenance` and `installed_ref`.
  `GET /api/market/kept-data` lists `{addon_key, entry_id, name,
  removed_at, removal_id}` for every removed add-on whose volume is still there (a
  record whose volume is gone is dropped); `DELETE
  /api/market/kept-data/{addon_key}?removal_id=` deletes that volume, 404 for
  data palaia does not keep, 409 while the add-on is installed again and uses
  it or when `removal_id` is missing or names another removal (every removal
  gets its own id, so a dialog opened earlier cannot delete newer data),
  503 when the supervisor cannot do it now. An install of the add-on ends
  its record.
- **The installed list** (`GET /api/market/installed`) also says
  `tool_count` (the tools it offers while connected, `null` while not) and
  `data_note` (what it keeps on the server, in the request's language, from
  its listing; `null` when the listing does not say), so the dashboard can
  name the data a removal would delete. `status` stays as it was.

## Acceptance criteria
- [ ] e2e: from a curated-index entry, one-click install of a `remote`
      fixture upstream → its tool callable through a profile without restart
- [ ] container lifecycle: install → running → health visible → update →
      uninstall leaves no container behind (hub side against a fake
      supervisor in `test_install_container.py`; the supervisor against a
      fake Engine API in `tests/supervisor/` and against real Docker in a
      test VM, #784)
- [ ] a `secret` config field round-trips into the secret store and is
      never present in any subsequent GET (contract test)
- [ ] consent screen renders permissions + verified state; install without
      consent POST is impossible (REST requires the consent token)
- [ ] marketplace app renders in a host harness (SPEC-208 pattern), and its
      install action deep-links instead of installing
- [ ] jargon lint on all new UI copy (SPEC-205's DOM-scan pattern)
- [x] amendment 2026-12-23: removal keeps the volume by default and lists it
      as kept data, `delete_data` deletes it, an install uses it again and
      ends the record, kept data is deleted on request and never while in
      use (`tests/market/test_kept_data.py`); an ordered-list value takes
      only its choices, once, in order (`test_trust_and_languages.py`)
- [x] kept data goes only to the add-on that left it
      (`tests/market/test_kept_data_owner.py`), also after a backup was
      restored over newer volumes (`test_data_volume_identity.py`)

## Non-goals
Auto-updates; third-party submission flow; ratings/reviews; MCPB authoring
(SPEC-306); semantic tool routing (SPEC-305 option).
