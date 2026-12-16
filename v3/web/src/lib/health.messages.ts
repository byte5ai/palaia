/** The hub's state in one word, in every language — see `i18n.ts`, `health.ts`. */
import { defineMessages } from "./i18n";

export const healthMessages = defineMessages("health", {
  en: {
    connecting: "Connecting…",
    unreachable: "Can't reach palaia",
    running: "Running",
    needsAttention: "Needs attention",
    notWorking: "Not working",
  },
  de: {
    connecting: "Verbindet …",
    unreachable: "palaia ist nicht erreichbar",
    running: "Läuft",
    needsAttention: "Braucht Aufmerksamkeit",
    notWorking: "Funktioniert nicht",
  },
  es: {
    connecting: "Conectando…",
    unreachable: "No se puede acceder a palaia",
    running: "En marcha",
    needsAttention: "Requiere atención",
    notWorking: "No funciona",
  },
  fr: {
    connecting: "Connexion…",
    unreachable: "palaia est injoignable",
    running: "En marche",
    needsAttention: "À surveiller",
    notWorking: "Ne fonctionne pas",
  },
  it: {
    connecting: "Connessione…",
    unreachable: "palaia non è raggiungibile",
    running: "In esecuzione",
    needsAttention: "Richiede attenzione",
    notWorking: "Non funziona",
  },
});
