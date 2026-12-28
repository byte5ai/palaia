# Releasing palaia v3

The ordered path from "the Phase-5 gate is held" to a tagged, published,
submitted `3.0.0`. Steps marked **[OWNER]** are not automatable from this
repository's own tooling — a person, a decision, or an external party has
to act. Everything else is a command this repository already has, checked
in `server/tests/`.

This file describes going from `3.0.0-rc1` (SPEC-506) to the final
`3.0.0`. It is not itself the gate decision: `v3/IMPLEMENTATION.md` §6's
Gate-P5 paragraph records the architect's verdict (held 2026-08-26; the
two conditions it named were withdrawn by the owner on 2026-10-02, see
§1, so nothing is pending). The Phase-4 paragraph
above it still carries its "this paragraph is a draft" marker — that is
the historical record of what SPEC-407 ran, not an open gate, and it does
not block the cut (issue #388).

## 0. Prerequisite: the gate is held

- [ ] `uv run pytest server/tests -q` green, `uv run ruff check server &&
      uv run mypy server/src` clean, `v3/web` and `v3/site/docs`'s own
      lint/typecheck/test/build all green — the state this SPEC's own PR
      already leaves the branch in; re-run once more here as the last
      check before anything below.

## 1. Withdrawn: external review and usability session

Nothing to do. This section used to require an external security review
and a test session with a recruited non-developer before the final tag.
The owner never set either requirement and withdrew both on 2026-10-02.
The vulnerability-reporting channel `SECURITY.md` names (GitHub private
vulnerability reporting) was switched on the same day.

## 2. Withdrawn: v2 sunset dates

Nothing to do. v2 is retired; `docs/migrate-from-v2.md` says so and needs
no dates filled in before the release.

## 3. Cut the release

- [ ] Bump `v3/VERSION` from `3.0.0-rc1` to `3.0.0` (the only file to
      edit — `server/tests/test_version_drift.py` fails loudly if any
      other artifact disagrees; fix forward until it's green again).
- [ ] Remove every `rc-channel-note` (the "until 3.0.0 is final, use `:beta`"
      notes in the install docs, `deploy/README.md`, `deploy/docker-compose.yml`,
      `deploy/install.sh`, the root README and the generated Synology page
      — regenerate it with `npm run gen:synology`).
      `server/tests/test_version_drift.py` requires the notes while `VERSION`
      is a pre-release and refuses them once it is not, so a forgotten one
      fails CI rather than shipping.
- [ ] Flip `deploy/install.sh`'s default channel from `beta` to `stable`:
      its `DEFAULT_CHANNEL=` line (and drop its `rc-channel-note`), and the image
      tag of the two `docker run` commands under "Quick start" in
      `deploy/README.md` (`test_the_readme_quick_start_commands_pull_a_tag_that_exists_now`
      fails until they say `stable`; the onboarding page and the install
      skill hand them out as they are, issue #651), and the same two in the
      docs site's `install.md` (`tests/onboarding.test.ts` keeps them equal).
      `deploy/get-palaia.sh` (what `curl -fsSL https://get.palaia.ai | sh`
      and `deploy/cloud-init.yaml` run) needs no flip: it defaults to
      `stable` in every release and installs the newest `:beta` while no
      `:stable` exists (issue #783).
      `test_version_drift.py`'s
      `test_unattended_install_paths_pin_the_channel_matching_version` fails
      until it says `stable`.
- [ ] Add a `## 3.0.0` section to `v3/CHANGELOG.md`. The header line must
      start with `## 3.0.0` followed by a space or the end of the line
      (`## 3.0.0 — 2026-09-15` or a bare `## 3.0.0`); both the cut
      workflow's guard and `tools/release-dry-run.sh` test exactly
      `^## <version>( |$)`, so the existing `## 3.0.0-rc1` header never
      counts for `3.0.0`. If nothing user-visible changed since `rc1`
      beyond the version bump itself, say so in one line rather than
      duplicating the `rc1` section.
- [ ] Write `v3/docs/release-notes/3.0.0.md`, saying plainly that the
      marketplace lists manually added entries and the add-ons bundled
      with the release (palaia's official add-ons, such as the managed
      Browser, `ghcr.io/byte5ai/palaia-browser`, issues #803 and #818,
      Finance, `ghcr.io/byte5ai/palaia-finance`, issue #902, and
      X, `ghcr.io/byte5ai/palaia-x`, issue #1005),
      not the official MCP registry (owner decision 2026-12-12), and no
      others unless an operator configures a published index
      (`market.index_url` + `market.public_key`) — palaia publishes none
      for 3.0.0 (issue #409; the owner steps to change that are in
      `v3/tools/README.md`). It also says plainly that the Raspberry Pi
      card image is experimental — it has never been started on real
      hardware (#280, #443) — and recommends 64-bit Raspberry Pi OS with
      Docker on a Pi until a hardware boot test has passed (owner decision
      2026-12-15; `test_final_release_notes_call_the_pi_image_experimental`
      fails without it). Its first line is
      `# <release title>`; the cut workflow publishes the rest as the
      GitHub release body (§3 below), and fails without the file.
      `server/tests/test_version_drift.py` fails first, on the checkout,
      while the notes for `VERSION` are missing.
- [ ] Retire the release-candidate wording: `v3/README.md`'s status
      paragraph ("release candidate", "Not yet tagged `3.0.0`") and
      `v3/SECURITY.md`'s supported-versions table ("once 3.0.0 is
      out"). `test_version_drift.py` refuses those phrases once `VERSION`
      has no suffix. (The root README's `:beta` command and its "use
      `:stable` once final" line are the `rc-channel-note` the step above
      already covers.)
- [ ] **README and docs describe exactly this release — a hard gate, for
      every release including release candidates** (owner rule,
      2026-09-29). For every PR merged since the previous release, check
      that each user-visible change is covered: the root `README.md` and
      `v3/README.md`, `v3/docs/how-it-works.md`'s feature list, and a docs
      site page for every new feature (`v3/site/docs`). Grep both READMEs
      and the docs for the previous version string. Nothing is cut until
      this holds; `test_version_drift.py`'s
      `test_readmes_and_docs_name_this_version` covers the version strings,
      the rest is this check.
- [ ] Run `v3/tools/release-dry-run.sh` once more against the bumped
      version — it re-runs the drift test, prints what the release
      workflow would tag/push, confirms the `CHANGELOG.md` section exists,
      and does a real `npm run build`/pack/sign of the mcpb bundle when
      network access allows (skips honestly otherwise, naming the
      structural fallback check).
- [ ] Commit the version bump + changelog entry, PR it through the normal
      process (this file's own repository is still `CONTRIBUTING.md`-governed —
      a feature branch, a PR, conventional commits).
- [ ] Run the batch on the merge commit: dispatch
      `.github/workflows/v3-ci-batch.yml` on `main` and wait until it is
      green, with no other merge in between. Pull requests run only the
      light checks; the batch runs the full server suite (in parallel parts,
      the `python (…)` jobs), the e2e scenarios, the dashboard and docs-site
      builds, the signed MCP bundle and the dependency audits. Read the dependency-audit job's summary
      here: a high or critical advisory in something a user runs blocks the
      release (`docs/security/dependencies.md`). A red batch is fixed (or
      the cause reverted) through a new PR, and the batch runs again on the
      new merge commit.
- [ ] Tag + release: dispatch `.github/workflows/v3-cut-release.yml` on
      the merge commit with `expected_version: 3.0.0`. Its release gate
      (`tools/release_batch_gate.py`) refuses a commit that is not on
      `main` or has no `v3-ci-batch.yml` run on it with every job green; it
      never starts a batch itself. It creates the
      `v3.3.0.0` tag (yes — the leading `3.` is the `v3` track's own fixed
      tag prefix, not a repeated major version; `v3-release.yml`'s
      tag-parsing strips exactly `refs/tags/v3.` and keeps the rest, so
      the tag really is `v3.` + `v3/VERSION`'s content), publishes the
      GitHub release from `v3/docs/release-notes/<version>.md` (which must
      exist — write it first), and dispatches four builds on the tag:
      `v3-release.yml` (the hub container image), `v3-pi-image.yml` (the
      Raspberry Pi appliance image, attached to the release as
      `.img.xz` + `.sha256`), `v3-device-release.yml` (the `palaia`
      device program, SPEC-705: `palaia_<version>_<os>_<arch>[.exe]` for
      linux/darwin/windows × amd64/arm64 plus `palaia_<version>_checksums.txt`,
      attached to the release; the hub's device install scripts download
      exactly these) and `v3-setup-extension-release.yml` (the setup
      extension for Claude Desktop, issue #656: `palaia-setup.mcpb` and its
      `.sha256`, attached to the release; the docs' install page and the
      install guide send people there for it). None would run on its own — a tag created
      by the workflow's token does not fire their `push: tags:` triggers.
      This is the step that actually publishes — nothing before it does.
      (A plain `git tag v3.3.0.0 && git push origin v3.3.0.0` by someone
      with tag-push rights creates the same tag, but then the GitHub
      release and its notes are manual — the workflow exists because
      agent sessions cannot push tags.)
- [ ] Watch `v3-release.yml`'s run: it builds and pushes
      `ghcr.io/byte5ai/palaia:v3.3.0.0` (the workflow's own branch logic;
      `server/tests/test_version_drift.py`'s
      `test_release_workflow_tag_derived_version_would_round_trip_this_rc`
      pins the same arithmetic and re-checks itself against whatever
      `VERSION` currently is, so it stays meaningful after this bump
      rather than only proving the `rc1` case), runs the arm64 QEMU
      health smoke, checks the 400MB image budget, and scans for
      secrets. Then its `promote` job moves `:stable` and `:beta` to the
      release (each only when the release is newer than what it carries:
      one promotion at a time, read again right before the move, so a
      release built at the same time never moves a channel back; issue
      #805). Its log says for each channel "moved from … to …" or
      "stays on …". **[OWNER]**: if any of these fail, this is not a
      "release anyway" situation — fix and re-tag; a failed `promote`
      job alone is safe to re-run, since it only ever moves a channel
      forward.
- [ ] Watch `v3-device-release.yml`'s run: when it is green, the release
      carries the six `palaia_<version>_*` binaries and the checksum file.
      Without them, "Add a device" in the dashboard cannot install anything
      for this version. A failed run is safe to re-run on the tag
      (`workflow_dispatch`, ref = the tag); it replaces the files.
- [ ] Watch `v3-setup-extension-release.yml`'s run: when it is green, the
      release carries `palaia-setup.mcpb` and `palaia-setup.mcpb.sha256`.
      Without them, the install page's "From a Claude chat" path has nothing
      to download for this version. A failed run is safe to re-run on the
      tag (`workflow_dispatch`, ref = the tag); it replaces the files.
- [ ] Watch `v3-pi-image.yml`'s run too (it takes longer — a real OS image
      is built twice for the reproducibility check): when it is green, the
      release carries `palaia-appliance-*.img.xz` and its `.sha256`, which
      is what `deploy/pi-image/README.md` and `BOOT-TEST.md` tell people to
      flash. A release without that asset is not finished.

### A candidate of a later version (`3.1.0-rc1`)

The `stable` channel exists since 3.0.0, so a later candidate is published on
`beta` next to it and nobody gets it without choosing test versions. The
steps are those above with these differences:

- `DEFAULT_CHANNEL`, the `docker run` commands and the install docs stay on
  `stable`, and there is no `rc-channel-note`; `test_version_drift.py` checks
  both.
- The root README and `v3/README.md` keep naming the newest final release and
  add one sentence with the candidate's version. The final release removes it.
- The release notes say how to get the candidate and what was not tested.

## 4. After the tag: what becomes reachable

- [ ] `docker pull ghcr.io/byte5ai/palaia:stable` now serves `3.0.0`
      — `deploy/install.sh` and `deploy/docker-compose.yml` need no edits;
      they already pin the `stable` channel tag on purpose
      (`deploy/README.md`/`deploy/stores/README.md` — never a literal
      version). The generated Synology page also pins `:stable`. The Pi
      image's systemd unit takes `deploy/install.sh`'s `DEFAULT_CHANNEL` at
      build time (`deploy/pi-image/release-channel.sh`, issue #668), so the
      flip in §3 moves it to `:stable` too, with nothing to edit there.
      The installer (`deploy/get-palaia.sh`, which `deploy/cloud-init.yaml`
      runs) now finds `:stable` and installs it, with no edit. The Pi
      appliance `.img.xz` itself is attached to the release by
      `v3-pi-image.yml` (§3).
- [ ] Check the GitHub release the cut workflow created: title from the
      notes' first line, body from the rest, no pre-release badge for a
      final version. Nothing to publish by hand — §3's dispatch did it.
- [ ] **[OWNER]** Bump the *store package* version fields — these are the
      one place a literal version string does live, separate from the
      image tag: `truenas/community/palaia/app.yaml`'s `app_version`/
      `human_version`, `runtipi/apps/palaia/config.json`'s `version`,
      `umbrel/umbrel-app.yml`'s `version`, `casaos/docker-compose.yml`'s
      `version` label. Each package's own
      `SUBMIT.md`/`EVALUATION.md` names exactly what to update and how — see
      `v3/deploy/stores/README.md`. This is deliberately *not* done as
      part of `rc1` (SPEC-506's own non-goal): bumping these to claim
      `3.0.0` while the `stable` channel still served a pre-release image
      would have been dishonest; now that `stable` really does serve
      `3.0.0`, bump them and submit.
- [ ] **[OWNER]** Submit (or re-submit) the store packages per each
      `SUBMIT.md`. None was submitted as part of any SPEC in this
      repository — SPEC-501's own non-goal, carried through SPEC-506's.
- [ ] **[OWNER]** Re-publish the docs site after the release. The site is
      live at `https://palaia.byte5.ai/docs` (`astro.config.mjs`: `site:
      "https://palaia.byte5.ai"`, `base: "/docs"`; served by the
      palaia-homepage repo per its `DOCS-HOSTING.md`), and the dashboard's
      docs links (`web/src/lib/docs.ts`, pinned to `site` + `base` by
      `web/src/lib/docs.test.ts` — issue #322) resolve there. Nothing in
      *this* repository deploys it: `v3-ci-batch.yml`'s `docs-site` job only
      builds and link-checks `dist/`, so the content changes a release
      carries (connect pages, install guide, changelog links) reach the
      live site only when the homepage repo picks up the new build.
      (`palaia.local` is unrelated and needs no change here — that is the
      hub's own real mDNS self-advertisement, `deploy/README.md` §"Finding
      it on your network", not a placeholder.)

## 5. What this file deliberately does not cover

Reverting a bad release (this repository's standing `git`/hotfix norms in
`CONTRIBUTING.md` apply — a `v2-maintenance`-style hotfix branch for v3 is a
judgment call for whoever holds the gate, not something pre-decided
here), and any `3.0.x` patch release after this one (a lighter version of
§3 above — bump `VERSION`, changelog, tag, no need to re-run §0).
