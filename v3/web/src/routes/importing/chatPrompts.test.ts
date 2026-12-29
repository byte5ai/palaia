import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { expect, it } from "vitest";

import { chatPrompt } from "./chatPrompts";

const GUIDES = resolve(process.cwd(), "../server/src/palaia_hub/importers/guide_sources");

it.each(["chatgpt", "claude-ai", "gemini-app"])("asks %s what the hub's guide asks", (app) => {
  const guide = readFileSync(resolve(GUIDES, `${app}.md`), "utf-8");
  expect(guide).toContain(`\`\`\`text\n${chatPrompt(app)}\n\`\`\``);
});
