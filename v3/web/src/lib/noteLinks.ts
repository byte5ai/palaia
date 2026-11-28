/**
 * The links in a note's text (issue 683).
 *
 * A note links to another one as `[[Target]]`, `[[Target|shown text]]` or
 * `[[Target#heading]]`; `![[Target]]` embeds it. The reader shows the name,
 * not the brackets. Which targets lead to a note is the hub's answer
 * (`LocalGraph.resolved`); this only finds them, with the hub's own rules
 * (`palaia_hub/vault/links.py`): nothing inside a fenced block or an inline
 * code span is a link.
 */

export type BodyPart =
  | { kind: "text"; text: string }
  /** `target` as written (trimmed), `label` what the reader shows. */
  | { kind: "link"; target: string; label: string };

const LINK = /!?\[\[([^[\]\n]*)\]\]/g;
const FENCE = /^\s{0,3}(`{3,}|~{3,})/;
const INLINE_CODE = /`[^`\n]*`/g;

function pushText(parts: BodyPart[], text: string) {
  if (!text) return;
  const last = parts[parts.length - 1];
  if (last?.kind === "text") last.text += text;
  else parts.push({ kind: "text", text });
}

export function splitNoteLinks(body: string): BodyPart[] {
  const parts: BodyPart[] = [];
  let fence: string | null = null;
  const lines = body.split("\n");
  lines.forEach((line, index) => {
    const end = index < lines.length - 1 ? "\n" : "";
    const marker = FENCE.exec(line)?.[1] ?? null;
    if (fence !== null) {
      if (marker && marker[0] === fence[0]) fence = null;
      pushText(parts, line + end);
      return;
    }
    if (marker) {
      fence = marker;
      pushText(parts, line + end);
      return;
    }
    // Same length, code blanked out: positions still fit the line.
    const masked = line.replace(INLINE_CODE, (code) => " ".repeat(code.length));
    let cursor = 0;
    for (const match of masked.matchAll(LINK)) {
      let inner = match[1];
      let shown: string | null = null;
      const bar = inner.indexOf("|");
      if (bar >= 0) {
        shown = inner.slice(bar + 1).trim();
        inner = inner.slice(0, bar);
      }
      const hash = inner.indexOf("#");
      const target = (hash >= 0 ? inner.slice(0, hash) : inner).trim();
      if (!target) continue; // `[[]]` or a bare `[[#heading]]` stays as typed
      pushText(parts, line.slice(cursor, match.index));
      parts.push({ kind: "link", target, label: shown || target });
      cursor = match.index + match[0].length;
    }
    pushText(parts, line.slice(cursor) + end);
  });
  return parts;
}
