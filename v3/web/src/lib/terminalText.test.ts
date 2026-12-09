import { describe, expect, it } from "vitest";

import { findDeviceCode, findLinks, screenText, stripAnsi } from "./terminalText";

const ESC = "\u001b";

/** What `codex login --device-auth` prints (codex-rs device_code_auth.rs),
 * with its colour codes. */
const CODEX_OUTPUT = [
  "Welcome to Codex [v0.171.0]",
  "OpenAI's command-line coding agent",
  "Follow these steps to sign in with ChatGPT using device code authorization:",
  "1. Open this link in your browser and sign in to your account",
  `   ${ESC}[94mhttps://auth.openai.com/codex/device${ESC}[0m`,
  "2. Enter this one-time code (expires in 15 minutes)",
  `   ${ESC}[94mK7QW-3ZRTD${ESC}[0m`,
  "Continue only if you started this login in Codex. If a website or another person gave you this code, cancel.",
].join("\r\n");

describe("terminal text", () => {
  it("drops colour, cursor and title codes", () => {
    expect(stripAnsi(`${ESC}[1;32mok${ESC}[0m ${ESC}[2K${ESC}]0;title\u0007done`)).toBe("ok done");
  });

  it("shows only the last redraw of a line, as a screen would", () => {
    expect(screenText("10%\r50%\r100%\nnext\r\nline")).toBe("100%\nnext\nline");
  });

  it("finds every http(s) link once, without trailing punctuation", () => {
    const text = stripAnsi(
      "Open https://claude.ai/oauth/authorize?code=true&state=abc. Or (https://example.org/x), " +
        "again https://claude.ai/oauth/authorize?code=true&state=abc and ftp://nope.example and javascript:alert(1)",
    );
    expect(findLinks(text)).toEqual([
      "https://claude.ai/oauth/authorize?code=true&state=abc",
      "https://example.org/x",
    ]);
  });

  it("finds Codex's device code and link in its real output", () => {
    const text = screenText(stripAnsi(CODEX_OUTPUT));
    expect(findLinks(text)).toEqual(["https://auth.openai.com/codex/device"]);
    expect(findDeviceCode(text)).toBe("K7QW-3ZRTD");
  });

  it("finds a code on a line that says code, and the newest of several", () => {
    expect(findDeviceCode("Your code is WDJB-MJHT, enter it at the page")).toBe("WDJB-MJHT");
    expect(findDeviceCode("ABCD-EFGH\nexpired, new code: QRST-UVWX")).toBe("QRST-UVWX");
  });

  it("does not take ordinary words, numbers or link parts for a code", () => {
    expect(findDeviceCode("Downloading LINUX-ARM64 build 2026-1209 of grok")).toBeNull();
    expect(findDeviceCode("2026-1209")).toBeNull();
    expect(findDeviceCode("Open https://example.org/device/ABCD-EFGH to continue with the code")).toBeNull();
    expect(findDeviceCode("Paste code here if prompted >")).toBeNull();
    expect(findDeviceCode("lowercase abcd-efgh code")).toBeNull();
  });
});
