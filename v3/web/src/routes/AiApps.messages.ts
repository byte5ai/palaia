/** The AI apps page's header and tabs in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const aiAppsMessages = defineMessages("aiAppsPage", {
  en: {
    title: "AI apps",
    description: "Connect the apps you use, and see which ones are working.",
    apps: "Apps",
    liveSessions: "Live sessions",
  },
  de: {
    title: "KI-Apps",
    description: "Verbinde die Apps, die du nutzt, und sieh, welche funktionieren.",
    apps: "Apps",
    liveSessions: "Aktive Sitzungen",
  },
  es: {
    title: "Apps de IA",
    description: "Conecta las apps que usas y mira cuáles funcionan.",
    apps: "Apps",
    liveSessions: "Sesiones activas",
  },
  fr: {
    title: "Apps d'IA",
    description: "Connecte les apps que tu utilises et vois lesquelles fonctionnent.",
    apps: "Apps",
    liveSessions: "Sessions en cours",
  },
  it: {
    title: "App di AI",
    description: "Collega le app che usi e controlla quali funzionano.",
    apps: "App",
    liveSessions: "Sessioni attive",
  },
});
