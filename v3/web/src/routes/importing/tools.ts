/**
 * The tools of the import page as a person knows them. The hub names its
 * readers (`importers/registry.py`); several of them can belong to one tool
 * (Joplin's Markdown and its JEX export), which is then one choice here.
 * A reader the hub has and this list does not is shown under its own label.
 */
import type { ImportSources } from "../../lib/api/client";

export type ToolGroup = "chat" | "notes" | "memory" | "coding";
export const GROUPS: ToolGroup[] = ["chat", "notes", "memory", "coding"];

export type ImportSource = ImportSources["sources"][number];

export interface Tool {
  /** The address (`?tool=`), and what a test finds it by. */
  id: string;
  name: string;
  /** Two letters in place of a logo. */
  mark: string;
  group: ToolGroup;
  /** The hub's readers of it; the first one can connect, if any can. */
  sources: ImportSource[];
}

const KNOWN: [id: string, name: string, mark: string, group: ToolGroup, sources: string[]][] = [
  ["chatgpt", "ChatGPT", "Cg", "chat", ["chatgpt"]],
  ["claude-ai", "claude.ai", "Cl", "chat", ["claude-ai"]],
  ["gemini-app", "Gemini", "Ge", "chat", ["gemini-app"]],
  ["notion", "Notion", "No", "notes", ["notion"]],
  ["obsidian", "Obsidian", "Ob", "notes", ["obsidian"]],
  ["evernote", "Evernote", "Ev", "notes", ["evernote"]],
  ["apple-notes", "Apple Notes", "An", "notes", ["apple-notes"]],
  ["bear", "Bear", "Be", "notes", ["bear"]],
  ["joplin", "Joplin", "Jo", "notes", ["joplin", "joplin-jex"]],
  ["logseq", "Logseq", "Lo", "notes", ["logseq"]],
  ["roam", "Roam Research", "Ro", "notes", ["roam"]],
  ["foam", "Foam", "Fo", "notes", ["foam"]],
  ["dendron", "Dendron", "De", "notes", ["dendron"]],
  ["markdown", "Markdown", "Md", "notes", ["markdown"]],
  ["basic-memory", "basic-memory", "bm", "memory", ["basic-memory"]],
  ["mem0", "Mem0", "M0", "memory", ["mem0"]],
  ["mempalace", "MemPalace", "Mp", "memory", ["mempalace", "mempalace-export"]],
  ["zep", "Zep", "Ze", "memory", ["zep"]],
  ["graphiti", "Graphiti", "Gr", "memory", ["graphiti"]],
  ["supermemory", "Supermemory", "Su", "memory", ["supermemory"]],
  ["honcho", "Honcho", "Ho", "memory", ["honcho"]],
  ["hindsight", "Hindsight", "Hi", "memory", ["hindsight"]],
  ["letta", "Letta", "Le", "memory", ["letta", "letta-af"]],
  ["openviking", "OpenViking", "Ov", "memory", ["openviking"]],
  ["holographic", "Holographic", "Hg", "memory", ["holographic"]],
  ["v2", "palaia v2", "p2", "memory", ["v2"]],
  ["claude-code", "Claude Code CLI", "Cc", "coding", ["claude-code"]],
  ["codex", "Codex", "Cx", "coding", ["codex"]],
  ["gemini-cli", "Gemini CLI", "Gc", "coding", ["gemini-cli"]],
  ["cursor", "Cursor", "Cu", "coding", ["cursor"]],
  ["cline", "Cline", "Ci", "coding", ["cline"]],
  ["openclaw", "OpenClaw", "Oc", "coding", ["openclaw", "openclaw-lancedb", "openclaw-intents"]],
  ["hermes", "Hermes Agent", "He", "coding", ["hermes"]],
];

/** Shown before "All tools", in this order, as far as there is room. */
const FIRST = ["chatgpt", "claude-ai", "gemini-app", "notion", "obsidian", "evernote", "basic-memory", "mem0"];
const FIRST_SHOWN = 7;

export function toolsOf(sources: ImportSource[]): Tool[] {
  const left = new Map(sources.map((source) => [source.name, source]));
  const tools: Tool[] = [];
  for (const [id, name, mark, group, names] of KNOWN) {
    const own = names.flatMap((n) => left.get(n) ?? []);
    if (own.length === 0) continue;
    own.forEach((source) => left.delete(source.name));
    tools.push({ id, name, mark, group, sources: own });
  }
  for (const source of left.values()) {
    const mark = source.label.slice(0, 2);
    tools.push({ id: source.name, name: source.label, mark, group: "memory", sources: [source] });
  }
  return tools;
}

/** The tools most people come from; `connected` ones have their own place. */
export function firstTools(tools: Tool[], connected: Set<string>): Tool[] {
  return FIRST.flatMap((id) => tools.find((tool) => tool.id === id && !connected.has(id)) ?? []).slice(
    0,
    FIRST_SHOWN,
  );
}

/** The tool a job's source belongs to. */
export function toolOf(tools: Tool[], source: string | null | undefined): Tool | null {
  return tools.find((tool) => tool.sources.some((own) => own.name === source)) ?? null;
}

/** What an uploaded export of `tool` is read as: palaia tells a tool's
 * several exports apart by itself. */
export function fileSource(tool: Tool | null): string {
  const [only, ...more] = tool?.sources ?? [];
  return only && more.length === 0 ? only.name : "auto";
}
