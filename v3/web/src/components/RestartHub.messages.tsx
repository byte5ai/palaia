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
  es: {
    restart: "Reiniciar palaia",
    restarting: "Reiniciando…",
    didNotComeBack: "palaia no ha vuelto. Revisa el servidor en el que se ejecuta.",
    confirmTitle: "¿Reiniciar palaia?",
    confirmLabel: "Reiniciar",
    confirmText:
      "Esta página y las apps de IA conectadas pierden la conexión durante unos segundos. " +
      "La página se recarga cuando palaia vuelve.",
    calloutTitle: "Reinicia palaia para aplicar tus cambios",
    restartNow: "Reiniciar ahora",
    onTheServer: (command: ReactNode) => <>En el servidor donde se ejecuta palaia: {command}</>,
  },
  fr: {
    restart: "Redémarrer palaia",
    restarting: "Redémarrage…",
    didNotComeBack: "palaia n'est pas revenu. Vérifie le serveur sur lequel il tourne.",
    confirmTitle: "Redémarrer palaia ?",
    confirmLabel: "Redémarrer",
    confirmText:
      "Cette page et les apps d'IA connectées perdent la connexion pendant quelques secondes. " +
      "La page se recharge dès que palaia est de retour.",
    calloutTitle: "Redémarre palaia pour appliquer tes modifications",
    restartNow: "Redémarrer maintenant",
    onTheServer: (command: ReactNode) => <>Sur le serveur où tourne palaia : {command}</>,
  },
  it: {
    restart: "Riavvia palaia",
    restarting: "Riavvio…",
    didNotComeBack: "palaia non è tornato. Controlla il server su cui è in esecuzione.",
    confirmTitle: "Riavviare palaia?",
    confirmLabel: "Riavvia",
    confirmText:
      "Questa pagina e le app di AI collegate perdono la connessione per qualche secondo. " +
      "La pagina si ricarica quando palaia è di nuovo disponibile.",
    calloutTitle: "Riavvia palaia per applicare le tue modifiche",
    restartNow: "Riavvia ora",
    onTheServer: (command: ReactNode) => <>Sul server su cui gira palaia: {command}</>,
  },
});
