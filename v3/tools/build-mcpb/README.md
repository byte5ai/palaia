# build-mcpb

SPEC-306's MCPB bundle: a thin stdio→hub proxy (`proxy/palaia-proxy.mjs`),
packaged with the official [`mcpb`](https://github.com/modelcontextprotocol/mcpb)
tooling.

- `proxy/palaia-proxy.mjs` — the proxy itself. Self-contained: only Node
  builtins, no `npm install` needed to *run* it (Claude Desktop ships a
  Node runtime). See its own docstring for the environment variables it
  reads and the wire protocol it speaks.
- `manifest.template.json` — the MCPB manifest, with `user_config`
  placeholders for the hub URL, token/OAuth issuer, and tool set.
- `icon.png` — palaia's app icon, rendered from `v3/design/app-icon.svg`
  (`v3/deploy/stores/README.md` says how).
- `build.mjs` — stages the template, validates it, packs it, and signs it
  with the official `mcpb` CLI. `npm run build` (after `npm ci`) produces
  `dist/palaia.mcpb`. See `SIGNING.md` for exactly what that signature is
  worth.
- `test/proxy.test.mjs` — `node --test`, no network beyond a local fake
  HTTP server standing in for the hub. `npm test`.

`palaia_hub.mcpb` (the Python server package) reuses this directory
directly — the proxy script, the manifest template, the icon, and the
`mcpb` CLI it locates under `node_modules/.bin/` — to personalize and
re-sign one bundle per `/api/connect/mcpb` download. See that package's
docstring for how a packaged (non-editable) install locates this
directory.

## The setup extension (`setup/`, issue #656)

A second bundle, `dist/palaia-setup.mcpb`: a Claude Desktop extension that
installs palaia on the person's Linux server from an ordinary chat, over
SSH. It is not personalized by the hub; `v3-setup-extension-release.yml`
attaches it to each v3 release.

- `setup/server/commands.mjs` — the only commands it ever sends (palaia's
  check, palaia's installer line, two reads). Its security boundary; read
  its docstring first.
- `setup/server/remote.mjs` — the SSH connection (`ssh2`, the bundle's one
  dependency, pinned in `setup/package-lock.json`); `hostkeys.mjs` — the
  server's identity check; `tools.mjs` — the three tools; `mcp.mjs` — a
  small stdio MCP server; `config.mjs` — the settings Claude Desktop passes.
- `setup/manifest.template.json` — its manifest; password and key
  passphrase are `sensitive` settings.
- `setup/test/` — `node --test`, against ssh2's SSH server in the test
  process: only the fixed commands arrive, hostile arguments never connect,
  a key goes before the password, a changed host key gets nothing.

The threat model is `v3/docs/security/threat-model.md` §7.9.

## Local setup

```sh
npm ci        # installs @anthropic-ai/mcpb as a devDependency
npm test      # the proxy's own unit + local-integration tests
npm run build # dist/palaia.mcpb — validated, packed, self-signed

npm run setup:deps   # the setup extension's ssh2, from its lockfile
npm run test:setup   # its tests
npm run build:setup  # dist/palaia-setup.mcpb — validated, packed, signed, checked
```

The real end-to-end proof (a real Node subprocess running this exact
script, driven by `fastmcp.Client` over real stdio, against a real hub
subprocess) lives in
[`v3/server/tests/e2e/test_mcpb_proxy.py`](../../server/tests/e2e/test_mcpb_proxy.py) —
run via `uv run pytest` from `v3/`, and skipped (not failed) when `node`
is not on `PATH`.
