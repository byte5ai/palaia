/**
 * Issue 718: every word the dashboard shows comes from a catalog, in all of
 * its languages. This reads every component and fails on text written into
 * JSX, or into an attribute a person reads or hears (`title`, `aria-label`,
 * `placeholder`, `label`, …), outside a `*.messages.ts(x)` catalog — so a new
 * screen cannot slip in English-only text. `scripts/ui-literals.mjs` is the
 * same check on the command line, with `--strings` for a wider look.
 */
import { describe, expect, it } from "vitest";

// @ts-expect-error -- a plain ES module script without type declarations
import { scanSource } from "../../scripts/ui-literals.mjs";

interface Finding {
  file: string;
  line: number;
  kind: "jsx" | "attr" | "string";
  text: string;
}

const sources = import.meta.glob<string>(
  [
    "../**/*.{ts,tsx}",
    "!../**/*.messages.{ts,tsx}",
    "!../**/*.test.{ts,tsx}",
    "!../**/*.stories.tsx",
    "!../**/*.d.ts",
  ],
  { eager: true, query: "?raw", import: "default" },
);

/** Literal values that are not language: an example a person types as is,
 * or a key's name. Each is `file: text` as the finder reports it. */
const NOT_LANGUAGE = new Set(['routes/ToolProfiles.tsx: placeholder="codex"']);

describe("the dashboard's text", () => {
  it("reads every source file", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(80);
  });

  it("lives in catalogs, not in components", () => {
    const found: string[] = [];
    for (const [path, source] of Object.entries(sources)) {
      const file = path.replace(/^\.\.\//, "");
      for (const f of scanSource(file, source) as Finding[]) {
        const entry = `${f.file}: ${f.text}`;
        if (!NOT_LANGUAGE.has(entry)) found.push(`${f.file}:${f.line} ${f.kind} ${f.text}`);
      }
    }
    expect(found).toEqual([]);
  });

  it("would notice English written into a component", () => {
    const sample = [
      "export function X() {",
      '  return <Card title="Backups"><p>Nothing here yet.</p></Card>;',
      "}",
    ].join("\n");
    const kinds = (scanSource("X.tsx", sample) as Finding[]).map((f) => f.kind);
    expect(kinds).toEqual(["attr", "jsx"]);
  });
});
