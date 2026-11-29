/**
 * Issue 703: the dashboard copies in one way only, `lib/clipboard.ts`, which
 * works without a secure context. A call to `navigator.clipboard` anywhere
 * else would bring back "Couldn't copy" on the plain-HTTP dashboard.
 */
import { describe, expect, it } from "vitest";

const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../**/*.test.{ts,tsx}"], {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("copying in the dashboard", () => {
  it("reads the whole source tree", () => {
    expect(Object.keys(sources).length).toBeGreaterThan(100);
    expect(Object.keys(sources)).toContain("../components/ConnectPanel.tsx");
  });

  it("goes through lib/clipboard.ts everywhere", () => {
    const withoutComments = (code: string) =>
      code.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
    const direct = Object.entries(sources)
      .filter(([file]) => file !== "./clipboard.ts")
      .filter(([, code]) =>
        /navigator\s*\.\s*clipboard|execCommand\s*\(/.test(withoutComments(code)),
      )
      .map(([file]) => file);
    expect(direct).toEqual([]);
    expect(sources["./clipboard.ts"]).toMatch(/navigator\.clipboard/);
  });
});
