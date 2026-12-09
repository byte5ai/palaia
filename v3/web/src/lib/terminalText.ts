/**
 * Reading what an AI tool's sign-in or installer prints (SPEC-701 "Install
 * and sign in from the dashboard"): plain text without colour codes, the
 * links in it and the device code, if one is shown. Everything here works
 * on text already on the person's screen, in their browser; nothing is
 * stored or sent anywhere.
 */

// Terminal control sequences: CSI (colours, cursor moves), OSC (titles,
// hyperlinks) and the two-byte escapes.
// eslint-disable-next-line no-control-regex
const ANSI = /\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]/g;

/** `text` without terminal colour and cursor codes. */
export function stripAnsi(text: string): string {
  return text.replace(ANSI, "");
}

/** Output as a screen would show it: a carriage return without a newline
 * (a progress bar redrawing itself) leaves only what came after it. */
export function screenText(text: string): string {
  return text
    .replace(/\r\n/g, "\n")
    .split("\n")
    .map((line) => {
      const last = line.lastIndexOf("\r");
      return last === -1 ? line : line.slice(last + 1);
    })
    .join("\n");
}

const URL_RE = /https?:\/\/[^\s"'<>`]+/g;
const TRAILING = /[.,;:!?)\]}'"]+$/;

/** Every http(s) link in `text`, once each, in the order they appear. */
export function findLinks(text: string): string[] {
  const found: string[] = [];
  for (const match of text.matchAll(URL_RE)) {
    const candidate = match[0].replace(TRAILING, "");
    try {
      const url = new URL(candidate);
      if (url.protocol !== "http:" && url.protocol !== "https:") continue;
    } catch {
      continue;
    }
    if (!found.includes(candidate)) found.push(candidate);
  }
  return found;
}

// A device code as sign-in flows print them (RFC 8628 user codes such as
// WDJB-MJHT, Codex's and Grok's codes): two or three groups of 4 to 6
// capital letters or digits joined by dashes, with at least one letter.
const CODE_RE = /(?<![\w-])([A-Z0-9]{4,6}(?:-[A-Z0-9]{4,6}){1,2})(?![\w-])/g;
// A line that is nothing but the code (maybe framed by spaces, quotes or a
// colon), the way the tools print it on a line of its own.
const ALONE_RE = /^[\s"'`:>*•-]*([A-Z0-9]{4,6}(?:-[A-Z0-9]{4,6}){1,2})[\s"'`.]*$/;
const SAYS_CODE = /\bcode\b/i;

/**
 * The device code the terminal shows, if there is one — the newest when
 * there are several. A candidate counts only on a line of its own or on a
 * line that says "code", so a word such as "AES-256" in ordinary text is
 * not taken for one; links are removed first, so a part of a URL is never
 * one either.
 */
export function findDeviceCode(text: string): string | null {
  let code: string | null = null;
  for (const raw of text.split("\n")) {
    const line = raw.replace(URL_RE, " ");
    const alone = ALONE_RE.exec(line);
    if (alone && /[A-Z]/.test(alone[1]!)) {
      code = alone[1]!;
      continue;
    }
    if (!SAYS_CODE.test(line)) continue;
    for (const match of line.matchAll(CODE_RE)) {
      if (/[A-Z]/.test(match[1]!)) code = match[1]!;
    }
  }
  return code;
}
