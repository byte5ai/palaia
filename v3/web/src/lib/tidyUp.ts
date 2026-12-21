/**
 * Whether tidying up needs the owner's attention, and why (issue 1221). One
 * answer for the Overview's note and the "Set up tidying" page, so both
 * agree on what is open:
 *
 * - `model`: no model is chosen, nothing else runs the curator, and nobody
 *   answered "Don't tidy up";
 * - `broken`: a model is chosen but cannot work right now (the AI tool is
 *   signed out, gone or cannot be confined; the API key's monthly limit is
 *   reached);
 * - `when`: a model works, and memories the owner can write to have no
 *   answer to "when to tidy up" yet.
 */
import type { AiToolsView, ModelView, SetupStatus } from "./api/client";

export const TOOL_LABELS: Record<string, string> = {
  claude: "Claude Code",
  codex: "Codex",
  agy: "Antigravity",
  grok: "Grok Build",
};

export type BrokenReason = "signed-out" | "missing" | "unusable" | "limit";

export type TidyUpNeed =
  | { kind: "model" }
  | { kind: "broken"; reason: BrokenReason; tool: string | null }
  | { kind: "when"; memories: string[] };

/** The memories without an answer that the owner can change; a read-only
 * one cannot be tidied up, so it never holds the note open. `writable` is
 * `null` while the list of memories is not known. */
export function unansweredWritable(setup: SetupStatus, writable: string[] | null): string[] {
  const open = setup.consolidation_unanswered ?? [];
  return writable === null ? open : open.filter((memory) => writable.includes(memory));
}

/** `null` when nothing is open, or not known yet. `tools` is only needed
 * (and only read) while an AI tool is the chosen model: `undefined` while its
 * list has not answered, `null` when it could not be read. Until the list
 * answered, and while the chosen tool is still being checked, nothing is
 * known yet (issue 1225): a note shown then could switch under the owner. */
export function tidyUpNeed(
  model: ModelView | null,
  setup: SetupStatus | null,
  writable: string[] | null,
  tools: AiToolsView | null | undefined,
): TidyUpNeed | null {
  if (model === null || setup === null) return null;
  // A runner command in config.yaml also runs the curator (`curator_active`).
  const runs = model.choice !== "none" || model.curator_active;
  if (!runs) return setup.skipped.includes("model") ? null : { kind: "model" };

  if (model.choice === "tool" && model.tool && tools === undefined) return null;
  if (model.choice === "tool" && model.tool && tools?.available) {
    const row = tools.tools.find((candidate) => candidate.tool === model.tool);
    if (row?.state === "checking") return null;
    const tool = row?.label ?? TOOL_LABELS[model.tool] ?? model.tool;
    if (!row || row.state === "not_installed") return { kind: "broken", reason: "missing", tool };
    if (row.state === "signed_out") return { kind: "broken", reason: "signed-out", tool };
    if (row.state === "cannot_confine") return { kind: "broken", reason: "unusable", tool };
  }
  if (model.choice === "api" && model.usage?.limit_reached) {
    return { kind: "broken", reason: "limit", tool: null };
  }

  const memories = unansweredWritable(setup, writable);
  return memories.length > 0 ? { kind: "when", memories } : null;
}

/** The chosen model in words: the AI tool's name, or the API provider and
 * model; `null` when none is chosen. */
export function modelName(model: ModelView): string | null {
  if (model.choice === "tool" && model.tool) return TOOL_LABELS[model.tool] ?? model.tool;
  if (model.choice === "api" && model.api) {
    const provider = model.providers.find((p) => p.id === model.api?.provider);
    const label = provider?.label ?? model.api.provider;
    return model.api.model ? `${label} (${model.api.model})` : label;
  }
  return null;
}
