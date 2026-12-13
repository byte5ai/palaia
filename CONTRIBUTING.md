# Contributing to palaia

Thanks for your interest in contributing to palaia!

palaia has two development tracks (details under [Two development tracks](#two-development-tracks)):
new work goes into **v3**, under `v3/` on `main`; **v2**, the code at the repo root, only
takes critical hotfixes, on the `v2-maintenance` branch. This file describes contributing
on `main`. For a v2 hotfix, follow `CONTRIBUTING.md` on `v2-maintenance` instead — it
carries v2's setup, versioning and release process.

## Development Setup

```bash
git clone https://github.com/byte5ai/palaia.git
cd palaia
git config core.hooksPath .hooks   # pre-commit: no commits from the main clone; pre-push: no direct pushes to protected branches
cd v3
just setup   # uv sync --all-packages; npm ci in web/
just test    # pytest + vitest
just lint    # ruff check + format check, mypy, eslint, tsc
```

Prerequisites ([`uv`](https://docs.astral.sh/uv/), Node 26+,
[`just`](https://github.com/casey/just)) and the equivalent raw commands are in
[`v3/README.md`](v3/README.md#dev-setup).

## Code Style

v3 Python is linted with [ruff](https://docs.astral.sh/ruff/) (line length 100) and
type-checked with mypy in strict mode, and `ruff format --check` enforces the
formatting (issue #407); all three gate CI. Run `just fmt` before you push.
Configuration is in `v3/pyproject.toml` and `v3/server/pyproject.toml`. The web app is
linted with eslint and type-checked with `tsc` (`just lint` runs all of them).

## Reporting Bugs

Open a [GitHub Issue](https://github.com/byte5ai/palaia/issues). Include:

- Which palaia you run: the v3 hub (release or image tag) or v2 (`palaia --version`,
  plus `palaia doctor --json` output and `python --version`)
- Steps to reproduce
- Expected vs actual behavior

## Issues

Every issue has exactly one **Type**. Every open issue has exactly one
**Progress** value. An issue may have one **Priority** (Urgent, High, Medium,
Low) and any number of labels as tags.

- **Type:** Bug when something behaves differently than intended, regressions
  included (add the `regression` tag). Feature when it changes what the product
  can do. Task for everything else: docs, maintenance, refactoring, research.
  The issue templates set the type; set it yourself on an issue opened any other
  way.
- **Progress:**

  | Value | Meaning |
  |---|---|
  | Needs triage | Opened from outside, not yet looked at by a maintainer |
  | Accepted | Accepted, work not started |
  | Needs info | Waiting for an answer from the person who reported it |
  | In progress | Being worked on |
  | Needs maintainer | Waiting for a maintainer's decision or approval |
  | Blocked | Blocked by something outside this repository |

  New issues get their first value automatically (`issue-progress.yml`):
  Accepted for owners, members, collaborators and anyone with at least triage
  access, Needs triage for everyone else and for any issue without a type.
- Whoever sets Needs info, Needs maintainer or Blocked says in a comment what
  exactly is missing or awaited.
- Blocked by another issue: add the "blocked by" relationship and keep Progress
  at the real state (for example Accepted). Blocked is only for external
  blockers.
- Epics are parent issues with sub-issues.
- Declining: close as "Not planned" or as a duplicate, always with a comment.
- Setting field values through the API: only `POST …/issue-field-values`, never
  `PUT`. `PUT` replaces all of an issue's field values, so it would also clear
  Priority.

Every issue and PR also carries one track label, `v2` or `v3` (see
[CI Workflows](#ci-workflows)).

## Branch Policy

**`main` and `v2-maintenance` are protected.** Direct pushes are not allowed. All changes go through pull requests.

| Rule | Setting |
|------|---------|
| Direct push to main / v2-maintenance | Blocked |
| Pull request required | Yes |
| CI must pass | Yes — on `main`: `v3-ci-required` and `ci-lint`; on `v2-maintenance`: `test (3.9)`–`test (3.12)` and `test-plugin` |
| Branch up to date with its base before merge | Yes |
| Force push | Blocked |
| Admin bypass | No — the rules apply to admins too |

The repo follows byte5's engineering standards, tier **team** (marker
`.github/engineering-standards.yml`). Every change lands in a worktree, never in the main
clone (the pre-commit hook refuses commits there); `script/prune-worktrees` lists
worktrees whose branch is merged or gone (`--yes` removes them).

### Two development tracks

| Track | Where | Base branch for PRs | What belongs there |
|-------|-------|---------------------|--------------------|
| **v2** (maintenance) | repo root (`palaia/`, `tests/`, `packages/`) | `v2-maintenance` | Critical hotfixes only (security, data loss, broken release) |
| **v3** (active) | `v3/` | `main` | Everything new |

- **v2 (stable, maintenance-only):** the code at the repo root (`palaia/`, `tests/`,
  `packages/openclaw-plugin/`, `docs/`, `skills/`). Feature development is frozen.
  Only critical hotfixes (security, data loss, broken release) are made. Hotfix PRs
  target the **`v2-maintenance`** branch — never `main`. Release tags `v2.x.y` are cut
  from `v2-maintenance`.
- **v3 (active development):** lives entirely under **`v3/`** on `main`.
  `v3/MASTERPLAN.md` is the source of truth for v3 scope and roadmap. Significant v3
  decisions are recorded in `v3/decisions/` as ADRs.

**Hard separation rules:**

- Never import/require across the boundary: v2 code must not depend on `v3/` and vice versa.
- No shared build tooling, lockfiles, or configs between the tracks.
- A PR touches files of exactly one track (the only exception: intentional cross-references
  in top-level docs such as the README pointer to v3).
- v3 work must not modify v2 root files (`pyproject.toml`, `palaia/`, `packages/`, …).

**v3 conventions:**

- Repository language is **English** — code, comments, docs, ADRs, commit messages.
- Every user-facing v3 feature must be checked against the standing design question
  "is an MCP App the right or a sensible surface for this?" — see
  `v3/MASTERPLAN.md` §4 (rule 8) and §5.7.

**v2 hotfix release:** branch from `v2-maintenance`, PR back into `v2-maintenance`,
bump the version files listed in `CONTRIBUTING.md` on that branch, then tag (`v2.8.1`)
from `v2-maintenance`. `publish.yml` builds from the tag — the root packaging on `main`
is not involved.

**Workflow:**
1. Create a branch from the track's base branch: `main` for v3,
   `v2-maintenance` for a v2 hotfix
2. Develop, commit, push to your branch
3. Open a PR against that same base branch
4. CI runs automatically
5. Merge after CI passes

**Branch naming:**
- `feat/...` — new features
- `fix/...` — bug fixes
- `refactor/...` — restructuring without behavior change
- `docs/...` — documentation only
- `chore/...` — maintenance, cleanup

## Submitting Pull Requests

1. **Create a branch** from `main`: `git checkout -b feat/my-feature origin/main`
2. **Write tests** for new functionality
3. **Run the checks** from `v3/`: `just test` and `just lint`
4. **Commit** with a clear message (see Commit Convention below)
5. **Open a PR** against `main`

### PR Requirements

- `just test` passes and `just lint` is clean (`v3-ci.yml` runs the light part of them on every PR
  that touches `v3/`: lint, typecheck and the unit tests; the rest runs in the batch, see below)
- The gate check `v3-ci-required` (from `v3-ci.yml`) and `ci-lint` are green.
  Both run on every PR to `main`; each fails if one of its lanes failed or was cancelled, and
  passes when the lanes passed or were skipped because their area was untouched
- New features need tests
- One logical change per PR; a short title (<70 chars) with a conventional prefix
- No force pushes, no skipped hooks (`--no-verify`)
- Never commit secrets (`.env`, API keys, tokens, credentials)

## Commit Convention

Prefixes: `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, `perf:`, `release:`, `dev:`.

v3 changes carry the `(v3)` scope:

```
feat(v3): add the Telegram screen to the dashboard
fix(v3): never issue a token id that starts with a dash
docs(v3): describe the dashboard's Telegram screen
release(v3): 3.0.0-rc2 — version bump, changelog, release notes
```

## Releases

v3 is versioned in `v3/VERSION` and released through `v3-cut-release.yml`; the
checklist is [`v3/RELEASING.md`](v3/RELEASING.md) and the history is
[`v3/CHANGELOG.md`](v3/CHANGELOG.md). v2's versioning and release process (PyPI,
ClawHub, npm) live in `CONTRIBUTING.md` on `v2-maintenance`.

### CI Workflows

| Workflow | Trigger | What it does |
|----------|---------|-------------|
| `ci-lint.yml` | Every PR, manual dispatch | Checks the workflows against the CI standard (`script/ci-lint`, a copy of the standards' linter at version 1.14.0). Team tier: findings are hints, the check stays green |
| `release-tag-guard.yml` | `v*` tags except `v2.*` | Fails when a stable tag does not point at a commit on `main`; pre-release tags (`-rc`, `-beta`, …) are exempt |
| `v3-ci.yml` | Every PR; lanes run only when `v3/**` or a `v3-*` workflow changed (per area) | Light checks: lockfile, ruff, mypy, server unit tests (`-m "not integration"`), web/docs-site lint, typecheck and unit tests, SDK, bundle proxy tests; gate check `v3-ci-required` |
| `v3-ci-batch.yml` | Manual dispatch on `main`, after a series of merges and before every release | Everything: full server suite, e2e scenarios, dashboard and docs-site builds, signed MCP bundle, dependency audits. A red batch is fixed or reverted before further merges |
| `v3-release.yml` | `v3.*` tags, manual dispatch | Hub container image (`edge` by dispatch on `main`, `stable`/`beta` on tags) |
| `v3-cut-release.yml` | Manual dispatch | Tags a v3 release and triggers the image builds; refuses a commit that is not on `main` or has no green `v3-ci-batch.yml` run |
| `v3-pi-image.yml` | `v3.*` tags, manual dispatch | Raspberry Pi appliance image |
| `ci.yml` | Every PR; every push to `main` or `v2-maintenance`. The lanes skip when only `v3/**` changed (not on `v2-maintenance`) | v2: ruff + pytest (3.9-3.12) + plugin vitest; its `ci-required` is not a required check on `main` (v2 is retired) |
| `publish.yml` | `v2.*` tags | v2 PyPI publish (all v2 tags) + npm publish (stable only) |
| `track-label.yml` | New issues/PRs, manual dispatch | Adds the `v2` or `v3` label to every issue and PR that has neither |

`publish.yml` is v2-only: the tag filter is `v2.*` (and every job re-checks the
`refs/tags/v2.` prefix), so a v3 release tag — `v3.*`, e.g. `v3.3.0.0` — never
triggers a v2 PyPI/npm publish.

Every issue and PR carries exactly one track label, `v2` or `v3`; `v2` marks work
on the retired v2 code. `track-label.yml` guesses it (PRs by base branch and
changed files, issues by title — start a v2 issue's title with `v2:`), and a label
set by hand is never overridden. Two kinds of PR are not labelled automatically:
PRs into `v2-maintenance` (that branch has no copy of the workflow) and PRs from
forks (their workflow token may not add labels). Label those by hand, or run
`track-label.yml` manually to sweep everything still unlabelled.

An issue's type, progress and priority are the fields described under
[Issues](#issues), not labels. Labels such as `documentation`, `epic`,
`security`, `ci`, `release-blocker` and `intel-review` are tags. PRs need no
type — their title prefix (`feat:`, `fix:`, `docs:`, `chore:`, …) says it.

## Architecture

How v3 works — components, data flows, and the evidence behind its claims — is in
[`v3/docs/how-it-works.md`](v3/docs/how-it-works.md); `v3/MASTERPLAN.md` holds scope
and roadmap. Significant v3 decisions are recorded as ADRs in `v3/decisions/`.

## Documentation

| Document | Audience | Purpose |
|----------|----------|---------|
| `README.md` | Users + Contributors | Pitch, quickstart, links |
| `CONTRIBUTING.md` | Contributors | This file |
| `v3/README.md` | Contributors | v3 dev setup and ground rules |
| `v3/MASTERPLAN.md` | Contributors | v3 scope and roadmap |
| `v3/site/docs/` | Users | The v3 documentation site |
