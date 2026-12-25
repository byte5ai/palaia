---
id: SPEC-501
title: Distribution — app-store listings, channels, self-update
phase: 5
depends_on: [SPEC-112]
model: sonnet-5
effort: high
status: ready
---

# SPEC-501: Distribution

## Goal
MASTERPLAN §9.2: palaia installable where self-hosters already shop —
Umbrel, CasaOS, Runtipi, TrueNAS SCALE — plus release channels and the
one-click self-update §9.1 promises. Submission mechanics per platform are
in `v3/research/mcp-landscape-2026.md`; where that dossier is silent,
research the platform's CURRENT submission docs and cite them.

## Deliverables
1. `v3/deploy/stores/`: one ready-to-submit package per platform —
   Umbrel app manifest, CasaOS app spec, Runtipi app config, TrueNAS SCALE
   app (their current format) — each validated against the platform's own
   schema/linter where one exists, each pinning the GHCR image by channel
   tag, each with the platform-appropriate description (jargon-free) and
   icon reference. Submission itself (opening PRs against third-party store
   repos) is an owner action: ship the packages + a per-platform
   `SUBMIT.md` with the exact steps.
2. ~~Home-Assistant add-on~~ — **dropped** (2026-12-09). HA gives apps no
   way to start containers, and add-ons must work on every install path, so
   there is no Home Assistant package. See
   [ADR-008](../decisions/008-addon-container-runtime.md), Decision 6.
3. Release channels: GHCR `stable` and `beta` tags wired into the release
   workflow (SPEC-112's CI grows a channel input); `/api/update/check`
   compares the running version against the channel's latest GHCR digest
   (size/time-capped fetch, offline-safe: "could not check" is a state,
   never an error page).
4. One-click self-update from the dashboard, honest about its mechanics:
   inside a container, "self-update" = pull-and-recreate, which the
   container cannot do to itself portably. Fixed design: a
   `palaia update` helper for compose users (writes the new tag,
   prints the two commands), a documented watchtower-compatible label on
   the image, and — where the hosting store has an update mechanism
   (Umbrel/CasaOS/Runtipi/TrueNAS all do) — the dashboard points at it by
   name instead of pretending. The dashboard "Update available" banner +
   per-environment instructions is the deliverable; silent in-place
   binary swaps are explicitly NOT built.
5. Version/channel surfaced in `/api/info` and the dashboard footer.

## Amendment 2026-12-09: update channel choice and the update button (issue #783)

Owner, 2026-12-09: "Beta-Kanal erlaubt Beta- und Release-Versionen, halt
das, was aktueller ist. Ist per default off (default ist Stable). … Ein
Update-Button muss da sein." This replaces deliverable 4's "instructions
only" design for installer and Pi installs; store and compose installs keep
deliverable 4 as written.

1. **The update channel is the user's setting**, stored on the data volume
   (`update_channel` in `config.yaml`, changeable in Settings › Updates and
   through SPEC-703), values `stable` (default: "Releases only") and `beta`
   ("Test versions too"). The channel baked into an image (`PALAIA_CHANNEL`)
   no longer decides what the hub compares against; it stays visible as the
   image's own channel. `edge` stays an installer variable for developers.
2. **`beta` means the newest of both.** On `beta` the check reads the
   version annotations of `:stable` and `:beta` and offers the newer one; on
   `stable` it reads `:stable` only. Before the first final release there is
   no `:stable`; a `stable` hub then reports "no release yet" (state
   `up_to_date`, with that reason). The release workflow also moves `:beta`
   on a final release when that release is newer than the current `:beta`,
   so a plain `docker pull :beta` gets the newest too. Channel tags move
   only forward: `:stable` and `:beta` move to a release only when it is
   newer than what they carry right then, one release at a time and after
   the build's checks passed, so release builds running side by side never
   move a channel back (issue #805). A channel given by hand on a release
   tag is the one deliberate way to point it elsewhere.
3. **Installer default.** `get-palaia.sh` installs the newest version of the
   chosen channel (default `stable`). While no final release exists, it
   installs the newest test version and says so; the hub's setting stays
   "Releases only" until the user switches.
4. **The update button.** Installer and Pi installs get a small host
   updater, installed with the hub: a systemd path unit watching
   `host/update-request.json` in the hub's data volume, and a one-shot
   root service that acts on it. The hub writes the request; nothing
   listens on a port.
   - The updater accepts exactly one request shape:
     `{"action": "update", "version": "<semver>", "request_id": "<UUID4>",
     "requested_at": "<ISO-8601 UTC>"}`, these four text fields and no
     others. The version must match a published
     `ghcr.io/byte5ai/palaia:<version>` tag and be newer than the running
     one (no downgrades through this path); anything else is rejected and
     reported. Every request ends with a final status under its
     `request_id`, also one cut off by a power loss before its first status.
   - Installer install: it runs the installer of that release
     (`https://get.palaia.ai/v3.<version>/install`, which serves the tag's
     `get-palaia.sh` byte for byte) with `PALAIA_IMAGE` pinned to
     `ghcr.io/byte5ai/palaia:<version>`; the installer's existing update
     path keeps data, ports, the tailnet name and cloud access.
   - Pi image: it pulls the pinned image, writes it into the unit's
     environment file and restarts `palaia.service` and
     `palaia-addons.service` (the add-on supervisor, ADR-008).
   - An update counts as done only when the hub answers on the new version
     and its add-on supervisor runs the same image and reports healthy
     (its own health check: it listens on its control socket, so a socket
     file an earlier container left does not count). Otherwise the
     updater goes back to the version before, supervisor included.
   - On a Pi the same holds for every failure from the first replaced host
     file on (the AI tools helper, the updater, their units, the version
     setting): a write error, a refused `systemctl` step, a helper socket
     or path unit that ran before and does not run afterwards, a stop
     signal. All of them are put back, by renaming the kept old files, so
     a full disk does not prevent it, and neither does a log that cannot be
     written. Units that ran before the update are started again whatever
     state the update left them in (stopped, failed, start limit); those
     that were off stay off. When systemd does not say what runs, the
     update stops before it changes anything. A result that did not fit on
     a full disk is written once the working files are gone.
   - Progress and result go to `host/update-status.json`
     (`running|done|failed`, version, message, last log lines); the
     dashboard (and the restarted hub) shows them. A failed pull or start
     leaves the old version running.
   - The button turns on (`host/updater.json`) only when the path unit
     runs at setup, so no request waits for an updater that never
     watched. The hub checks that marker, not the unit, afterwards: a path
     unit stopped later leaves the button on and requests waiting (issue
     #883). `sudo systemctl start palaia-updater.path` takes them up again.
   - Settings › Updates shows the running version, the channel choice,
     "Check now", and *Update now* when an update is available and an
     updater is present; without one (compose, older installs) it shows
     deliverable 4's instructions.
   - Installs from before this change get the updater when the installer
     runs once more.

## Acceptance criteria
- [ ] every store package passes its platform's validator/linter (or, where
      none exists, a schema check written here from the platform's docs,
      cited)
- [ ] update check: mocked GHCR answers drive "up to date", "update
      available", "cannot check" states end-to-end into the dashboard banner
- [ ] channel plumbed: a beta-channel hub checks beta, stable checks stable
- [ ] amendment 2026-12-09: a `beta` hub offers the newer of `:stable` and
      `:beta`, a `stable` hub never offers a pre-release; the setting
      changes the check without a restart; default is `stable`
- [ ] amendment 2026-12-09: the updater rejects every request that is not
      an update to a published, newer version (table-driven test); a real
      update on a fresh VM (installer install, testlab) keeps data, port,
      tailnet name and cloud access, and a failed pull leaves the old
      version running
- [ ] compose helper prints correct commands for the shipped compose file
- [ ] jargon lint on all new user-facing copy

## Non-goals
Actually submitting to the stores (owner action, SUBMIT.md each); auto-
applied updates; delta updates; signing beyond what GHCR/cosign already
provides in SPEC-112's pipeline.
