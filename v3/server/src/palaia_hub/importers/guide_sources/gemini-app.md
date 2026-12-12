## Gemini app export prompt

The user pastes the prompt into a new chat in that app and gives you the
whole answer. If the app says entries remain, ask it to go on and send the
rest as another file. The prompts are not yet tried on real accounts: check
the answer has one memory per line before you send it.

```text
I'm moving my memory to palaia and need a complete export. List everything you remember about me: every fact I asked you to remember or you learned from our past chats, and all of my instructions for Gemini. Preserve my words verbatim where possible. Do not summarize, merge or leave out any entry.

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

After the code block, say whether this is the complete set or whether any entries remain.
```
