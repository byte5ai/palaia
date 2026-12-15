/**
 * The skill packages the connect page can hand a client (SPEC-207 #3).
 *
 * A memory nobody consults is a filing cabinet. The skills are what turn the
 * hub's tools into something an agent reaches for on its own, so the connect
 * flow offers them right where a client is being wired up — but only to
 * clients that can actually load one, which is what `SkillSupport` on each
 * catalog entry decides.
 *
 * The text is not restated here: every package is imported straight from
 * `v3/clients/skills/**` with `?raw`, and the name and one-line summary shown
 * in the UI are read out of that file's own frontmatter. There is exactly one
 * copy of every word a user sees, and it is the file the agent loads — so the
 * page cannot drift from the skill, and "copy" hands over the real thing
 * rather than a paraphrase of it.
 */
import captureSource from "../../../clients/skills/palaia-capture/SKILL.md?raw";
import memorySource from "../../../clients/skills/palaia-memory/SKILL.md?raw";
import messengerSource from "../../../clients/skills/palaia-messenger/SKILL.md?raw";
import migrateSource from "../../../clients/skills/palaia-migrate/SKILL.md?raw";

/**
 * The texts of this file in English: the one source the entries below and
 * the docs site read. `skills.messages.ts` holds the same keys in every
 * language, and its `skillAudience` / `skillSupportIn` turn an entry into
 * the page's language. Menu and button names inside the Claude apps and
 * ChatGPT stay as their English interfaces show them.
 */
export const SKILL_TEXTS = {
  audienceMemory:
    "Start here. Teaches an agent both halves: look things up before it decides, and save what is worth keeping.",
  audienceCapture:
    "For a smaller or tightly budgeted agent: saving only, nothing about looking things up.",
  audienceMessenger:
    "For an agent working alongside other AI sessions on the same work: register, check in before starting, and reply or decline.",
  audienceMigrate:
    "For bringing an old memory over once: where each tool keeps it, how to get it out, and a preview before anything is written.",
  claudeFolderHeadline: "Save the folder, or load the whole package for one session.",
  claudeFolderStep1:
    "Create ~/.claude/skills/<name>/ and save SKILL.md into it — one folder per skill.",
  claudeFolderStep2:
    "Start a new session; the skill is offered from then on, and loads itself when a task needs it.",
  claudeFolderStep3:
    "Trying it out first: clone this repo and pass v3/clients as a plugin, which loads every skill in it for that session only.",
  claudeAppStep1:
    "Download SKILL.md and zip its folder (the folder name must match the skill's name).",
  claudeAppStep2:
    "In claude.ai, open Customize → Skills, click + → Create skill → Upload a skill, and choose the zip.",
  desktopHeadline: "Add it as a skill to your Claude account — Claude Desktop uses it too.",
  desktopStep3:
    "Claude Desktop picks it up with the same account — the memory itself still needs the extension.",
  claudeAiHeadline: "Add it as a skill to your Claude account.",
  claudeAiStep3:
    "It then applies to web, desktop, mobile and Cowork — the memory itself still needs the connector.",
  saveIntoFolder: "Save SKILL.md into a folder named after the skill.",
  codexHeadline: "Codex reads Agent Skills from its own skills directory.",
  codexStep2:
    "Move that folder into the skills directory Codex reads (shared with ChatGPT plugins since July 2026 — your Codex version's docs name the exact path).",
  codexStep3: "Start a new Codex session and the skill is available.",
  chatgptHeadline: "Skills and connectors live in one plugin directory, shared with Codex.",
  chatgptStep2: "Add it to the plugin directory ChatGPT and Codex share.",
  chatgptStep3:
    "The memory itself still needs the connector, and saving notes through it depends on your ChatGPT plan.",
  geminiHeadline: "Gemini CLI supports Agent Skills.",
  geminiStep2:
    "Put that folder in the skills directory your Gemini CLI version reads (its docs name the path).",
  geminiStep3: "Start a new session to pick it up.",
  grokReason:
    "Grok connects custom MCP servers but does not load SKILL.md packages, so there is nothing here to install. The memory still works — the tool descriptions carry their own guidance; you just have to ask for it.",
  lmStudioReason:
    "LM Studio is an MCP host, not a skill loader — it has no place to put a SKILL.md. The memory still works; put the same guidance in the model's system prompt, or ask for it directly.",
  genericNote:
    "If your tool reads SKILL.md folders (about forty do), these files work as they are: one folder per skill, SKILL.md inside it, in whichever directory your tool scans. If it does not, the memory still works without them.",
  unknownNote: "We have not checked whether this client loads SKILL.md packages.",
};
export type SkillTexts = typeof SKILL_TEXTS;

export interface SkillInstall {
  /** One line: how this client takes a skill. */
  headline: string;
  /** Ordered, concrete steps. */
  steps: string[];
  /** A copyable one-liner, where the client has one. */
  command?: string;
}

export type SkillSupport =
  | { kind: "supported"; install: SkillInstall }
  | { kind: "unsupported"; reason: string }
  /** Reads SKILL.md folders in principle, but we have not verified where. */
  | { kind: "unknown"; note: string };

export interface SkillPackage {
  /** Directory name under `v3/clients/skills/`, and the skill's declared name. */
  slug: string;
  /** The skill's own `description`, read from its frontmatter. */
  summary: string;
  /** Who this one is for — the choice a user actually has to make. */
  audience: string;
  /** The SKILL.md file, verbatim. */
  source: string;
}

/** Read one scalar key out of a SKILL.md frontmatter block. */
export function frontmatterValue(source: string, key: string): string {
  const match = /^---\r?\n([\s\S]*?)\r?\n---/.exec(source);
  if (!match) return "";
  const line = match[1]!
    .split(/\r?\n/)
    .find((candidate) => candidate.startsWith(`${key}:`));
  return line ? line.slice(key.length + 1).trim() : "";
}

function pkg(source: string, audience: string): SkillPackage {
  return {
    slug: frontmatterValue(source, "name"),
    summary: frontmatterValue(source, "description"),
    audience,
    source,
  };
}

export const SKILLS: SkillPackage[] = [
  pkg(memorySource, SKILL_TEXTS.audienceMemory),
  pkg(captureSource, SKILL_TEXTS.audienceCapture),
  pkg(messengerSource, SKILL_TEXTS.audienceMessenger),
  pkg(migrateSource, SKILL_TEXTS.audienceMigrate),
];

/** Issue 1053: where the skill files come from, for the docs site's connect
 * pages (Markdown). The dashboard shows the files right next to the steps,
 * under these labels (`components/SkillPanel.tsx`). */
export const SKILL_FILES_WHERE =
  "The skill files are in your palaia dashboard: open **AI apps** and choose the app. " +
  "**Install skill** has the main one, with **Copy the skill** and **Download SKILL.md**; " +
  "**More skills** has the others. They are also in the palaia repository, under " +
  "[`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills).";

export function skillBySlug(slug: string): SkillPackage | undefined {
  return SKILLS.find((skill) => skill.slug === slug);
}

// --- per-client support ------------------------------------------------
//
// Every claim below traces to MASTERPLAN §6 and the research dossier it
// cites (`v3/research/mcp-landscape-2026.md`): Agent Skills is an open
// standard with ~40 adopters, and the dossier names which of our matrix
// clients are among them. Where a client supports skills but we have not
// verified *where* it reads them from, the entry says so instead of
// inventing a path — a confidently wrong path costs a user more than an
// honest "check your tool's docs".

const CLAUDE_SKILLS_FOLDER: SkillInstall = {
  headline: SKILL_TEXTS.claudeFolderHeadline,
  steps: [
    SKILL_TEXTS.claudeFolderStep1,
    SKILL_TEXTS.claudeFolderStep2,
    SKILL_TEXTS.claudeFolderStep3,
  ],
  command: "claude --plugin-dir /path/to/palaia/v3/clients",
};

// The Claude apps (claude.ai on the web, Claude Desktop, mobile, Cowork)
// share one skills setting on the account — there is no folder on disk
// to save into. Claude Desktop therefore gets these steps, not Claude
// Code's `~/.claude/skills/` folder (issue 385).
const CLAUDE_APP_SKILLS_STEPS = [SKILL_TEXTS.claudeAppStep1, SKILL_TEXTS.claudeAppStep2];

const SKILL_SUPPORT: Record<string, SkillSupport> = {
  "claude-code-cli": { kind: "supported", install: CLAUDE_SKILLS_FOLDER },
  "claude-desktop": {
    kind: "supported",
    install: {
      headline: SKILL_TEXTS.desktopHeadline,
      steps: [...CLAUDE_APP_SKILLS_STEPS, SKILL_TEXTS.desktopStep3],
    },
  },
  "claude-ai": {
    kind: "supported",
    install: {
      headline: SKILL_TEXTS.claudeAiHeadline,
      steps: [...CLAUDE_APP_SKILLS_STEPS, SKILL_TEXTS.claudeAiStep3],
    },
  },
  codex: {
    kind: "supported",
    install: {
      headline: SKILL_TEXTS.codexHeadline,
      steps: [SKILL_TEXTS.saveIntoFolder, SKILL_TEXTS.codexStep2, SKILL_TEXTS.codexStep3],
    },
  },
  chatgpt: {
    kind: "supported",
    install: {
      headline: SKILL_TEXTS.chatgptHeadline,
      steps: [SKILL_TEXTS.saveIntoFolder, SKILL_TEXTS.chatgptStep2, SKILL_TEXTS.chatgptStep3],
    },
  },
  "gemini-cli": {
    kind: "supported",
    install: {
      headline: SKILL_TEXTS.geminiHeadline,
      steps: [SKILL_TEXTS.saveIntoFolder, SKILL_TEXTS.geminiStep2, SKILL_TEXTS.geminiStep3],
    },
  },
  grok: {
    kind: "unsupported",
    reason: SKILL_TEXTS.grokReason,
  },
  "lm-studio": {
    kind: "unsupported",
    reason: SKILL_TEXTS.lmStudioReason,
  },
  generic: {
    kind: "unknown",
    note: SKILL_TEXTS.genericNote,
  },
};

/** What this client can do with a skill package. */
export function skillSupportFor(clientId: string): SkillSupport {
  return (
    SKILL_SUPPORT[clientId] ?? {
      kind: "unknown",
      note: SKILL_TEXTS.unknownNote,
    }
  );
}

/** Client ids that have an entry here — used to keep the catalog honest. */
export function clientsWithSkillSupport(): string[] {
  return Object.keys(SKILL_SUPPORT);
}
