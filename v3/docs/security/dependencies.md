# Dependency policy and audit (v3)

SPEC-502 deliverable #2, the dependency half: what palaia v3 depends on, how
those dependencies are pinned, how they are audited, and what happens when an
advisory lands.

## The pinning rules

| Ecosystem | Where | How it is pinned | Why |
|---|---|---|---|
| Python, runtime | `v3/server/pyproject.toml` | Floors (`fastapi>=0.115`), resolved to exact versions by `v3/uv.lock` | The lockfile is the pin; floors say what the code needs |
| Python, one exception | `fastmcp==3.4.11` | **Exact** | The protocol layer. A minor bump changes MCP behavior we assert against; upgrading it is a deliberate act with its own PR |
| Python, dev | `[project.optional-dependencies] dev` | Floors, resolved by the same lockfile | |
| Node, dashboard | `v3/web/package.json` + `package-lock.json` | The lockfile is the pin; CI installs with `npm ci` | Only `react`, `react-dom` and `react-router-dom` reach the built dashboard; everything else is build and test tooling |
| Node, extension tooling | `v3/tools/build-mcpb/package-lock.json` | Same | **Shipped in the runtime image** (issue #594): the image runs the `mcpb` CLI from this tree to build and sign each Claude Desktop extension download, so its whole tree counts as runtime, devDependency or not |
| Node, setup extension | `v3/tools/build-mcpb/setup/package-lock.json` | **Exact** (`ssh2` 1.17.0), installed with `npm ci --omit=optional --ignore-scripts` | **Shipped to people's computers** inside `palaia-setup.mcpb` (issue #656): `ssh2` and its four packages are the extension's whole runtime; no native part and no install script runs |
| Node, docs site | `v3/site/docs/package-lock.json` | Same | Static site; nothing from here is in the image or served by a hub |
| Container base | `v3/deploy/Dockerfile` | `python:3.12-slim`, `node:26-slim`, each pinned by digest | Dependabot proposes new digests weekly; a base-image fix arrives with the first release after that update is merged |

**One lockfile per track.** `v3/uv.lock` covers the whole v3 Python workspace
and nothing outside it; v2's dependencies are separate, per `CONTRIBUTING.md`.
`uv lock --check` runs in CI, so a `pyproject.toml` edit that was never
locked fails the build rather than resolving differently on someone else's
machine.

## How auditing runs

| Check | Command | Where |
|---|---|---|
| The lockfile matches the manifests | `uv lock --check` | CI, every pull request and every batch run |
| Python advisories | `pip-audit` against the exported lockfile, once for what the image installs (`--package palaia --extra embeddings --extra mdns`, no dev groups) and once for the whole workspace | CI batch run (advisory job); an empty runtime export fails the run |
| Node advisories, dashboard | `npm audit` in `v3/web` | CI batch run (advisory job) |
| Node advisories, extension tooling | `npm audit` in `v3/tools/build-mcpb` | CI batch run (advisory job) |
| Node advisories, setup extension | `npm audit --omit=optional` in `v3/tools/build-mcpb/setup` | CI batch run (advisory job) |
| Node advisories, docs site | `npm audit` in `v3/site/docs` | By hand, at each dependency sweep (not in the CI advisory job yet) |

The batch run is `v3-ci-batch.yml`, dispatched on `main` after a series of
merges and required green before every release.

The advisory job **reports without gating**, and that is a deliberate,
uncomfortable choice: a third party publishing an advisory at 3am would
otherwise turn every branch red until someone woke up, which trains people
to ignore a red build. What gates instead is the policy below — a
high-or-critical advisory in something a user actually runs is a release
blocker, checked at release time when a human is present.

## What happens when an advisory lands

| Where the advisory is | Response | Deadline |
|---|---|---|
| A **runtime** Python or dashboard dependency, high or critical | Upgrade, or remove the dependency; **blocks the next release** | 7 days |
| A runtime dependency, moderate or low | Upgrade at the next dependency sweep | Next minor release |
| A **development or build-time** dependency, any severity | Upgrade when an upgrade exists; recorded here if it does not | Next dependency sweep |
| The container base image | Merge the digest update (Dependabot, `.github/dependabot.yml`), then release | Next release |
| An MCP server a *user* installed | Not ours to fix. Report it to its maintainer; the marketplace entry is flagged if the hub makes it worse | — |

A dependency sweep runs at each phase gate and before every release: `uv
lock --upgrade`, `npm update` within the declared ranges, then the full test
suite. Bumping `fastmcp` is never part of a sweep — it gets its own PR.

## Audit results at the time of this pass

### Python, 2026-11-03 (issue #625, before rc8)

The batch's runtime audit had exported `uv export --no-dev` from the
workspace root. The root is virtual and depends on nothing outside its dev
group, so that list was empty: the runtime audit checked no package and
reported a clean runtime, which is what the 2026-11-02 pass recorded. The
whole-workspace audit of the same batch run already listed the advisories
below, and `3.0.0-rc7` shipped with them. The audit now exports what
`deploy/Dockerfile` installs (95 packages) and the run fails when that list
is empty.

On that set, before the sweep: 89 advisories in 11 packages, among them
critical ones in `authlib` 1.7.2 (JWS signatures with an empty signature
accepted), `pyjwt` 2.13.0 (public keys accepted as HMAC secrets), `certifi`
2026.7.22 (emSign roots with compromised intermediates) and `pillow` 12.3.0
(heap overflows in image decoders), and high ones in `joserfc`, `dnspython`,
`filelock` and `urllib3`. A full sweep (`uv lock --upgrade`, locked with the
uv version CI and the Dockerfile use) moves them to `authlib` 1.9.2, `pyjwt`
2.15.1, `certifi` 2026.10.23, `pillow` 13.0.0, `joserfc` 1.7.7, `dnspython`
2.9.1, `filelock` 4.2.7, `urllib3` 2.8.0, `mcp` 1.30.0 and
`opentelemetry-api` 1.45.2. What is left is one moderate advisory in
`fastmcp` (below).

Still outside that set was python-zeroconf, which the Dockerfile installed
with `uv pip install` in whatever version was newest at build time (issue
#626). It is now the hub's `mdns` extra, locked like everything else: the
image installs it with `uv sync --extra mdns`, the runtime audit exports the
same extra (97 packages), and `test_release_workflow.py` fails when the two
disagree or the Dockerfile installs a package outside the lockfile.
`zeroconf` 0.153.0 and `ifaddr` 0.2.0 have no known advisories.

### Python, 2026-11-14

The batch run on `main` (run 43608839065) reported a new high advisory in a
runtime dependency: `dnspython` 2.9.1, CVE-2026-128089 / GHSA-vvf4-9x63-8xvv,
published with the fix 2.9.2 on 2026-11-04. Reading a WKS record from zone-file
text does not bound the service number, so a crafted record can exhaust memory
and CPU. `dnspython` arrives only through `fastmcp` → `pydantic[email]` →
`email-validator`; palaia never imports it and never parses zone files, so the
hub was not exposed. It is a high advisory in a runtime dependency all the
same, so it is locked to 2.9.2 (`uv lock --upgrade-package dnspython`, no other
package moved). What is left in the runtime audit is the `fastmcp` advisory
below.

### Resolved: fastmcp, GHSA-7xgj-8392-5q4r (moderate)

A server transform can change what a component's authorization policy
checks, and direct calls return the transformed component without checking
it again; fixed in 3.4.10. It needs component-level authorization
(`AuthCheck`), and palaia has none: every gateway authenticates the whole
server, and its only transform is `Provider.disable()` for hidden tools.

On 2026-11-14 the exact pin moved from 3.4.7 to 3.4.11 in its own pull
request, as the pinning rules above say; only `fastmcp` and `fastmcp-slim`
changed in the lockfile. 3.4.8 to 3.4.10 are security and bug-fix backports
from the 4.x line. 3.4.11 ships the same code as 3.4.10 and only requires
`certifi` ≥ 2026.10.19 after the eMudhra CA incident; the lockfile already
had `certifi` 2026.10.23. The runtime audit is clean after it.

### Node, 2026-11-02

Run on 2026-11-02 (issue #610, from the pre-build review #601), with `npm
audit` against the committed lockfiles. Counts are vulnerable package
entries as `npm audit` reports them, not distinct advisories.

| Target | Before | After | What is left |
|---|---|---|---|
| `v3/web` | 20 (8 high, 12 moderate) | **11 moderate** | One advisory, minimatch (below) |
| `v3/site/docs` | 25 (1 critical, 9 high, 15 moderate) | **11 moderate** | The same minimatch advisory |
| `v3/tools/build-mcpb` | 3 high | **2 high** | One advisory, zod (below) |

**Fixed in this pass**, by updating within the declared ranges unless noted:

- Dashboard: `vite` 8.2.2 → 8.3.5 (and Ladle's own `vite` → 6.4.5),
  `vitest`/`@vitest/mocker` → 4.1.12, `undici` 8.10.0 → 8.12.3, `zod` →
  4.6.7, `brace-expansion`, `decode-uri-component`, `source-map-js`,
  `js-yaml`. `jsdom` stays on **30.0.x** (`~30.0.1`): jsdom 30.1 changed the
  Blob internals that vitest 4.1.12's jsdom environment reads
  (`URL.createObjectURL` → `makeCompatBlob` → `_buffer`), which broke 18
  dashboard tests; 30.0.1 already takes the patched `undici`. Lift the pin
  together with the vitest version that supports jsdom 30.1.
- Docs site: `astro` 7.2.7 → 7.4.4 (floor raised to `^7.4.4`): remote code
  execution through AVIF image optimization (GHSA-26w7-cxv4-gfx2, critical),
  XSS through unescaped `<script>`/`<style>` content (GHSA-98hj-9722-w3j8)
  and CSS injection in View Transitions (GHSA-mpr7-6m5w-76rw).
  `@astrojs/markdown-remark` moves its exact pin 7.2.4 → 7.3.5 with it:
  `astro.config.mjs` imports `unified` from it, so it has to be the version
  Astro itself uses (Astro 7.4 needs `^7.3.0`). Plus `sharp` 0.35.5, `devalue`
  6.0.3, `vite` 8.3.5, `fast-uri` 3.1.9, `undici`, `zod`, `js-yaml`,
  `source-map-js`, `brace-expansion`. All 30 built pages have the same text as
  before; the build now logs two Astro content notices (no `i18n`
  collection, no custom 404 entry) that change nothing in the output.
- Extension tooling: `node-forge` 1.4.0 → 1.4.2 (twelve advisories, among
  them RSA signature verification accepting extra data, GHSA-86w9-cpqp-85rv).
  The signing path still works: the build signs the bundle, and the hub's
  builder tests run `mcpb validate`, `pack` and `sign` with the real CLI.

### Node, 2026-11-14: node-forge 1.4.3 (extension tooling)

The batch run on the `3.0.0-rc9` merge commit (run 43613496607) reported four
new advisories in `node-forge` ≤ 1.4.2, all published 2026-11-10 and fixed in
1.4.3: Ed25519 verification accepting small-order public keys
(GHSA-6889-vf6x-f3g5, low), a ReDoS in `forge.http` header trimming
(GHSA-6cv4-p8m7-4r25) and two TLS client crashes (GHSA-j8rw-jp99-435v,
GHSA-w4xr-hqv8-ch44), all moderate. This tree ships in the runtime image, but
`@anthropic-ai/mcpb` uses only forge's X.509, PKCS#7, ASN.1 and SHA-256 code to
sign bundles, none of the affected parts, so the hub was not exposed.
`npm audit fix` moves `node-forge` to 1.4.3 within the declared ranges; nothing
else in the lockfile changes. The build still signs the bundle, the tooling's
own tests and the hub's builder tests pass, and what is left is the zod
advisory below.

### Node, 2026-12-29: node-forge 1.6.0 (extension tooling)

The batch run on the `3.1.0-rc3` merge commit (run 52422595107) reported seven
advisories in `node-forge` ≤ 1.4.6, published 2026-12-28 and fixed in 1.4.6 and
1.5.0. Two are high: a changed certificate that keeps a valid signature
(GHSA-q5xr-2c22-5qfr) and the host name check of `forge.http`
(GHSA-9qhm-wq3j-j774). All concern checking other people's certificates. This
tree ships in the runtime image, so the high ones block a release whether or not
the hub reaches the code. `npm update node-forge` moves it from 1.4.4 to 1.6.0
within the declared range; nothing else in the lockfile changes. What is left is
the zod advisory below.

### Node, 2026-11-14: Astro 7.4.12 (docs site)

The audit before `3.0.0-rc10` reported two new Astro advisories against the
docs site's 7.4.4: attribute injection through a dynamic tag name
(GHSA-mh32-jxcr-mh9f, low, fixed in 7.4.5) and the `@astrojs/node` image
endpoint reading a case-variant sibling of the output directory
(GHSA-r3h5-4585-7x3w, moderate, fixed in 7.4.7). The docs site was exposed to
neither: it builds static pages from the repo's own content, with no server
and no `@astrojs/node`. `npm audit fix` moves `astro` to 7.4.12 (floor raised
to `^7.4.12`) and, within their declared ranges, rolldown 1.2.19, Vite 8.3.8,
eslint 10.15.0 and typescript-eslint 8.72.2. Lint, typecheck, the
generated-page check, the tests and the build pass; the build still logs the
two Astro content notices. What was left in the docs site was the minimatch
advisory below (7 moderate entries), resolved on 2026-11-30.

### Resolved: minimatch, GHSA-g3hv-75wg-m249 (moderate) — dashboard and docs site

Denial of service through glob-part amplification for an attacker-controlled
pattern, in `minimatch` 7.0.0 up to 11.0.0; fixed in 11.0.1 (published
2026-10-30). It reached both projects only through their lint tooling:
`eslint` and `@eslint/config-array`, and `typescript-eslint` →
`@typescript-eslint/typescript-estree`, all on `minimatch` 10.2.6. The
patterns come from this repository's own ESLint and TypeScript configuration,
at development time; none of it is in the dashboard bundle, the image or the
docs site's output. The dashboard's `openapi-typescript` → `@redocly/openapi-core`
path resolves `minimatch` 5.1.9, which the advisory does not cover.

`eslint` 10.16.0 (2026-11-27), `@eslint/config-array` 0.23.7 and
`typescript-eslint` 8.74.0 (2026-11-23) take `minimatch` ^11.0.1. On
2026-11-30, before `3.0.0-rc13`, `npm audit fix` moved both lockfiles within
the declared ranges (dashboard: `eslint` 10.16.0, `minimatch` 11.0.9; docs
site: `minimatch` 11.0.8, `typescript-eslint` 8.74.0), with no override.
Lint, tests and build pass in both projects, and `npm audit` reports nothing
for either.

### Resolved: cross-spawn (critical, Windows only) and minimatch GHSA-3924-r96c-gp9w (low) — dashboard and docs site

The batch audits on `3.0.0-rc14` (run 48288868614) and `3.0.0-rc15` reported
`cross-spawn` 7.0.6 in both projects with three advisories, all about Windows:
command injection when spawning batch files (GHSA-ghv9-86vm-4v8m, critical,
fixed in 7.1.0), argument injection through backslashes before a double quote
(GHSA-m6qr-m48x-3xhh, high, fixed in 7.1.0) and command injection when the
command is not a plain program name (GHSA-w3gc-668g-rf8f, high, fixed in
7.1.1). And `minimatch` 11.0.6 to 11.0.9 (GHSA-3924-r96c-gp9w, low: a
`__proto__` key bypasses the shared matcher cache's weighting), fixed in
11.0.10. Both reach the projects only through development tooling: `eslint`
in both, plus Ladle in the dashboard; `minimatch` through `eslint` and
`typescript-eslint`. None of it is in the dashboard bundle, the image or the
docs site's output, and none of it runs on Windows here.

On 2026-12-10 (issue #781) both lockfiles moved within the declared ranges,
limited to releases from before 2026-12-01 so that no days-old version came
in: `npm update cross-spawn minimatch --package-lock-only --before=2026-12-01`
gave `cross-spawn` 7.1.2 (published 2026-11-29) and `minimatch` 11.0.10
(2026-11-30); nothing else in either lockfile changed. (`npm audit fix` would
also have moved the docs site's whole Astro chain, see the css-what entry
below.) Lint, tests and build pass in both projects, plus typecheck and the
generated-page check in the docs site. `npm audit` reports nothing for the
dashboard; the docs site's only remaining entries are the css-what ones below.

### Resolved: css-what, GHSA-4x64-245j-54h4 and two more (moderate) — docs site

Three advisories published 2026-12-10, fixed only in `css-what` 8.1.0. The
docs site gets `css-what` through `astro` 7.4.12 → `svgo` 4.1.0, svgo's newest
release, which still declares `css-what` ^7 (upstream: svg/svgo#2349), so no
update within the ranges reaches the fix. On 2026-12-15 (issue #833) a
`package.json` **`overrides`** entry pins `css-what` to 8.1.0 for the whole
tree (svgo and css-select 6). Checked before accepting the major jump under a
library that declares ^7: `npm audit` reports 0 vulnerabilities; lint,
typecheck, tests and the build pass; the built site is byte-identical to the
build without the override; and svgo's selector-driven plugins (`inlineStyles`,
`removeAttrs`, `prefixIds`, over a sample with class, id, attribute, child and
`:not` selectors) give the same output with css-what 7.0.0 and 8.1.0. Build
tooling only: svgo optimizes this repository's own SVGs at build time.
**Remove the override** once svgo declares `css-what` ^8.1.0 or newer.

### Resolved: vite GHSA-p4f5-76q4-ffq7 (critical) and semver GHSA-rfgr-cjwv-66j6 (moderate) — dashboard

The batch audit before `3.0.0-rc20` reported the dashboard's `vite` 8.3.5 and
Ladle's own `vite` 6.4.5 under GHSA-p4f5-76q4-ffq7 (a Vite development
server exposed on the network allows remote code execution; affected 4.0.0 to
6.4.5 and 8.3.0 to 8.3.6), and `semver` 6.3.1 under GHSA-rfgr-cjwv-66j6 (ReDoS
in range parsing; reached through Ladle's Babel). All three are development
tooling: the dashboard ships as built static files, and no user runs the Vite
development server or Ladle.

On 2026-12-21 (issue #1212) the lockfile moved within the declared ranges,
limited to releases from before 2026-11-15 so that no days-old version came
in: `npm update vite semver --package-lock-only --before=2026-11-15` gave
`vite` 8.3.8 (with `rolldown` 1.2.19), Ladle's `vite` 6.4.6 and `semver`
6.3.2; `package.json` is unchanged. (`npm audit fix` would have taken `vite`
8.4.5, published the same day, with `rolldown` 1.5.) `npm audit` reports 0
vulnerabilities; lint, typecheck, the full test suite, the build and the
Ladle build pass.

### Open: parse5 GHSA-wp8c-jm64-5g84 (high) and koa GHSA-hmmp-q352-cg4j (low) — Ladle

On 2026-12-29 (issue #1331) `npm update parse5` moved jsdom's copy to 8.1.1,
the first fixed release. Two findings stay, both under `@ladle/react` 5.1.1,
the newest release: `hast-util-raw` 9 declares `parse5` ^7, which has no fixed
release, and Ladle's `koa` 2.16.4 is fixed only in 3.3.1, outside the range it declares. Ladle is the
component workbench: development only, not in the dashboard's build and not in
the image. **Recheck** when Ladle or `hast-util-raw` moves.

### Open: zod, GHSA-mrhx-c7xc-m3w5 (high) — extension tooling

Memory exhaustion when an unbounded array schema validates a large
attacker-supplied array; fixed only in `zod` 4.6.6. `@anthropic-ai/mcpb` 2.1.2
(the newest release) requires `zod` ^3.25.67 (resolved 3.25.76), and zod 4 is
a different API for it and for `zod-to-json-schema` 3, so there is nothing to
update to and no safe override.

This tree is in the runtime image, so where it runs matters: the hub runs
`mcpb validate`, `pack` and `sign` (`palaia_hub/mcpb/builder.py`) on a
manifest made from palaia's own template plus scalar values from the request
(version, hub address, tool set, issuer, access key). No request supplies an
array, and the download route lives under `/api` on the private dashboard
address, which the cloud entry never forwards. **Recheck** when
`@anthropic-ai/mcpb` moves to a fixed zod.

### Resolved: the `tmp` finding (formerly tracked as issue #264)

`tmp <= 0.2.5` (GHSA-52f5-9888-hmc6, GHSA-ph9p-34f9-6g65 — arbitrary
temporary file write via a symlinked `dir`, and path traversal via an
unsanitized prefix) reached `v3/tools/build-mcpb` through
`@anthropic-ai/mcpb → @inquirer/prompts → @inquirer/editor →
external-editor → tmp`, pinned at `tmp@0.0.33` by that chain's own
`package.json` ranges. `@anthropic-ai/mcpb` had no newer release to pick up
a patched `@inquirer` chain — but `tmp@0.2.6` (current: `0.2.7`) fixes both
advisories on its own, and nothing in `external-editor`'s use of `tmp`
needed the older major. A `package.json` **`overrides`** entry pins
`tmp` to `^0.2.6` underneath the unpatched chain, narrower than waiting on
an upstream `@anthropic-ai/mcpb` release: it changes only the one
transitive package the advisories are actually about, not the chain
carrying it. `npm audit` is clean; `npm ci && npm run build` and the
proxy's own test suite still pass unchanged.

This was accepted for a time (build-time devDependency only, reached only
through an interactive prompt the packer's non-interactive `mcpb validate`/
`mcpb pack` never invokes) — see the closed issue for that original
reasoning — but a clean override was available, so it no longer needs to
carry into 3.0 on a review trigger.

## Reproducing the audit

```bash
cd v3
uv lock --check
uv export --no-hashes --no-dev --package palaia --extra embeddings --extra mdns \
  --no-emit-project -o /tmp/runtime-reqs.txt
uv run --with pip-audit pip-audit --no-deps --disable-pip -r /tmp/runtime-reqs.txt

cd web && npm ci && npm audit
cd ../tools/build-mcpb && npm ci && npm audit
cd setup && npm ci --omit=optional --ignore-scripts && npm audit --omit=optional && cd ..
cd ../../site/docs && npm ci && npm audit
```
