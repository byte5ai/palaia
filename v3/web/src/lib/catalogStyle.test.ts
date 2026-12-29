import { expect, it } from "vitest";

// Two short sentences read better than one joined with a semicolon. The
// owner turned such texts down on 2026-12-29.
const catalogs = import.meta.glob("../**/*essages.{ts,tsx}", {
  eager: true,
  query: "?raw",
  import: "default",
}) as Record<string, string>;

it("no text of the dashboard joins sentences with a semicolon", () => {
  const found: string[] = [];
  for (const [file, source] of Object.entries(catalogs)) {
    const text = source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    text.split("\n").forEach((line) => {
      if (/[^\s&;][ \u00a0\u202f]?;(\s+\S|\s*" \+$)/.test(line)) found.push(`${file}: ${line.trim()}`);
    });
  }
  expect(Object.keys(catalogs).length).toBeGreaterThan(40);
  expect(found).toEqual([]);
});
