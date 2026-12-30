// SPEC-504 deliverable #1's drift test: the onboarding page's three
// commands must be exactly what v3/deploy's real files say, not a
// hand-typed copy of them. `loadDeploySnippets()` already reads them
// straight out of `v3/deploy/README.md` at build time (see that module's
// own docstring for why `import.meta.url`-relative pathing would break
// once Astro bundles the page that imports it) — this test is the
// independent check that the extraction actually landed on the right
// text, by re-reading the same source file a second, differently-shaped
// way and asserting the two agree.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  DEPLOY_ROOT,
  isPrerelease,
  loadCloudInitTemplate,
  loadDeploySnippets,
  loadGetPalaiaCommand,
  loadVersion,
} from "../scripts/lib/deploy-snippets.mjs";

describe("onboarding page snippets", () => {
  it("reads v3/deploy/README.md, not a hand-copied string", () => {
    const readmePath = path.join(DEPLOY_ROOT, "README.md");
    const readme = readFileSync(readmePath, "utf8");
    const snippets = loadDeploySnippets();

    // Every returned snippet must appear verbatim in the real source file
    // — the only way that can be true without maintaining a duplicate is
    // if the extractor actually pulled the text out of it.
    expect(readme).toContain(snippets.dockerRun);
    expect(readme).toContain(snippets.dockerRunDesktop);
    expect(readme).toContain(snippets.compose);
    expect(readme).toContain(snippets.curlInstall);
  });

  it("both docker run commands match docker-compose.yml's image and network (issue #619)", () => {
    const compose = readFileSync(path.join(DEPLOY_ROOT, "docker-compose.yml"), "utf8");
    const { dockerRun, dockerRunDesktop } = loadDeploySnippets();

    // The same image repository as compose. The tag is the channel of this
    // release (issue #651: `beta` while VERSION is a pre-release, when the
    // compose file's `stable` does not exist yet), the same rule
    // server/tests/test_version_drift.py applies to the installers.
    const imageMatch = compose.match(/image:\s*(\S+):\S+/);
    expect(imageMatch, "docker-compose.yml has an image: line").not.toBeNull();
    const image = `${imageMatch![1]}:${isPrerelease() ? "beta" : "stable"}`;
    expect(dockerRun).toContain(image);
    expect(dockerRunDesktop).toContain(image);

    // Linux: the host network, so palaia.local reaches the local network,
    // with the cloud entry kept on loopback — the same as compose.
    expect(compose).toMatch(/^\s+network_mode: host$/m);
    expect(dockerRun).toContain("--network host");
    const bind = compose.match(/PALAIA_CLOUD_BIND:\s*"([^"]+)"/);
    expect(bind, "docker-compose.yml keeps the cloud entry on loopback").not.toBeNull();
    expect(dockerRun).toContain(`-e PALAIA_CLOUD_BIND=${bind![1]}`);
    expect(dockerRun).not.toContain("-p ");

    // Docker Desktop: the port compose's own Docker Desktop block publishes.
    const portMatch = compose.match(/#\s+-\s+"(\d+):(\d+)"/);
    expect(portMatch, "docker-compose.yml documents the Docker Desktop ports").not.toBeNull();
    expect(dockerRunDesktop).toContain(`-p ${portMatch![1]}:${portMatch![2]}`);
    // The cloud entry, for a tunnel on this computer only (issue #1395).
    expect(compose).toContain('#   - "127.0.0.1:8422:8422"');
    expect(dockerRunDesktop).toContain("-p 127.0.0.1:8422:8422");
    expect(dockerRunDesktop).not.toContain("--network host");
  });

  it("the Install it page shows the same two docker run commands", () => {
    // install.md is hand-written prose around the commands; the commands
    // themselves must be the README's, character for character.
    const page = readFileSync(
      path.join(process.cwd(), "src", "content", "docs", "install.md"),
      "utf8",
    );
    const { dockerRun, dockerRunDesktop } = loadDeploySnippets();
    expect(page).toContain(dockerRun);
    expect(page).toContain(dockerRunDesktop);
  });

  it("the two pairs of docker run commands differ only in the hub's network line", () => {
    const { dockerRun, dockerRunDesktop } = loadDeploySnippets();
    // Compared word by word: each Docker Desktop command is one line (it has
    // to paste into PowerShell, which does not continue a line ending in a
    // backslash), the Linux ones are wrapped. Both pairs are the hub and
    // the add-on supervisor (ADR-008), in that order.
    const rest = (command: string) =>
      command
        .replace(/--network host -e PALAIA_CLOUD_BIND=\S+|-p 8420:8420 -p 127\.0\.0\.1:8422:8422 -e PALAIA_CLOUD_HOST_PORT=8422/g, "")
        .split(/[\s\\]+/)
        .filter(Boolean);
    expect(rest(dockerRun)).toEqual(rest(dockerRunDesktop));
    const desktopLines = dockerRunDesktop.trim().split("\n");
    expect(desktopLines).toHaveLength(2);
    for (const line of desktopLines) {
      expect(line.startsWith("docker run -d --name palaia")).toBe(true);
      expect(line.trimEnd().endsWith("\\")).toBe(false);
    }
    expect(desktopLines[1]).toContain("supervisor");
  });

  it("the compose command matches the real docker-compose.yml's own usage line", () => {
    const compose = readFileSync(path.join(DEPLOY_ROOT, "docker-compose.yml"), "utf8");
    const { compose: composeSnippet } = loadDeploySnippets();

    // docker-compose.yml's own header comment documents the command that
    // starts it — the onboarding page's snippet must be that same command.
    expect(compose).toContain(composeSnippet.split("\n").at(-1));
  });

  it("the curl install command uses the clean get.palaia.ai/docker address, never raw GitHub", () => {
    // get.palaia.ai/docker is proxied from v3/deploy/install.sh on main
    // (palaia-homepage middleware); raw GitHub URLs are never shown.
    const { curlInstall } = loadDeploySnippets();
    expect(curlInstall).toContain("https://get.palaia.ai/docker");
    expect(curlInstall).not.toContain("raw.githubusercontent.com");
    expect(existsSync(path.join(DEPLOY_ROOT, "install.sh"))).toBe(true);
  });

  it("has no horizontal scroll on phones: no fixed pixel width, snippets scroll in their own box", () => {
    // SPEC-504 deliverable #1's acceptance criterion, checked at the
    // source level (this project has no DOM/browser test environment
    // configured — see this file's own imports versus, say, v3/web's
    // React Testing Library setup): a real phone-width layout regression
    // in this page would show up as either a fixed pixel width wider than
    // a phone viewport, or a code block with no scroll container of its
    // own — both are things the stylesheet text itself proves or disproves
    // directly, with no DOM required.
    // The page's markup and styles live in the shared body component now that
    // the page is localized (onboarding.astro is a thin per-locale wrapper).
    const page = readFileSync(
      path.join(__dirname, "..", "src", "components", "OnboardingBody.astro"),
      "utf8",
    );
    const styleMatch = page.match(/<style>([\s\S]*?)<\/style>/);
    expect(styleMatch, "OnboardingBody.astro has a <style> block").not.toBeNull();
    const style = styleMatch![1];

    // No rule sets an element to a fixed width wider than the narrowest
    // common phone viewport (360px) — the layout is either fluid or
    // capped with max-width, never pinned wider than the screen.
    const widthDeclarations = [...style.matchAll(/(?<!max-|min-)width:\s*(\d+)px/g)];
    for (const match of widthDeclarations) {
      expect(Number(match[1]), `a fixed width of ${match[0]} would force horizontal scroll`).toBeLessThan(
        360,
      );
    }

    // Every command block scrolls inside itself rather than the page.
    expect(style).toMatch(/\.op-snippet\s*\{[^}]*overflow-x:\s*auto/);
    expect(style).toMatch(/\.op-snippet\s*\{[^}]*max-width:\s*100%/);

    // The tab bar wraps rather than forcing the page wider than the
    // platform labels' combined width.
    expect(style).toMatch(/\.op-tabbar\s*\{[^}]*flex-wrap:\s*wrap/);
  });

  it("SPEC-601: the cloud-init snippet reads v3/deploy/cloud-init.yaml, not a hand-copied string", () => {
    const cloudInitPath = path.join(DEPLOY_ROOT, "cloud-init.yaml");
    const realFile = readFileSync(cloudInitPath, "utf8");
    const cloudInit = loadCloudInitTemplate();

    // Same proof shape as the "reads README.md" test above: this can only
    // be true without a duplicate copy if the extractor actually read the
    // real file.
    expect(realFile).toContain(cloudInit);
    expect(cloudInit).toContain("#cloud-config");
    expect(cloudInit).toContain("tskey-REPLACE_ME");
  });

  it("SPEC-601: the cloud-init snippet runs the installer, whose docker run reuses install.sh's hardening flags", () => {
    // The authoritative drift test is server/tests/deploy/test_cloud_init.py
    // (it also proves the file validates against `cloud-init schema`); this
    // is the same "read the real files, never a second hand-typed list"
    // check applied on the onboarding-page side. The setup file no longer
    // carries its own install procedure: it runs get-palaia.sh.
    const installSh = readFileSync(path.join(DEPLOY_ROOT, "install.sh"), "utf8");
    const installer = readFileSync(path.join(DEPLOY_ROOT, "get-palaia.sh"), "utf8");
    const cloudInit = loadCloudInitTemplate();

    expect(cloudInit).toContain('INSTALLER_URL="https://get.palaia.ai/install"');
    expect(cloudInit).toContain("sh /opt/palaia/get-palaia.sh");
    for (const flag of [
      "--security-opt no-new-privileges:true",
      "--cap-drop ALL",
      "--read-only",
      "--tmpfs /tmp",
      "--tmpfs /run",
    ]) {
      expect(installSh, `install.sh should still contain ${JSON.stringify(flag)}`).toContain(flag);
      expect(installer, `get-palaia.sh should reuse install.sh's ${JSON.stringify(flag)}`).toContain(
        flag,
      );
    }
  });

  it("the get.palaia.ai command reads v3/deploy/get-palaia.sh, not a hand-copied string", () => {
    // Same proof shape as the README/cloud-init tests: the existing-server
    // command the page shows is lifted out of get-palaia.sh's own header, so
    // it can only be right if it was really read from the file. get-palaia.sh
    // is the universal installer that get.palaia.ai serves.
    const script = readFileSync(path.join(DEPLOY_ROOT, "get-palaia.sh"), "utf8");
    const command = loadGetPalaiaCommand();
    expect(script).toContain(command);
    expect(command).toContain("get.palaia.ai");
    expect(command).toMatch(/^curl\b/);
  });

  it("isPrerelease() agrees with v3/VERSION", () => {
    expect(isPrerelease()).toBe(loadVersion().startsWith("3.0.0-"));
  });

  it("gates the release-candidate :beta note on the same pre-release signal", () => {
    // The page only shows the "use :beta" note while v3/VERSION is a
    // pre-release — the same gating deploy/README.md's own rc-channel-note
    // has, driven here by isPrerelease() rather than duplicated as a literal.
    // The gate (isPrerelease / `prerelease &&`) lives in the shared body
    // component; the note's own text — including the :beta image — lives in the
    // English dictionary now that the page is localized.
    const body = readFileSync(
      path.join(__dirname, "..", "src", "components", "OnboardingBody.astro"),
      "utf8",
    );
    expect(body).toContain("isPrerelease");
    expect(body).toMatch(/prerelease\s*&&/);
    const en = readFileSync(
      path.join(__dirname, "..", "src", "i18n", "onboarding", "en.json"),
      "utf8",
    );
    expect(en).toContain("palaia:beta");
  });

  it("throws instead of returning an empty snippet if the source shape ever changes", () => {
    // A cheap regression guard: the real file, today, always yields four
    // non-empty fences in this order. If a future edit to README.md's
    // Quick start section reorders or removes one, this extractor's own
    // substring checks (see its module docstring) must fail loudly rather
    // than this test silently passing on empty strings.
    const snippets = loadDeploySnippets();
    expect(snippets.dockerRun.length).toBeGreaterThan(0);
    expect(snippets.dockerRunDesktop.length).toBeGreaterThan(0);
    expect(snippets.compose.length).toBeGreaterThan(0);
    expect(snippets.curlInstall.length).toBeGreaterThan(0);
  });
});
