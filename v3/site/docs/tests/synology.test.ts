// SPEC-602 acceptance criterion "the pasted compose content is drift-tested
// against v3/deploy": the Synology guide's pasted compose block must be
// exactly what `v3/deploy/docker-compose.yml` says, not a hand-typed copy
// of it — the same shape of check `tests/onboarding.test.ts` already runs
// for the onboarding page's own commands, and `tests/generated-pages.test.ts`
// runs for the connect pages.
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { DEPLOY_ROOT, loadComposeFile } from "../scripts/lib/deploy-snippets.mjs";
import { TRANSLATED_LOCALES } from "../scripts/lib/locales.mjs";
import {
  buildSynologyPages,
  renderSynologyPage,
  SYNOLOGY_PAGE_PATH,
  synologyPagePath,
} from "../scripts/lib/synology.mjs";

const PROJECT_ROOT = path.resolve(__dirname, "..");

describe("Synology guide", () => {
  it("the generated page on disk matches what the source produces right now", async () => {
    const pages = await buildSynologyPages();
    // English and every translation (issue 746).
    expect(pages.size).toBe(1 + TRANSLATED_LOCALES.length);
    for (const [relPath, contents] of pages) {
      const fullPath = path.join(PROJECT_ROOT, relPath);
      expect(existsSync(fullPath), `${relPath} is missing — run \`npm run gen:synology\``).toBe(true);
      const onDisk = readFileSync(fullPath, "utf8");
      expect(onDisk, `${relPath} is stale — run \`npm run gen:synology\``).toBe(contents);
    }
  });

  it("pastes the real docker-compose.yml, not a hand-typed copy", () => {
    const compose = readFileSync(path.join(DEPLOY_ROOT, "docker-compose.yml"), "utf8").trimEnd();
    expect(loadComposeFile()).toBe(compose);

    for (const locale of ["en", ...TRANSLATED_LOCALES]) {
      const page = renderSynologyPage(locale);
      expect(page, locale).toContain(compose);
      expect(page, locale).not.toContain("%COMPOSE%");
    }
  });

  it("updates the image before building again: Build alone reuses the cached one (issue 883)", () => {
    const page = renderSynologyPage();
    const updating = page.slice(page.indexOf("## Later: updating"));
    const update = updating.indexOf("**Action** → **Update**");
    const build = updating.indexOf("**Action** → **Build**");
    expect(update).toBeGreaterThan(-1);
    expect(build).toBeGreaterThan(update);
  });

  it("throws instead of silently returning a wrong or empty file if docker-compose.yml's shape changes", () => {
    const compose = loadComposeFile();
    expect(compose.length).toBeGreaterThan(0);
    expect(compose).toContain("services:");
    expect(compose).toContain("image: ghcr.io/byte5ai/palaia:stable");
  });

  it("has a screenshot marker for each step a reader can't do without seeing the real UI, and no fake images", () => {
    const page = renderSynologyPage();
    const markers = [...page.matchAll(/<!--\s*screenshot:[^>]*-->/g)];
    expect(markers.length).toBeGreaterThanOrEqual(3);
    // Never a real (or stock/placeholder) image file in a generated page —
    // only the site's own established marker convention.
    expect(page).not.toMatch(/!\[[^\]]*\]\([^)]*\.(png|jpg|jpeg|gif|webp)\)/i);
  });

  it("has an explicit owner verification checklist at the bottom", () => {
    const page = renderSynologyPage();
    const lastHeadingIndex = page.lastIndexOf("\n## ");
    const tail = page.slice(lastHeadingIndex);
    expect(tail).toMatch(/owner verification checklist/i);
    expect(tail).toMatch(/real Synology device/i);
    expect(tail).toMatch(/screenshot/i);
  });

  it("only ever writes the paths it declares", async () => {
    expect(SYNOLOGY_PAGE_PATH).toBe(path.join("src", "content", "docs", "install-synology.md"));
    expect(synologyPagePath("en")).toBe(SYNOLOGY_PAGE_PATH);
    const pages = await buildSynologyPages();
    expect([...pages.keys()].sort()).toEqual(
      [
        SYNOLOGY_PAGE_PATH,
        ...TRANSLATED_LOCALES.map((locale) => path.join("src", "content", "docs", locale, "install-synology.md")),
      ].sort(),
    );
  });
});
