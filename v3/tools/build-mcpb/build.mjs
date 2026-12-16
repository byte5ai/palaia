#!/usr/bin/env node
/**
 * Builds and signs `dist/palaia.mcpb` — SPEC-306 deliverable #2, "packed
 * via the official `mcpb` tooling in CI".
 *
 * Steps, all through the official `@anthropic-ai/mcpb` CLI (never a
 * hand-rolled zip/signature — see `SIGNING.md` for why that matters here):
 *
 *   1. Stage `manifest.template.json` (renamed to `manifest.json`, with
 *      its `version` field set from an explicit `version` argument, the
 *      `PALAIA_VERSION` env var, or — SPEC-506 — `v3/VERSION` itself, the
 *      repository's single source of truth) alongside `proxy/` and
 *      `icon.png` in a throwaway directory — never in this directory
 *      itself, so a build never leaves a stray `manifest.json` next to
 *      the template that generates it.
 *   2. `mcpb validate` the staged manifest (fails the build loudly on any
 *      schema violation — this is what makes the CI job's "packed bundle
 *      validates against the MCPB manifest schema" acceptance criterion
 *      true rather than assumed).
 *   3. `mcpb pack` the staged directory into `dist/palaia.mcpb`.
 *   4. `mcpb sign` it. Self-signed by default (`--self-signed`, generating
 *      `dist/cert.pem`/`dist/key.pem` on first run and reusing them on
 *      every later run — the certificate's *identity* stays constant
 *      across builds, only the signature over each new artifact
 *      changes); a real CA-issued cert is used instead when
 *      `PALAIA_MCPB_CERT`/`PALAIA_MCPB_KEY` name existing PEM files (a
 *      production release pipeline's job, not this repo's CI secrets
 *      today — see SIGNING.md).
 *
 * `palaia_hub.mcpb.builder` (the server-side personalizer) runs the exact
 * same pack+sign steps against a per-download manifest, reusing this
 * directory's `proxy/`, `icon.png` and the persistent cert/key pair — see
 * that module's docstring.
 *
 * `node build.mjs setup` builds the second bundle, `dist/palaia-setup.mcpb`
 * (issue #656): the setup extension in `setup/`, which installs palaia on a
 * server from a Claude chat. Same validate, pack and sign steps, plus its one
 * runtime dependency (`ssh2`, installed from `setup/package-lock.json` into
 * the staged bundle with `npm ci`, no install scripts, no optional native
 * parts) and a check of the packed result (`verifySetupBundle`): the
 * unpacked manifest validates, the signature block is there, and the bundled
 * server starts from the unpacked files and lists exactly its three tools.
 */
import { execFile, spawn } from "node:child_process";
import { promises as fs, readFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const run = promisify(execFile);
const HERE = path.dirname(fileURLToPath(import.meta.url));

/**
 * SPEC-506: `v3/VERSION` is the repository's single version source of
 * truth (`server/tests/test_version_drift.py` enforces every other
 * artifact against it). Falls back to `"0.0.0-dev"` only when the file is
 * missing entirely — e.g. this directory copied out of the repo layout it
 * normally ships in — so a bare `node build.mjs` still produces something
 * rather than throwing.
 */
function readRepoVersion() {
  const versionPath = path.join(HERE, "..", "..", "VERSION");
  try {
    return readFileSync(versionPath, "utf8").trim();
  } catch {
    return "0.0.0-dev";
  }
}

function mcpbBin() {
  // Prefer a locally-installed devDependency (`npm ci` in this directory);
  // fall back to whatever `mcpb` is on PATH (a global install) so this
  // script also works for a developer who installed the CLI globally per
  // the upstream quickstart.
  const local = path.join(HERE, "node_modules", ".bin", process.platform === "win32" ? "mcpb.cmd" : "mcpb");
  return local;
}

async function mcpb(args, options = {}) {
  const bin = mcpbBin();
  const hasLocal = await fs
    .access(bin)
    .then(() => true)
    .catch(() => false);
  const command = hasLocal ? bin : "mcpb";
  const { stdout, stderr } = await run(command, args, { cwd: HERE, ...options });
  if (stdout.trim()) process.stdout.write(stdout);
  if (stderr.trim()) process.stderr.write(stderr);
}

/**
 * Issue #1074: the usage skill the hub serves as an MCP prompt, declared in
 * the manifest with the same text — `v3/clients/skills/palaia-memory/SKILL.md`
 * without its frontmatter, as `palaia_hub.client_skills` reads it (the
 * hub's own personalized download does the same, `mcpb/builder.py`'s
 * `with_usage_skill`). `null` when this directory was copied out of the
 * repository without the skills.
 */
export function usageSkillPrompt(skillsDir = path.join(HERE, "..", "..", "clients", "skills")) {
  let source;
  try {
    source = readFileSync(path.join(skillsDir, "palaia-memory", "SKILL.md"), "utf8");
  } catch {
    return null;
  }
  const match = /^---\r?\n([\s\S]*?)\r?\n---\r?\n([\s\S]*)$/.exec(source);
  if (!match) return null;
  const field = (key) =>
    (match[1].split(/\r?\n/).find((line) => line.startsWith(`${key}:`)) ?? "").slice(key.length + 1).trim();
  return { name: field("name") || "palaia-memory", description: field("description"), text: `${match[2].trim()}\n` };
}

export function stagedManifest(template, version, prompt = usageSkillPrompt()) {
  const manifest = { ...template, version };
  if (prompt) {
    manifest.prompts = [prompt];
    manifest.prompts_generated = true;
  }
  return manifest;
}

async function stageBundle(version) {
  const stagingDir = await fs.mkdtemp(path.join(os.tmpdir(), "palaia-mcpb-"));
  const template = stagedManifest(
    JSON.parse(await fs.readFile(path.join(HERE, "manifest.template.json"), "utf8")),
    version,
  );
  await fs.writeFile(path.join(stagingDir, "manifest.json"), `${JSON.stringify(template, null, 2)}\n`);
  await fs.mkdir(path.join(stagingDir, "proxy"), { recursive: true });
  await fs.copyFile(
    path.join(HERE, "proxy", "palaia-proxy.mjs"),
    path.join(stagingDir, "proxy", "palaia-proxy.mjs"),
  );
  await fs.copyFile(path.join(HERE, "icon.png"), path.join(stagingDir, "icon.png"));
  return stagingDir;
}

async function copyDir(from, to, { skip = [] } = {}) {
  await fs.mkdir(to, { recursive: true });
  for (const entry of await fs.readdir(from, { withFileTypes: true })) {
    if (skip.includes(entry.name)) continue;
    const src = path.join(from, entry.name);
    const dst = path.join(to, entry.name);
    if (entry.isDirectory()) await copyDir(src, dst, { skip });
    else await fs.copyFile(src, dst);
  }
}

const SETUP = path.join(HERE, "setup");

async function stageSetupBundle(version) {
  const stagingDir = await fs.mkdtemp(path.join(os.tmpdir(), "palaia-setup-mcpb-"));
  const template = JSON.parse(await fs.readFile(path.join(SETUP, "manifest.template.json"), "utf8"));
  template.version = version;
  await fs.writeFile(path.join(stagingDir, "manifest.json"), `${JSON.stringify(template, null, 2)}\n`);
  await copyDir(path.join(SETUP, "server"), path.join(stagingDir, "server"));
  await fs.copyFile(path.join(HERE, "icon.png"), path.join(stagingDir, "icon.png"));
  for (const file of ["package.json", "package-lock.json"]) {
    await fs.copyFile(path.join(SETUP, file), path.join(stagingDir, file));
  }
  // Exactly the locked runtime tree: no dev or optional (native) packages,
  // no install scripts. ssh2 runs on Node's own crypto without them.
  await run(
    process.platform === "win32" ? "npm.cmd" : "npm",
    ["ci", "--omit=dev", "--omit=optional", "--ignore-scripts", "--no-audit", "--no-fund"],
    { cwd: stagingDir },
  );
  // The dependencies' own tests and examples stay out (ssh2's carry sample
  // private keys, which have no place in a bundle someone installs).
  await fs.writeFile(
    path.join(stagingDir, ".mcpbignore"),
    ["node_modules/*/test/", "node_modules/*/tests/", "node_modules/*/tests.js", "node_modules/*/examples/",
      "node_modules/*/benchmark/", "node_modules/*/.github/", ""].join("\n"),
  );
  return stagingDir;
}

/** Builds, validates, packs and signs `palaia-setup.mcpb` (issue #656). */
export async function buildSetupBundle({ version, outFile, sign = true } = {}) {
  const stagingDir = await stageSetupBundle(version || process.env.PALAIA_VERSION || readRepoVersion());
  try {
    await mcpb(["validate", path.join(stagingDir, "manifest.json")]);
    const dist = path.dirname(outFile);
    await fs.mkdir(dist, { recursive: true });
    await mcpb(["pack", stagingDir, outFile]);
    if (sign) await signBundle(outFile, dist);
    return outFile;
  } finally {
    await fs.rm(stagingDir, { recursive: true, force: true });
  }
}

/** Starts the unpacked server and asks it for its tools over stdio. */
function listTools(entry) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [entry], { stdio: ["pipe", "pipe", "pipe"], env: { PATH: process.env.PATH } });
    let out = "";
    const timer = setTimeout(() => {
      child.kill();
      reject(new Error("the bundled server did not answer within 15 seconds"));
    }, 15000);
    child.stdout.on("data", (chunk) => {
      out += chunk;
      const lines = out.split("\n").filter(Boolean).map((l) => JSON.parse(l));
      const list = lines.find((m) => m.id === 2);
      if (list) {
        clearTimeout(timer);
        child.kill();
        resolve(list.result.tools.map((t) => t.name));
      }
    });
    child.on("error", reject);
    const send = (m) => child.stdin.write(`${JSON.stringify(m)}\n`);
    send({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "build", version: "0" } } });
    send({ jsonrpc: "2.0", method: "notifications/initialized" });
    send({ jsonrpc: "2.0", id: 2, method: "tools/list", params: {} });
  });
}

/**
 * Checks a packed `palaia-setup.mcpb`: it unpacks to a manifest that
 * validates, carries the signature block, and its server starts from the
 * unpacked files (its bundled `ssh2` included) and lists its three tools.
 */
export async function verifySetupBundle(mcpbFile) {
  const data = await fs.readFile(mcpbFile);
  if (!data.includes("MCPB_SIG_V1") || !data.includes("MCPB_SIG_END")) {
    throw new Error(`${mcpbFile} carries no signature block`);
  }
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), "palaia-setup-verify-"));
  try {
    await mcpb(["unpack", mcpbFile, dir]);
    await mcpb(["validate", path.join(dir, "manifest.json")]);
    const manifest = JSON.parse(await fs.readFile(path.join(dir, "manifest.json"), "utf8"));
    const tools = await listTools(path.join(dir, manifest.server.entry_point));
    const expected = ["check_server", "start_install", "install_progress"];
    if (JSON.stringify(tools) !== JSON.stringify(expected)) {
      throw new Error(`the bundled server lists ${tools.join(", ")}, not ${expected.join(", ")}`);
    }
    const declared = manifest.tools.map((t) => t.name);
    if (JSON.stringify(declared) !== JSON.stringify(expected)) {
      throw new Error(`the manifest declares ${declared.join(", ")}, not ${expected.join(", ")}`);
    }
    return { version: manifest.version, tools, bytes: data.length };
  } finally {
    await fs.rm(dir, { recursive: true, force: true });
  }
}

export async function buildBundle({ version, outFile, sign = true } = {}) {
  const stagingDir = await stageBundle(version || process.env.PALAIA_VERSION || readRepoVersion());
  try {
    await mcpb(["validate", path.join(stagingDir, "manifest.json")]);
    const dist = path.dirname(outFile);
    await fs.mkdir(dist, { recursive: true });
    await mcpb(["pack", stagingDir, outFile]);
    if (sign) await signBundle(outFile, dist);
    return outFile;
  } finally {
    await fs.rm(stagingDir, { recursive: true, force: true });
  }
}

export async function signBundle(mcpbFile, certDir) {
  const cert = process.env.PALAIA_MCPB_CERT || path.join(certDir, "cert.pem");
  const key = process.env.PALAIA_MCPB_KEY || path.join(certDir, "key.pem");
  const haveCert = await fs
    .access(cert)
    .then(() => true)
    .catch(() => false);
  const args = ["sign", "--cert", cert, "--key", key];
  if (!haveCert) args.push("--self-signed");
  await mcpb([...args, mcpbFile]);
}

const isMain = fileURLToPath(import.meta.url) === path.resolve(process.argv[1] || "");
if (isMain && process.argv[2] === "setup") {
  const outFile = path.join(HERE, "dist", "palaia-setup.mcpb");
  buildSetupBundle({ outFile })
    .then(() => verifySetupBundle(outFile))
    .then(({ version, bytes }) => {
      console.log(`built, signed and checked ${outFile} (version ${version}, ${bytes} bytes)`);
    })
    .catch((err) => {
      console.error(err.stack || err.message);
      process.exit(1);
    });
} else if (isMain) {
  const outFile = path.join(HERE, "dist", "palaia.mcpb");
  buildBundle({ outFile })
    .then(() => {
      console.log(`built and signed ${outFile}`);
    })
    .catch((err) => {
      console.error(err.stack || err.message);
      process.exit(1);
    });
}
