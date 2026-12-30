# v3/tools

Operational scripts that are not part of the running hub — they are run
by hand or in CI, not by `palaia` itself.

## `beta_follows_release.py` — channel tags move only forward (SPEC-501)

`v3-release.yml`'s `promote` job runs `promote` once per channel a release
tag moves (`stable` and `beta` for a final release, `beta` for a test
version — `beta` means "the newest of release and test version", for a
plain `docker pull` as for a hub on the beta channel). It reads the
version annotation the channel carries now and, only when the release is
newer, points the channel at the release's own image index (`docker
buildx imagetools create`, a copy with the same digest) and reads it back.
The job runs one promotion at a time, so two releases built side by side
never move a channel back (issue #805). `read` prints a tag's version
annotation, for a look by hand. Standard library only; its version
ordering is the hub's own (`palaia_hub.update`), which
`server/tests/test_release_workflow.py` checks.

## `official_catalog.py` — palaia's official add-on catalog (issue #409)

The catalog of palaia's own add-ons (Browser, Finance, X) is
`server/src/palaia_hub/market/data/starter-index.json`. It ships inside
every release, and every hub also loads **the same file from `main`**, so a
new add-on version reaches hubs as soon as its catalog change is merged,
without a palaia release (`palaia_hub.market.official`, SPEC-303 "The
official catalog online"). The bundled copy is the fallback.

**Addresses.** Hubs ask, in this order, `https://get.palaia.ai/addons` (the
palaia website serves the file from `main` once it knows the name; until
then it answers 404) and
`https://raw.githubusercontent.com/byte5ai/palaia/main/v3/server/src/palaia_hub/market/data/starter-index.json`.
The path is public: never move or rename the file. The add-on repositories'
own catalog checks read it there too.

**Trust.** The address is not the trust anchor; the signature is. The file
carries an Ed25519 `signature` over its canonical JSON (the same encoding as
an operator's index below). A hub accepts a downloaded catalog only if it
verifies against `OFFICIAL_CATALOG_PUBLIC_KEY` (pinned in code), every entry
installs an image under `ghcr.io/byte5ai/`, and its `generated_at` is not
older than the catalog the hub already has (the bundled one and the last one
it verified), so an old signed catalog cannot be replayed to roll add-ons
back. Otherwise it keeps the newest catalog it trusts, says so in the
dashboard and in the admin MCP tools, and installs nothing from the refused
one.

**The key.** The private key exists only as the GitHub Actions secret
`OFFICIAL_CATALOG_SIGNING_KEY` of byte5ai/palaia: never in this repository,
on a laptop or in a log. Workflows triggered from forks get no secrets.
Anyone who can push a branch here can run a workflow with the secret, the
same people who can already merge code; the image rule above keeps even a
stolen key from pointing a hub at someone else's image (threat model,
"Official add-on catalog").

**The CI lane** `official-catalog` (`.github/workflows/v3-ci.yml`, part of
the required `v3-ci-required`) runs whenever the catalog, its pinned key or
this script change. First `official_catalog.py published` loads the catalog
with every published stable version (its own source from the git tag, in its
own locked environment). If one of them refuses it, the lane fails and signs
nothing: that version would get no add-on update anymore. Then
`official_catalog.py check --main <main's copy>` runs. It fails unless the committed catalog verifies, follows the rules above and,
when its content differs from `main`'s, is newer than `main`'s. On a branch
of this repository it then signs the catalog with the secret
(`official_catalog.py sign --key-env OFFICIAL_CATALOG_SIGNING_KEY`: stamps
`generated_at`, signs, checks the result against the pinned key, keeps the
file's key order) and uploads it as the artifact `official-catalog`.
Nothing pushes by itself: the author commits the signed file, so `main`
stays protected and every commit on it went through a pull request.

### How an add-on release lands in the catalog

Nothing writes across repositories on its own. After an add-on repository
published a release image (for example `ghcr.io/byte5ai/palaia-finance:0.3.0`
with its `catalog-entry.json` on the release tag):

1. In a worktree of palaia branched from `origin/main`, change that add-on's
   entry in `starter-index.json`: the image tag and whatever the release's
   `catalog-entry.json` says (settings, ports). If the new version needs a
   palaia feature that older hubs lack, add `"min_hub_version": "<first palaia
   version that has it>"` to the entry: older hubs keep their bundled entry
   for that add-on.

   `min_hub_version` alone does not cover a new **field**. Hubs up to
   3.1.0-rc8 parse every entry before they look at it, and refuse the whole
   catalog for a field they do not know inside `container`, `source` or
   `translations`. They ignore one on the entry itself, so a new field goes
   there. The memory limit is such a field: write `"memory_mb": 2048` next to
   `container`, not in it, also when the `catalog-entry.json` has it inside.
   An entry with a memory limit needs at least `"min_hub_version":
   "3.1.0-rc9"`: 3.1.0-rc7 and rc8 do not read the field there and keep the
   Phone entry they came with, which has the limit. Later hubs leave out only
   the entry they cannot read.
2. Open the pull request. The `official-catalog` lane fails, signs and
   uploads the signed catalog; its run summary shows the commands:

   ```bash
   D=$(mktemp -d)
   gh run download <run id> --repo byte5ai/palaia -n official-catalog -D "$D"
   cp "$D/starter-index.json" v3/server/src/palaia_hub/market/data/starter-index.json
   git commit -m 'chore(market): sign the official add-on catalog' v3/server/src/palaia_hub/market/data/starter-index.json
   ```

3. Push. The lane passes, and once the pull request is merged every hub
   offers the new version within about an hour (its cache), as an update
   for those who installed the add-on.

When `main` changed the catalog in the meantime (another add-on's release),
merge `origin/main` into the branch, keep both entries, and let the lane
sign again: a catalog whose content changed must be newer than `main`'s.

To check a catalog by hand, from `v3/`:

```bash
git show origin/main:v3/server/src/palaia_hub/market/data/starter-index.json > /tmp/main-catalog.json
uv run python tools/official_catalog.py check --main /tmp/main-catalog.json
git fetch origin 'refs/tags/v3.*:refs/tags/v3.*'
uv run python tools/official_catalog.py published
```

**Rotating the key** is a palaia release: generate a new pair with
`sign_market_index.py gen-key` into a private temporary directory, store the
private half with `gh secret set OFFICIAL_CATALOG_SIGNING_KEY --repo
byte5ai/palaia < <file>`, delete the file, pin the new public key in
`palaia_hub/market/official.py` and let the lane sign the catalog in the
same pull request. Hubs of earlier releases keep refusing catalogs signed
with the new key and stay on their last verified copy until they update.

## `sign_market_index.py` — an operator's own curated index (SPEC-303)

Next to palaia's official add-ons, a hub can follow a signed add-on index of
its operator's own (MASTERPLAN §5.3, `palaia_hub.market.curated`). The hub
only ever holds the **public** half of that keypair (`market.public_key` in
the owner's `config.yaml`, set together with `market.index_url`) and refuses
any fetched document that doesn't verify against it. palaia itself
publishes no such index (no community index, issue #903); a hub without
those settings lists palaia's official add-ons and the entries added by
hand. The hub lists the index's entries after palaia's official add-ons
(issue #931); an entry whose id is one of the official add-ons' is left out.

The private key belongs wherever the operator keeps secrets (a password
manager, a KMS, a hardware key), never in a repository: this script is only
the tool that uses it locally.

1. **Mint the keypair**, on the publisher's own machine:

   ```bash
   python3 v3/tools/sign_market_index.py gen-key --out ~/secure/market-index.key
   ```

   Keep the printed **public** key; it is not secret.

2. **Sign the index** (an unsigned document with `schema_version`,
   `generated_at`, `entries`):

   ```bash
   python3 v3/tools/sign_market_index.py sign \
       --key ~/secure/market-index.key \
       --in unsigned-index.json \
       --out market-index.json
   python3 v3/tools/sign_market_index.py verify \
       --public-key <the printed public key> \
       --in market-index.json
   ```

   `generated_at` must be **later** than the previous published document's
   — a hub refuses an older one as a rollback.

3. **Publish `market-index.json`** over HTTPS as plain static content. A hub
   re-fetches it at most once an hour (`DEFAULT_TTL_SECONDS`).

4. **Tell the hub the URL and the public key** in its `config.yaml`:

   ```yaml
   market:
     index_url: <index-url>
     public_key: <the printed public key>
   ```

   The key is validated at load (base64, 32 raw bytes) and is deliberately
   settable *only* in this owner-only file — no REST route or dashboard
   control can move a hub's trust anchor.

## `release_batch_gate.py` — no release without a green batch

`v3-cut-release.yml` runs it before it creates a tag. It passes only when the
commit is on `main` and a `v3-ci-batch.yml` run on exactly that commit
succeeded with every required job run, none skipped. It starts no batch.

## `server_test_parts.py` — the parts of the server test suite

CI runs the server suite in parallel jobs, `python (<part>)` in `v3-ci.yml` and
`v3-ci-batch.yml`. The table in this script says which test directory or file
runs in which part. A new directory below `server/tests` must be added to it;
until then the jobs and `test_server_test_parts.py` fail. A new part also goes
into the `matrix` of both workflows and into `release_batch_gate.py`.

```bash
cd v3
python3 tools/server_test_parts.py market > parts.txt
uv run pytest -c pyproject.toml @parts.txt
```

## `check_ai_tool_installers.py` — the AI tools' installer addresses (SPEC-701)

Checks that each official installer address the AI tools helper runs still
answers with a shell script; nothing is run. It runs in every CI batch and on
pull requests that change the helper, the script or
`v3-ai-tools-probe.yml`.

## `release-dry-run.sh` — the release steps without publishing (SPEC-506)

Runs the release-time checks against `v3/VERSION` and shows what a release
would tag and push, without pushing anything.

## `build-mcpb/` — the Claude Desktop extensions

See [`build-mcpb/README.md`](build-mcpb/README.md).
