import type { ReactNode } from "react";

import { defineMessages } from "../lib/i18n";

export const restartMessages = defineMessages("restart", {
  en: {
    restart: "Restart palaia",
    restarting: "Restarting…",
    didNotComeBack: "palaia didn't come back. Check the server it runs on.",
    confirmTitle: "Restart palaia?",
    confirmLabel: "Restart",
    confirmText:
      "This page and connected AI apps lose the connection for a few seconds. The page " +
      "reloads when palaia is back.",
    calloutTitle: "Restart palaia to apply your changes",
    restartNow: "Restart now",
    onTheServer: (command: ReactNode) => <>On the server palaia runs on: {command}</>,
  },
  de: {
    restart: "palaia neu starten",
    restarting: "Startet neu…",
    didNotComeBack: "palaia ist nicht wieder erreichbar. Sieh auf dem Server nach, auf dem es läuft.",
    confirmTitle: "palaia neu starten?",
    confirmLabel: "Neu starten",
    confirmText:
      "Diese Seite und verbundene KI-Apps verlieren für ein paar Sekunden die Verbindung. " +
      "Die Seite lädt neu, sobald palaia wieder da ist.",
    calloutTitle: "Starte palaia neu, damit deine Änderungen gelten",
    restartNow: "Jetzt neu starten",
    onTheServer: (command: ReactNode) => <>Auf dem Server, auf dem palaia läuft: {command}</>,
  },
});
