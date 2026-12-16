#!/usr/bin/env node
/**
 * Issue 718: find text a dashboard source file shows without a catalog.
 *
 * Every word the dashboard shows lives in a `*.messages.ts(x)` catalog in all
 * of its languages (`src/lib/i18n.ts`). This lists what a component still
 * spells out itself:
 *
 * - `jsx`: text between JSX tags that contains a letter;
 * - `attr`: a string literal in a JSX attribute that people read or hear
 *   (`title`, `aria-label`, `placeholder`, `label`, …);
 * - `string` (with `--strings`): any other string literal that looks like a
 *   sentence or a label (starts with a capital letter, or has two words and
 *   ends in punctuation) — a heuristic for review, not a gate.
 *
 * Usage: node scripts/ui-literals.mjs [--strings] [--json] [file-or-dir ...]
 * (default: src). Catalogs, tests and stories are skipped. Exits 1 when it
 * found a `jsx` or `attr` literal.
 */
import fs from "node:fs";
import path from "node:path";
import ts from "typescript";

/** Words that are names, not language: the same in every catalog. */
export const NAMES = new Set([
  "palaia",
  "MCP",
  "Claude",
  "Claude Code",
  "Claude Desktop",
  "ChatGPT",
  "Codex",
  "Cursor",
  "Telegram",
  "Tailscale",
  "OpenAI",
  "Anthropic",
  "GitHub",
  "Docker",
  "API",
  "URL",
  "JSON",
  "YAML",
  "OAuth",
  "ID",
  "SSH",
  "OK",
]);

/** JSX attributes whose string value is read or heard by a person. */
export const TEXT_ATTRIBUTES = new Set([
  "title",
  "aria-label",
  "aria-description",
  "aria-roledescription",
  "aria-valuetext",
  "placeholder",
  "alt",
  "label",
  "description",
  "hint",
  "heading",
  "subtitle",
  "message",
  "text",
  "caption",
  "summary",
  "tooltip",
  "legend",
  "emptyText",
  "confirmLabel",
  "cancelLabel",
  "actionLabel",
  "loadingLabel",
  "error",
  "helper",
  "helperText",
  "eyebrow",
  "body",
  "detail",
]);

const SKIP = /(\.messages\.tsx?|\.test\.tsx?|\.stories\.tsx?|\.d\.ts|schema\.gen\.ts)$/;

/** Does `text` carry language (a letter outside a known name)? */
export function isLanguage(text) {
  let rest = text.replace(/\s+/g, " ").trim();
  if (!rest) return false;
  for (const name of [...NAMES].sort((a, b) => b.length - a.length)) {
    rest = rest.split(name).join(" ");
  }
  // Addresses, paths, file and host names are no language.
  rest = rest.replace(/\S*[\w~][./:@]\S*|\S*[./:@][\w~]\S*/gu, " ");
  return /\p{L}{2,}/u.test(rest);
}

function looksLikeProse(text) {
  const t = text.trim();
  if (!/\p{L}/u.test(t) || !isLanguage(t)) return false;
  if (/^[a-z0-9_.:/-]+$/i.test(t) && !/\s/.test(t)) return /^\p{Lu}\p{Ll}+$/u.test(t);
  if (/^[\p{Lu}][\p{Ll}'’]+(\s|$)/u.test(t)) return true;
  return /\s/.test(t) && /[.!?:…]$/.test(t);
}

function isTechnicalContext(node) {
  for (let p = node.parent; p; p = p.parent) {
    if (ts.isImportDeclaration(p) || ts.isExportDeclaration(p)) return true;
    if (ts.isLiteralTypeNode(p)) return true;
    if (ts.isJsxAttribute(p)) return true; // handled as attr
    if (ts.isElementAccessExpression(p) && p.argumentExpression === node) return true;
    if (ts.isPropertyAssignment(p) && p.name === node) return true;
    if (ts.isCallExpression(p)) {
      const callee = p.expression.getText();
      if (/^(console\.|new Error|Error|navigate|fetch|request|getJson|postJson|document\.|querySelector|setAttribute|addEventListener|matchMedia|localStorage|sessionStorage|URLSearchParams|cn|clsx)/.test(callee)) return true;
    }
    if (ts.isBinaryExpression(p) && [ts.SyntaxKind.EqualsEqualsEqualsToken, ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(p.operatorToken.kind)) return true;
    if (ts.isCaseClause(p)) return true;
    if (ts.isBlock(p) || ts.isSourceFile(p)) return false;
  }
  return false;
}

export function scanSource(fileName, source, { strings = false } = {}) {
  const sf = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found = [];
  const add = (kind, node, text) => {
    const { line } = sf.getLineAndCharacterOfPosition(node.getStart(sf));
    found.push({ file: fileName, line: line + 1, kind, text: text.replace(/\s+/g, " ").trim() });
  };
  const visit = (node) => {
    if (ts.isJsxText(node)) {
      if (isLanguage(node.text)) add("jsx", node, node.text);
    } else if (ts.isJsxAttribute(node) && node.initializer) {
      const name = node.name.getText(sf);
      let init = node.initializer;
      if (ts.isJsxExpression(init) && init.expression) init = init.expression;
      if (
        TEXT_ATTRIBUTES.has(name) &&
        (ts.isStringLiteral(init) || ts.isNoSubstitutionTemplateLiteral(init)) &&
        isLanguage(init.text)
      ) {
        add("attr", node, `${name}="${init.text}"`);
      }
    } else if (
      strings &&
      (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) &&
      looksLikeProse(node.text) &&
      !isTechnicalContext(node)
    ) {
      add("string", node, node.text);
    } else if (strings && ts.isTemplateExpression(node) && !isTechnicalContext(node)) {
      const text = [node.head.text, ...node.templateSpans.map((s) => s.literal.text)].join("…");
      if (looksLikeProse(text)) add("string", node, text);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return found;
}

function files(target) {
  const stat = fs.statSync(target);
  if (stat.isFile()) return /\.tsx?$/.test(target) && !SKIP.test(target) ? [target] : [];
  return fs
    .readdirSync(target)
    .flatMap((entry) => files(path.join(target, entry)));
}

const isMain = import.meta.url === `file://${process.argv[1]}`;
if (isMain) {
  const args = process.argv.slice(2);
  const strings = args.includes("--strings");
  const json = args.includes("--json");
  const targets = args.filter((a) => !a.startsWith("--"));
  const all = (targets.length ? targets : ["src"]).flatMap(files).flatMap((file) =>
    scanSource(file, fs.readFileSync(file, "utf8"), { strings }),
  );
  if (json) console.log(JSON.stringify(all, null, 2));
  else for (const f of all) console.log(`${f.file}:${f.line} ${f.kind} ${f.text}`);
  process.exit(all.some((f) => f.kind !== "string") ? 1 : 0);
}
