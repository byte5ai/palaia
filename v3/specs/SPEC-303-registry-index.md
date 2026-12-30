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

## Amendment 2026-12-21: the official catalog online (issue #409, 3.0.0-rc23)
Owner decision: the catalog of palaia's official add-ons (today Browser,
Finance and X) is loaded online and signed, so a new add-on version reaches
hubs without a palaia release; the catalog bundled with the release stays
as the fallback. The signing key is a CI secret, the address fixed. There is
no community index (#903 stays parked): only official add-ons are listed.

- **One file.** The catalog is `palaia_hub/market/data/starter-index.json`:
  bundled in every release, and loaded by every hub from palaia's `main`
  branch. Format as in deliverable #2, plus a `signature` and, per entry,
  an optional `min_hub_version`.
- **Addresses.** `palaia_hub.market.official.OFFICIAL_CATALOG_URLS`, asked
  in order: `https://get.palaia.ai/addons` (the palaia website serves the
  file from `main`; until it does it answers 404), then the file on `main`
  at `raw.githubusercontent.com`. The first catalog that passes wins.
  Neither is the trust anchor; the signature is.
- **Acceptance.** A downloaded catalog is used only if it verifies against
  `OFFICIAL_CATALOG_PUBLIC_KEY` (pinned in code, not in `config.yaml`, not
  settable over REST), every entry installs an image under
  `ghcr.io/byte5ai/` (entries the hub leaves out aside), and its
  `generated_at` (UTC to the second) is not older than the bundled catalog's
  nor the last verified online copy's. The hub compares with the saved copy
  again right before it saves, so of two checks at the same time the newer
  catalog stays. A replayed older catalog never rolls add-ons back.
- **In use.** The newest trusted catalog: the last verified online copy or
  the bundled one, whichever is newer. An entry whose `min_hub_version` is
  above the hub's version, or that the hub cannot read, is replaced by the
  bundled entry for that add-on (left out when the release has none) and
  named in the status. The version is compared before the entry is parsed.
- **Older hubs.** Up to 3.1.0-rc8 a hub refuses the whole catalog for one
  entry it cannot read (#1363). The catalog therefore stays readable for
  every published stable version: a new field stands on the entry itself,
  where all versions ignore what they do not know (`memory_mb`, the memory
  limit of the entry's container).
- **Cache.** A check is kept for an hour after success and five minutes
  after a failure; `POST /api/market/curated/refresh` (admin tool
  `palaia_marketplace_refresh`) checks now. The last verified copy is
  `market_official_catalog.json` in the hub home.
- **Status.** `catalog` in `/api/market/search` and in the refresh answer:
  `source` (`online`, `saved`, `bundled`), `generated_at`, `ok`,
  `checked_at`, `problem` (per address), `address`, `held_back` and a
  `summary` in the request's language. The dashboard's Browse shows it in
  five languages, with a check-again button when the last check failed.
  Nothing is installed from a refused catalog: every install resolves its
  entry through the market service, which only knows trusted catalogs.
- **Route.** The download takes the hub's network route
  (`routed_client`, SPEC-709, #1242).
- **Signing.** The private key is the Actions secret
  `OFFICIAL_CATALOG_SIGNING_KEY`. The `official-catalog` lane of
  `v3-ci.yml` (required through `v3-ci-required`) fails unless every
  published stable version loads the catalog with its own code, the
  committed catalog verifies and, when its content changed, is newer than
  `main`'s; on a branch of this repository it then signs the catalog and
  uploads it as an artifact for the author to commit. No workflow pushes,
  `main` stays protected. `v3/tools/README.md` describes how an add-on
  release lands in the catalog (an agent PR updating the entry).
- An operator's own signed index (deliverable #2, `market.index_url` +
  `market.public_key`) keeps working; its entries follow the official ones.

## Amendment 2026-12-23: who vouches, and texts in the owner's language
Owner decisions after the second review of the Add-ons page.

- **palaia vouches only for its official add-ons.** `provenance` has three
  values: `official` (palaia's signed catalog, bundled or loaded online),
  `curated` (an index the owner configured, deliverable #2) and `manual`
  (deliverable #3). `verified` is true only for `official` entries; an
  index cannot mark its own entries as reviewed by palaia, whatever its
  `verified` says. `?source=` filters on these three values; `curated` no
  longer includes palaia's own add-ons.
- **One id, one add-on.** `GET /api/market/entry/{id}`, the plan, the
  consent and the install resolve an id in palaia's catalog and the
  configured index first, then among the entries added by hand: an entry
  added by hand never stands in for a listed one. `POST /api/market/manual`
  refuses (409, in the request's language) an id a listed entry uses. The
  search applies the same order before it matches the text, whatever
  `?source=` says, so it never offers an entry its id does not resolve to.
- **Hidden entries added by hand.** An entry added before a listing took its
  id is not offered, but stays manageable: the default search and
  `?source=manual` return it in `hidden` as `{entry, hidden_by, revision}`
  (`hidden_by` is the name of the listed entry), and Browse lists it at the
  end. An offered entry added by hand carries its `revision` in `entries`;
  for every other entry it is `null`. `DELETE /api/market/manual/{id}?revision=` (admin tool
  `palaia_marketplace_remove_entry`) forgets an entry added by hand, hidden
  or not: 404 when there is none, 409 when `revision` is not the one of the
  entry stored now. An add-on installed from it stays installed.
- **Install records from before.** Until rc23 palaia's own add-ons were
  `curated`, and their install records keep that word. `GET
  /api/market/installed` reports the provenance of the current listing; for
  an add-on no listing knows any more, a `curated` record whose image is
  under `ghcr.io/byte5ai/` reads as `official`.
- **Texts in the owner's language.** An entry may carry `data_note` (one
  short English phrase: what the add-on keeps on the server, such as "your
  sign-ins to websites") and `translations`:
  `{<de|es|fr|it>: {name?, one_liner?, data_note?, config: {<setting>:
  {title?, description?, options: {<value>: {title?, description?}}}}}}`.
  Every REST answer that carries an entry's texts or a settings form (search,
  entry, plan, consent, the installed list, the update preview) returns them
  in the language of the request (`Accept-Language`, `palaia_hub.i18n`),
  English where a translation leaves something out, and never sends the
  raw `translations`. Only texts change: setting names, types, defaults,
  option values and which fields are secrets stay the catalog's, so the plan
  hash a consent is bound to is the same in every language. MCP answers stay
  English. The search matches the English texts and those of the request's
  language ("Aktien" finds an add-on whose German one-liner says Aktien).
- **Older hubs** read entries field by field and skip `data_note` and
  `translations`, so a catalog with them stays readable for rc23 and older.
- **An add-on's own entry.** Where an add-on's repository checks that
  palaia's entry equals its released `catalog-entry.json` (palaia-finance),
  translations and the data note come with that add-on's next release, not
  from a change here.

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
   shape (`verified: false`, provenance `manual`). Since 2026-12-23 it
   cannot take the id of a listed entry (amendment above).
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
- [x] official catalog (amendment 2026-12-21): a catalog with a bad
      signature, another key, a foreign image or an older `generated_at`
      than the hub has is refused; the addresses are asked in order; the
      newest trusted catalog stays in use and its status says why; the
      download takes the network route; CI keeps `main`'s copy signed
      (`tests/market/test_official.py`, `test_official_catalog_tool.py`)
- [x] amendment 2026-12-23: only official entries are `verified`; an entry
      added by hand neither takes nor shadows a listed id; texts come in the
      request's language without the raw `translations`, the search matches
      them, the plan hash is the same in every language
      (`tests/market/test_trust_and_languages.py`)

## Non-goals
Install/lifecycle (SPEC-304); any UI; submission flow for third parties
(Phase 4/5 per masterplan).
