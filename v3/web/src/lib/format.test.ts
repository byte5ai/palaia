import { describe, expect, it } from "vitest";

import { backupsMessages } from "../routes/Backups.messages";
import { clientsPageMessages } from "../routes/Clients.messages";
import { credentialsMessages } from "../routes/Credentials.messages";
import { homeMessages } from "../routes/Home.messages";
import { formatRelative, memorySize, spokenDuration, timeAgo } from "./format";
import { LOCALES, messagesFor } from "./i18n";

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

describe("a sentence that ends in a time (issue 1289)", () => {
  const now = Date.parse("2026-11-29T12:00:00Z");

  it.each(LOCALES)("%s: has one full stop after it", (locale) => {
    for (const seconds of [10, 180, 3 * 3600, 2 * 86400]) {
      const ago = timeAgo(now - seconds * 1000, now, locale);
      const past = formatRelative(now / 1000 - seconds, now, locale);
      const next = formatRelative(now / 1000 + seconds, now, locale);
      const backups = messagesFor(backupsMessages, locale);
      const home = messagesFor(homeMessages, locale);
      const said = [
        backups.nextRun(next, past),
        backups.nextRun(next, null),
        home.backupLast(ago),
        home.backupFailed(ago),
        home.celebrationTitle(spokenDuration("10m", locale)),
        messagesFor(clientsPageMessages, locale).connectedLastRequest(ago),
        messagesFor(credentialsMessages, locale).enteredAgo(past),
      ];
      for (const text of said) {
        expect(text).toMatch(/\.$/);
        expect(text).not.toContain("..");
      }
    }
  });
});

describe("memorySize", () => {
  const MB = 1024 ** 2;

  it.each([
    [776 * MB, "en", "776 MB"],
    [2048 * MB, "en", "2 GB"],
    [1946 * MB, "de", "1,9 GB"],
    [1946 * MB, "fr", "1,9 Go"],
  ] as const)("%s in %s is %s", (bytes, locale, said) => {
    expect(memorySize(bytes, locale)).toBe(said.replace(" ", "\u00a0"));
  });
});
