import { describe, expect, it } from "vitest";

import { timeAgo } from "./format";

describe("timeAgo", () => {
  const now = Date.parse("2026-11-29T12:00:00Z");
  const ago = (seconds: number) => now - seconds * 1000;

  it.each([
    [10, "just now", "gerade eben"],
    [120, "2 min ago", "vor 2 Min."],
    [3 * 3600, "3 h ago", "vor 3 Std."],
    [86400, "1 d ago", "vor 1 Tag"],
    [2 * 86400, "2 d ago", "vor 2 Tagen"],
  ])("%ss → %s / %s", (seconds, english, german) => {
    expect(timeAgo(ago(seconds), now)).toBe(english);
    expect(timeAgo(ago(seconds), now, "en")).toBe(english);
    expect(timeAgo(ago(seconds), now, "de")).toBe(german);
  });
});
