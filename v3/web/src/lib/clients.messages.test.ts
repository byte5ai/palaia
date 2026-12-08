/**
 * Issue 704: what the setup shows of each app (its name, estimate, plan
 * note, desktop steps and prompt) is in the app list's catalog, so a German
 * page shows it in German — also for an app added to `CLIENTS` later.
 */
import { describe, expect, it } from "vitest";

import { CLIENT_TEXTS, CLIENTS, whenToUse, wizardClients } from "./clients";
import { clientMessages, clientText } from "./clients.messages";

const de = clientMessages.byLocale.de;
const held = new Set<unknown>(Object.values(CLIENT_TEXTS));

describe("the app list in the page's language", () => {
  it("turns a text of the list into German, and leaves an app's own name alone", () => {
    expect(clientText("one command · 1 min", de)).toBe("ein Befehl · 1 Min.");
    expect(clientText(CLIENT_TEXTS.anyOtherApp, de)).toBe("Eine andere KI-App");
    expect(clientText(CLIENT_TEXTS.codexDesktopSteps, de)).toBe(de.codexDesktopSteps);
    expect(clientText("Claude Code CLI", de)).toBe("Claude Code CLI");
    expect(clientText("one command · 1 min", CLIENT_TEXTS)).toBe("one command · 1 min");
  });

  it("holds every text the setup shows of every app it offers", () => {
    const { cloud, local } = wizardClients();
    for (const client of [...cloud, ...local]) {
      // Issue 734: every card says when it is the one.
      expect(held.has(client.when), client.id).toBe(true);
      if (client.whenCloudReady) expect(held.has(client.whenCloudReady), client.id).toBe(true);
      if (client.kind === "notYet") {
        expect(held.has(client.planNote), client.id).toBe(true);
      }
      if (client.kind === "guided") {
        if (client.desktopSetup) {
          expect(held.has(client.desktopSetup.label), client.id).toBe(true);
          expect(held.has(client.desktopSetup.steps), client.id).toBe(true);
        } else {
          expect(held.has(client.estimate), client.id).toBe(true);
        }
        if (client.terminalHint) expect(held.has(client.terminalHint), client.id).toBe(true);
        if (client.earlierSetupHint) {
          expect(held.has(client.earlierSetupHint), client.id).toBe(true);
        }
      }
    }
  });

  it("says when to pick an app, and the extension only without cloud access (issue 734)", () => {
    const desktop = CLIENTS.find((client) => client.id === "claude-desktop")!;
    const claude = CLIENTS.find((client) => client.id === "claude-ai")!;
    expect(whenToUse(desktop, false)).toBe(CLIENT_TEXTS.claudeDesktopWhen);
    expect(whenToUse(desktop, true)).toBe(CLIENT_TEXTS.claudeDesktopWhenCloud);
    expect(whenToUse(claude, false)).toBe(whenToUse(claude, true));
    expect(whenToUse(claude, true)).toMatch(/web.*Claude Desktop.*phone/);
    for (const client of CLIENTS) {
      expect(client.when, client.id).toMatch(/^For /);
      expect(clientText(client.when, de), client.id).toMatch(/^Für /);
    }
  });

  it("builds every app's prompt in the language it is given", () => {
    for (const client of CLIENTS) {
      if (client.kind !== "guided") continue;
      const english = client.prompt("https://palaia.example", "default", "plt_k");
      const german = client.prompt("https://palaia.example", "default", "plt_k", de);
      expect(english, client.id).toBe(
        client.prompt("https://palaia.example", "default", "plt_k", CLIENT_TEXTS),
      );
      expect(german, client.id).not.toBe(english);
    }
  });
});
