/**
 * What a chat app is asked for its memory. The same words as in the hub's
 * guide for AI assistants (`importers/guide_sources/<app>.md`);
 * `chatPrompts.test.ts` fails when the two differ. English in every
 * language: palaia reads the answer by the format it describes.
 */
const PROMPTS: Record<string, string> = {
  "chatgpt": `I'm moving my memory to palaia and need a complete export. List every saved memory you have stored about me, everything you have learned about me from past conversations, and my custom instructions. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: chatgpt
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: chatgpt".
- Group the memories under these headings, each on its own line starting with "## ": Instructions (how I want you to respond: tone, format, style, "always do X", "never do Y"), Personal details (name, location, job, family, interests), Projects and goals (including recurring topics), Tools and languages (including frameworks), Preferences and corrections (what I corrected in your behaviour), Other. Leave out a heading that has nothing under it.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.`,
  "claude-ai": `I'm moving my memory to palaia and need a complete export. Write out every memory you have about me verbatim, exactly as it appears in your memory, topic by topic, including the lines kept under a History heading, plus every instruction I have given you about how to respond. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: claude-ai
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: claude-ai".
- Use the name of each memory topic as a heading on its own line starting with "## ". Put the lines a topic keeps under History below a line "### History" under that topic.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.`,
  "gemini-app": `I'm moving my memory to palaia and need a complete export. List everything you remember about me: every fact I asked you to remember or you learned from our past chats, and all of my instructions for Gemini. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

Output everything in one single code block, in exactly this format:

palaia-export: gemini-app
## Category
[YYYY-MM-DD] - memory

Rules for the code block:
- The first line is exactly "palaia-export: gemini-app".
- Group the memories under these headings, each on its own line starting with "## ": Instructions (how I want you to respond: tone, format, style, "always do X", "never do Y"), Personal details (name, location, job, family, interests), Projects and goals (including recurring topics), Tools and languages (including frameworks), Preferences and corrections (what I corrected in your behaviour), Other. Leave out a heading that has nothing under it.
- One memory per line. Never wrap a memory onto a second line, never nest lists, no blank lines between memories.
- Start each memory line with the date it was saved, in square brackets as YYYY-MM-DD, or [unknown] when you do not know it, then " - ", then the memory.
- Keep every memory in the language it was saved in.

After the code block, say whether this is the complete set or whether any entries remain.`,
};

export function chatPrompt(tool: string): string | null {
  return PROMPTS[tool] ?? null;
}
