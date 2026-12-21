import { describe, expect, it } from "vitest";

import type { AiToolsView, ModelView, SetupStatus } from "./api/client";
import { modelName, tidyUpNeed } from "./tidyUp";

const MODEL: ModelView = {
  choice: "none",
  tool: null,
  api: null,
  providers: [
    {
      id: "anthropic",
      label: "Anthropic",
      default_model: "claude-haiku-4-5",
      needs_base_url: false,
      key_secret: "model-api-key-anthropic",
      default_price_input_per_mtok: 1,
      default_price_output_per_mtok: 5,
    },
  ],
  usage: null,
  runner_override: false,
  curator_active: false,
};

const SETUP = { skipped: [], consolidation_unanswered: [] } as unknown as SetupStatus;

function tools(state: string, tool = "claude"): AiToolsView {
  return { available: true, tools: [{ tool, label: "Claude Code", state }] } as unknown as AiToolsView;
}

describe("tidyUpNeed (issue 1221)", () => {
  it("knows nothing until the model and the setup answered", () => {
    expect(tidyUpNeed(null, SETUP, [], null)).toBeNull();
    expect(tidyUpNeed(MODEL, null, [], null)).toBeNull();
  });

  it("asks for a model unless 'Don't tidy up' was answered or a runner is set on the server", () => {
    expect(tidyUpNeed(MODEL, SETUP, [], null)).toEqual({ kind: "model" });
    expect(tidyUpNeed(MODEL, { ...SETUP, skipped: ["model"] }, [], null)).toBeNull();
    expect(tidyUpNeed({ ...MODEL, curator_active: true }, SETUP, [], null)).toBeNull();
  });

  it("names why the chosen AI tool cannot work", () => {
    const claude = { ...MODEL, choice: "tool" as const, tool: "claude" as const };
    expect(tidyUpNeed(claude, SETUP, [], tools("signed_out"))).toEqual({
      kind: "broken",
      reason: "signed-out",
      tool: "Claude Code",
    });
    expect(tidyUpNeed(claude, SETUP, [], tools("not_installed"))).toMatchObject({ reason: "missing" });
    expect(tidyUpNeed(claude, SETUP, [], tools("cannot_confine"))).toMatchObject({ reason: "unusable" });
    expect(tidyUpNeed(claude, SETUP, [], tools("signed_in", "codex"))).toMatchObject({ reason: "missing" });
    expect(tidyUpNeed(claude, SETUP, [], tools("signed_in"))).toBeNull();
    // Still checking, or no helper to ask: no warning on a guess.
    expect(tidyUpNeed(claude, SETUP, [], tools("checking"))).toBeNull();
    expect(tidyUpNeed(claude, SETUP, [], null)).toBeNull();
  });

  it("decides the 'when' note only once the chosen tool's check has a verdict (issue 1225)", () => {
    const claude = { ...MODEL, choice: "tool" as const, tool: "claude" as const };
    const open = { ...SETUP, consolidation_unanswered: ["work"] };
    expect(tidyUpNeed(claude, open, ["work"], undefined)).toBeNull();
    expect(tidyUpNeed(claude, open, ["work"], tools("checking"))).toBeNull();
    expect(tidyUpNeed(claude, open, ["work"], tools("signed_in"))).toEqual({
      kind: "when",
      memories: ["work"],
    });
    // No helper to ask: the note does not wait for an answer that never comes.
    expect(tidyUpNeed(claude, open, ["work"], null)).toEqual({ kind: "when", memories: ["work"] });
  });

  it("warns when the API key reached its limit", () => {
    const api = {
      ...MODEL,
      choice: "api" as const,
      usage: { month: "2026-12", cost_usd: 5, input_tokens: 1, output_tokens: 1, runs: 1, limit_reached: true },
    };
    expect(tidyUpNeed(api, SETUP, [], null)).toEqual({ kind: "broken", reason: "limit", tool: null });
  });

  it("asks when to tidy up only for memories the owner can write to", () => {
    const working = { ...MODEL, choice: "tool" as const, tool: "claude" as const };
    const open = { ...SETUP, consolidation_unanswered: ["work", "shared"] };
    expect(tidyUpNeed(working, open, ["work"], tools("signed_in"))).toEqual({ kind: "when", memories: ["work"] });
    expect(tidyUpNeed(working, open, [], tools("signed_in"))).toBeNull();
    // The list of memories not known yet: every open one counts.
    expect(tidyUpNeed(working, open, null, tools("signed_in"))).toEqual({
      kind: "when",
      memories: ["work", "shared"],
    });
  });
});

describe("modelName", () => {
  it("names the AI tool, or the provider and model", () => {
    expect(modelName({ ...MODEL, choice: "tool", tool: "agy" })).toBe("Antigravity");
    expect(
      modelName({ ...MODEL, choice: "api", api: { provider: "anthropic", model: "claude-haiku-4-5" } } as ModelView),
    ).toBe("Anthropic (claude-haiku-4-5)");
    expect(modelName(MODEL)).toBeNull();
  });
});
