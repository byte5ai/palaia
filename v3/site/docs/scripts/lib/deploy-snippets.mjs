// SPEC-504 deliverable #1's drift test, made structurally impossible to
// fail silently: the onboarding page never retypes an install command —
// every snippet it shows is read straight out of v3/deploy's real files at
// build time, the same "extract, don't copy" rule extract.mjs already
// applies to the connect pages' client commands. If v3/deploy/README.md's
// Quick start section ever changes shape, this throws instead of quietly
// handing back the wrong (or an empty) block — `check-generated.mjs`-style
// honesty, applied to code fences instead of whole pages.
import { readFileSync } from "node:fs";
import path from "node:path";

// Resolved from `process.cwd()`, not `import.meta.url`: this module is
// imported by `src/pages/onboarding.astro`, which Vite bundles into a
// chunk under `dist/` at build time — `import.meta.url` there points at
// that *output* location, not this file's real path in the source tree,
// so a path relative to it would silently resolve somewhere under `dist/`
// instead of `v3/deploy`. `astro build`/`astro dev` are always run with
// this project (`v3/site/docs`) as the working directory (see the v3-ci.yml
// docs-site job's own `working-directory`), so `process.cwd()` is the
// stable anchor here — the same one `scripts/check-links.mjs` and
// `scripts/check-generated.mjs` use for `PROJECT_ROOT`, those two just via
// `import.meta.url` instead because they run standalone, never bundled.
// v3/site/docs -> v3/site -> v3 -> v3/deploy
export const DEPLOY_ROOT = path.resolve(process.cwd(), "../../deploy");
// v3/site/docs -> v3/site -> v3 (holds VERSION)
export const V3_ROOT = path.resolve(process.cwd(), "../..");

const FENCE_RE = /```bash\n([\s\S]*?)```/g;

/**
 * `v3/VERSION`'s content — the single source of truth the onboarding page
 * reads to decide whether the release-candidate channel note applies: only
 * before 3.0.0, the first final release, while `:stable` did not exist. The
 * same test `server/tests/test_version_drift.py` uses to gate every
 * `rc-channel-note`.
 */
export function loadVersion() {
  return readFileSync(path.join(V3_ROOT, "VERSION"), "utf8").trim();
}

export function isPrerelease() {
  return loadVersion().startsWith("3.0.0-");
}

/**
 * The one-line `get.palaia.ai` install command, read straight out of
 * `v3/deploy/get-palaia.sh`'s own header — the same extract-don't-copy rule
 * the snippets above follow. `get-palaia.sh` is the universal installer that
 * `get.palaia.ai` serves; its header documents the exact command, and the
 * onboarding page shows that verbatim rather than a hand-typed raw-GitHub URL.
 */
export function loadGetPalaiaCommand() {
  const scriptPath = path.join(DEPLOY_ROOT, "get-palaia.sh");
  const lines = readFileSync(scriptPath, "utf8").split("\n");
  let command = null;
  for (const line of lines) {
    const match = line.match(/^#\s+(curl\s.*get\.palaia\.ai.*)$/);
    if (match) {
      command = match[1].trim();
      break;
    }
  }
  if (!command || !command.includes("get.palaia.ai")) {
    throw new Error(
      `deploy-snippets: could not extract the get.palaia.ai command from ${scriptPath}'s ` +
        `header — its shape changed; update this extractor to match (never hand-copy).`,
    );
  }
  return command;
}

function bashFences(text) {
  return [...text.matchAll(FENCE_RE)].map((m) => m[1].trimEnd());
}

/**
 * The "one thing to paste" commands the onboarding page shows, read from
 * `v3/deploy/README.md`'s own "Quick start" section — its four ```bash
 * fences, in order: the Linux `docker run` one-liner (host network, so
 * `palaia.local` reaches the local network — issue #619), the Docker
 * Desktop one (the port published instead), the `docker compose up -d`
 * pair, and the convenience `curl | bash` script. Each is sanity-checked
 * against substrings only that command could contain, so a reordering (not
 * just a removal) is caught too.
 */
export function loadDeploySnippets() {
  const readmePath = path.join(DEPLOY_ROOT, "README.md");
  const readme = readFileSync(readmePath, "utf8");
  const fences = bashFences(readme);

  const checks = [
    ["docker run", "--network host"],
    ["docker run", "-p 8420:8420"],
    ["cd v3/deploy && docker compose up -d"],
    ["curl -fsSL"],
  ];
  checks.forEach((needles, index) => {
    const fence = fences[index];
    const missing = needles.find((needle) => !fence || !fence.includes(needle));
    if (missing !== undefined) {
      throw new Error(
        `deploy-snippets: expected ${readmePath}'s Quick start fence #${index} to contain ` +
          `${JSON.stringify(missing)} — the section's shape changed; update this extractor ` +
          `to match (never hand-copy the command instead).`,
      );
    }
  });

  return {
    dockerRun: fences[0],
    dockerRunDesktop: fences[1],
    compose: fences[2],
    curlInstall: fences[3],
  };
}

/**
 * SPEC-601: the whole `v3/deploy/cloud-init.yaml` file, read verbatim —
 * the rented-server onboarding entry's "paste this file" snippet is this
 * text and nothing else, never a hand-copied excerpt. Unlike the three
 * commands above (fences lifted out of README.md's prose), this is the one
 * snippet that is itself a real file meant to be pasted whole into a cloud
 * provider's user-data field, so it is read directly rather than extracted
 * from a fence.
 */
export function loadCloudInitTemplate() {
  const cloudInitPath = path.join(DEPLOY_ROOT, "cloud-init.yaml");
  const cloudInit = readFileSync(cloudInitPath, "utf8").trimEnd();

  if (!cloudInit.startsWith("#cloud-config")) {
    throw new Error(
      `deploy-snippets: ${cloudInitPath} no longer opens with '#cloud-config' — cloud-init ` +
        `would ignore it; update this extractor's expectation to match a real change, never ` +
        `paste a different opening line here instead.`,
    );
  }
  if (!cloudInit.includes("tskey-REPLACE_ME")) {
    throw new Error(
      `deploy-snippets: ${cloudInitPath} no longer contains the 'tskey-REPLACE_ME' placeholder ` +
        `the onboarding page tells readers to look for — update both together.`,
    );
  }

  return cloudInit;
}

/**
 * The Synology guide pastes `v3/deploy/docker-compose.yml` into Container
 * Manager's project editor verbatim — the whole point being that a reader
 * pastes the same file this repository actually ships, never a hand-typed
 * approximation of it. Sanity-checked against substrings only the real
 * file has, so a shape change (a renamed service, a moved volume) is
 * caught the same way `loadDeploySnippets()`'s own checks are, rather than
 * silently handing back a stale or empty file.
 */
export function loadComposeFile() {
  const composePath = path.join(DEPLOY_ROOT, "docker-compose.yml");
  const compose = readFileSync(composePath, "utf8").trimEnd();

  const checks = ["services:", "hub:", "image: ghcr.io/byte5ai/palaia:stable", "palaia_home:/data", "volumes:"];
  for (const needle of checks) {
    if (!compose.includes(needle)) {
      throw new Error(
        `deploy-snippets: expected ${composePath} to contain ${JSON.stringify(needle)} — ` +
          "the file's shape changed; update this extractor to match (never hand-copy the file instead).",
      );
    }
  }

  return compose;
}
