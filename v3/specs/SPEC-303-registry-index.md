---
id: SPEC-303
title: Curated add-on index (registry client withdrawn 2026-12-12)
phase: 3
depends_on: [SPEC-101]
model: sonnet-5
effort: medium
status: ready
---

# SPEC-303: Curated index (registry browse withdrawn)

## Goal
The marketplace's data sources (MASTERPLAN §5.3): palaia's curated index
(the trust layer; its official add-ons ship with the release) and manual
entries. This SPEC delivers the data layer + REST; SPEC-304 puts the UI and
install flows on top.

## Owner decision 2026-12-12: no official MCP registry (3.0.0-rc16)
The marketplace no longer offers servers from the official MCP registry,
on any path: browse and search, entry detail, the install preview and
consent, the install, and the admin tools over MCP (SPEC-703). Reason, in
the owner's words: 18k plugins are far too many, nobody can find their way
through them, and 99% are junk. It also closes a finding of the rc16
review: a listing could set environment variables (`NODE_OPTIONS` and the
like) that make the package runner load other code, and the denylist added
against that proved bypassable.

- Deliverable #1 below is **withdrawn**: the registry client, the
  runnable-listing check and the sign-in probe (issue #735) are removed. So
  are the `registry` provenance and the `registry_ref` source locator, in
  the hub, the add-on SDK and the dashboard.
- A stored entry that still carries `registry_ref` (a manual entry from
  rc15, a curated index or its last verified copy written for rc15) is left
  out on read; the other entries are served. A curated document replaces
  the last verified copy only once every other entry in it validates;
  otherwise it is refused like a bad signature (rc16 review).
- An id from the registry is answered like any id no source lists: 404
  with a plain message that palaia does not offer registry servers and that
  one can be added by hand (deliverable #3); `?source=registry` is a plain
  400.
- What rc16 offers: the official add-ons bundled with the release (such as
  the managed Browser), the signed curated index if an operator configured
  one, and manual entries.
- Later (parked, #903): palaia's own marketplace with official add-ons plus
  a curated community index whose entries an agent has tested.

## Deliverables
1. *(Withdrawn 2026-12-12, see above.)* `palaia_hub.registry`: a client for the official registry
   (`registry.modelcontextprotocol.io`, **API v0.1 — frozen**; endpoints and
   quirks in `v3/research/mcp-landscape-2026.md`). Search + detail, cached
   on disk with TTL (the hub must browse fine on a flaky connection and say
   "cached N hours ago"), size- and time-capped fetches, and a clear offline
   state — never a hung dashboard request.
   **Runnable listings only** (issue #735, owner decision 2026-12-08): the
   registry is open and most listings need something palaia cannot supply,
   so search returns a registry listing only when this hub can install and
   connect it, judged from the listing alone (browsing contacts no listed
   server): a streamable-HTTP remote without a required header or URL
   placeholder, or a stdio package whose runner (`npx`/`uvx`/`dnx`,
   `docker` for OCI) is on the hub and that needs no required input. The
   install derives its target from the same check. Whether a remote wants
   a sign-in is asked only when the owner opens it (plan preview: one
   unauthenticated MCP `initialize` to that server, public addresses only,
   cached); one that does is refused with that reason. Search reads further
   registry pages (bounded) to fill its list.
2. Curated palaia index: a **signed JSON document** (format fixed here:
   `{schema_version, generated_at, entries[]}`, each entry
   `{id, name, one_liner, kind: remote|container|mcpb|skill|plugin,
   source (image | url), config_schema?, permissions[],
   maintainer, verified: bool}`), fetched from a configurable URL with a
   pinned Ed25519 public key baked into the package (verify with
   `cryptography`; refuse an unsigned/invalid index loudly, fall back to the
   last verified copy on disk). Ship a small starter index as a repo file
   plus the signing script under `v3/tools/` (key NOT in the repo).
3. Manual entries: the third source — a REST-created entry with the same
   shape (`verified: false`, provenance `manual`).
4. One merged read model: `/api/market/search?q=&source=` and
   `/api/market/entry/{id}` return the same entry shape regardless of
   source, with `source` and `verified` always present — the UI never
   special-cases a source.
5. Events: `market.index.updated` (additive; docs/events.md).

## Acceptance criteria
- [ ] ~~registry search/detail against a recorded/mocked v0.1 API~~
      (withdrawn 2026-12-12); instead: a registry id is refused in plain
      words on every path, and browsing asks no host but the index
- [ ] a tampered curated index (bad signature, wrong key, downgraded
      `generated_at`) is refused and the last good copy served, with a
      WARNING naming the reason
- [ ] offline: search returns cached results marked stale; no request hangs
      past its timeout
- [ ] merged search returns every source in one shape (contract test)

## Non-goals
Install/lifecycle (SPEC-304); any UI; submission flow for third parties
(Phase 4/5 per masterplan).
