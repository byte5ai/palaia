/**
 * Issue #1074: the CI-built bundle declares the usage skill the hub serves
 * as an MCP prompt, with the text of `v3/clients/skills/palaia-memory/SKILL.md`
 * (its body, without the frontmatter) — the one source every shipped copy
 * of the skill is made from. The hub's own per-download bundle does the
 * same (`server/tests/clients/test_skill_delivery_drift.py`).
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

import { stagedManifest, usageSkillPrompt } from "../build.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SKILL = path.join(HERE, "..", "..", "..", "clients", "skills", "palaia-memory", "SKILL.md");

test("the staged manifest declares palaia-memory with the skill's own text", () => {
  const source = readFileSync(SKILL, "utf8");
  const [, head, body] = /^---\n([\s\S]*?)\n---\n([\s\S]*)$/.exec(source);
  const template = JSON.parse(readFileSync(path.join(HERE, "..", "manifest.template.json"), "utf8"));
  const manifest = stagedManifest(template, "9.9.9");

  assert.equal(manifest.version, "9.9.9");
  assert.equal(manifest.prompts_generated, true);
  assert.equal(manifest.prompts.length, 1);
  const [prompt] = manifest.prompts;
  assert.equal(prompt.name, "palaia-memory");
  assert.equal(`description: ${prompt.description}`, head.split("\n").find((l) => l.startsWith("description:")));
  assert.equal(prompt.text, `${body.trim()}\n`);
  // MCPB fills `${arguments.…}` into a prompt's text; the skill must hold none.
  assert.ok(!prompt.text.includes("${"));
});

test("without the skills next to it, the bundle declares no prompt", () => {
  assert.equal(usageSkillPrompt(path.join(HERE, "no-such-folder")), null);
  const manifest = stagedManifest({ name: "palaia" }, "1.0.0", null);
  assert.deepEqual(manifest, { name: "palaia", version: "1.0.0" });
});
