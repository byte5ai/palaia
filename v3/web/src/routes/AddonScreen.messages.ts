/**
 * An add-on's screen (issue 493), in English and German — see `lib/i18n.ts`.
 * Reasons the hub sends when it closes the screen stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const addonScreenMessages = defineMessages("addonScreen", {
  en: {
    title: (name: string) => `${name}: screen`,
    untitled: "Add-on screen",
    description:
      "Sign in to the websites your AI apps should use. The browser keeps the sign-in; close this page when you are done.",
    back: "Add-ons",
    done: "Done",
    connecting: "Connecting to the screen…",
    closedTitle: "The screen is not connected",
    connectAgain: "Connect again",
    screenLabel: (name: string) => `${name} screen`,
    signInAgain: "Sign in to the dashboard again, then reopen the screen.",
    refused: "palaia refused to open the screen. Reload the page and try again.",
    closed: "The screen was closed.",
    lost: "The connection to the screen was lost. Check that the add-on is running, then try again.",
  },
  de: {
    title: (name: string) => `${name}: Bildschirm`,
    untitled: "Bildschirm des Add-ons",
    description:
      "Melde dich bei den Websites an, die deine KI-Apps nutzen sollen. Der Browser behält die Anmeldung; schließ diese Seite, wenn du fertig bist.",
    back: "Add-ons",
    done: "Fertig",
    connecting: "Verbinde mit dem Bildschirm …",
    closedTitle: "Der Bildschirm ist nicht verbunden",
    connectAgain: "Neu verbinden",
    screenLabel: (name: string) => `Bildschirm von ${name}`,
    signInAgain: "Melde dich im Dashboard erneut an und öffne den Bildschirm dann wieder.",
    refused: "palaia hat den Bildschirm nicht geöffnet. Lade die Seite neu und versuch es noch einmal.",
    closed: "Der Bildschirm wurde geschlossen.",
    lost: "Die Verbindung zum Bildschirm ist abgebrochen. Prüf, ob das Add-on läuft, und versuch es noch einmal.",
  },
});

type AddonScreenText = (typeof addonScreenMessages)["byLocale"]["en"];

/** What to tell the owner when the screen's connection ends. Close codes
 * from `palaia_hub.admin_session` (4401) and `palaia_hub.security.cross_site`
 * (4403) carry no reason; `palaia_hub.market.screen` sends its own. */
export function closeReason(
  event: Pick<CloseEvent, "code" | "reason" | "wasClean">,
  t: AddonScreenText,
): string {
  if (event.reason) return event.reason;
  if (event.code === 4401) return t.signInAgain;
  if (event.code === 4403) return t.refused;
  if (event.wasClean) return t.closed;
  return t.lost;
}
