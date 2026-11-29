/**
 * Issues 703 and 704: copying works on the private dashboard, which is plain
 * HTTP on the tailnet — not a secure context, so `navigator.clipboard` does
 * not exist there. jsdom has neither a Clipboard API nor
 * `document.execCommand`; each test installs exactly what the browser it
 * stands for has.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { copyText, nearbyCode } from "./clipboard";

function setSecureContext(value: boolean) {
  Object.defineProperty(window, "isSecureContext", { value, configurable: true });
}

function setClipboard(writeText: ((text: string) => Promise<void>) | undefined) {
  Object.defineProperty(navigator, "clipboard", {
    value: writeText ? { writeText } : undefined,
    configurable: true,
  });
}

/** A `document.execCommand` that records what was selected when it ran. */
function installExecCommand(result: boolean | "throw") {
  const seen: { command: string; selected: string; inBody: boolean; host: Element | null }[] = [];
  const execCommand = vi.fn((command: string) => {
    const area = document.activeElement as HTMLTextAreaElement | null;
    seen.push({
      command,
      selected:
        area instanceof HTMLTextAreaElement
          ? area.value.slice(area.selectionStart, area.selectionEnd)
          : "",
      inBody: Boolean(area && document.body.contains(area)),
      host: area?.parentElement ?? null,
    });
    if (result === "throw") throw new Error("not allowed");
    return result;
  });
  Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
  return { execCommand, seen };
}

describe("copyText", () => {
  beforeEach(() => {
    document.body.innerHTML = "";
  });
  afterEach(() => {
    delete (window as { isSecureContext?: boolean }).isSecureContext;
    delete (navigator as { clipboard?: unknown }).clipboard;
    delete (document as { execCommand?: unknown }).execCommand;
    window.getSelection()?.removeAllRanges();
  });

  it("uses the Clipboard API in a secure context", async () => {
    setSecureContext(true);
    const writeText = vi.fn(() => Promise.resolve());
    setClipboard(writeText);
    const { execCommand } = installExecCommand(true);

    await expect(copyText("claude mcp add palaia")).resolves.toBe("copied");
    expect(writeText).toHaveBeenCalledWith("claude mcp add palaia");
    expect(execCommand).not.toHaveBeenCalled();
  });

  it("on plain HTTP (no secure context, no navigator.clipboard) copies through a selected textarea", async () => {
    setSecureContext(false);
    setClipboard(undefined);
    const button = document.createElement("button");
    document.body.append(button);
    button.focus();
    const { execCommand, seen } = installExecCommand(true);

    await expect(copyText("Vq7cE-mR3xk-9HwTa-pZ4ns")).resolves.toBe("copied");
    expect(execCommand).toHaveBeenCalledWith("copy");
    expect(seen).toEqual([
      { command: "copy", selected: "Vq7cE-mR3xk-9HwTa-pZ4ns", inBody: true, host: document.body },
    ]);
    // Nothing is left behind, and the focus is back on the button.
    expect(document.querySelector("textarea")).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it("does not ask the Clipboard API outside a secure context, even where one exists", async () => {
    setSecureContext(false);
    const writeText = vi.fn(() => Promise.resolve());
    setClipboard(writeText);
    installExecCommand(true);

    await expect(copyText("x")).resolves.toBe("copied");
    expect(writeText).not.toHaveBeenCalled();
  });

  it("falls back to the textarea when the Clipboard API refuses", async () => {
    setSecureContext(true);
    setClipboard(() => Promise.reject(new DOMException("denied", "NotAllowedError")));
    const { execCommand } = installExecCommand(true);

    await expect(copyText("x")).resolves.toBe("copied");
    expect(execCommand).toHaveBeenCalledWith("copy");
  });

  it("copies from inside an open dialog, where the focus must stay", async () => {
    setSecureContext(false);
    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    const button = document.createElement("button");
    dialog.append(button);
    document.body.append(dialog);
    button.focus();
    const { seen } = installExecCommand(true);

    await expect(copyText("x")).resolves.toBe("copied");
    expect(seen[0]?.host).toBe(dialog);
  });

  it("when nothing can copy, selects the visible text for Ctrl+C", async () => {
    setSecureContext(false);
    installExecCommand(false);
    const snippet = document.createElement("div");
    snippet.className = "snippet";
    snippet.innerHTML = "<code>https://palaia.tail1234.ts.net/mcp</code><button>Copy</button>";
    document.body.append(snippet);
    const button = snippet.querySelector("button")!;

    await expect(copyText("https://palaia.tail1234.ts.net/mcp", { select: nearbyCode(button) }))
      .resolves.toBe("selected");
    expect(window.getSelection()?.toString()).toBe("https://palaia.tail1234.ts.net/mcp");
  });

  it("says it failed when nothing could copy and nothing is there to select", async () => {
    setSecureContext(false);
    installExecCommand("throw");
    await expect(copyText("x")).resolves.toBe("failed");
    expect(document.querySelector("textarea")).toBeNull();
  });

  it("says it failed in a browser without execCommand either", async () => {
    setSecureContext(false);
    await expect(copyText("x")).resolves.toBe("failed");
  });
});

describe("nearbyCode", () => {
  it("finds the code of the snippet or key line a button sits in, or of the snippet above its row", () => {
    document.body.innerHTML = `
      <div class="snippet"><code id="a">a</code><button id="in-snippet"></button></div>
      <div class="keyline"><code id="b">b</code><button id="in-keyline"></button></div>
      <div class="snippet snippet--block"><code id="c">c</code></div>
      <div><button id="below"></button></div>
      <p><button id="alone"></button></p>`;
    const at = (id: string) => document.getElementById(id);
    expect(nearbyCode(at("in-snippet"))).toBe(at("a"));
    expect(nearbyCode(at("in-keyline"))).toBe(at("b"));
    expect(nearbyCode(at("below"))).toBe(at("c"));
    expect(nearbyCode(at("alone"))).toBeNull();
    expect(nearbyCode(null)).toBeNull();
  });
});
