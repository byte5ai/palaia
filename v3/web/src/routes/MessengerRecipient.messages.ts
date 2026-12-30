import { defineMessages, messagesFor, type Locale } from "../lib/i18n";

/** Whom palaia's messenger writes to: the texts of the choice that Telegram
 * rules and automations share (issue 1390). */
export const messengerRecipientMessages = defineMessages("messengerRecipient", {
  en: {
    choose: "Choose…",
    every: "All AI apps",
    apps: "One AI app",
    projects: "Whoever works on a project",
    agents: "palaia agent",
    single: "One single session",
    otherApp: "Another AI app…",
    otherProject: "Another project…",
    appField: "Name of the AI app",
    appFieldHint: "As the app calls itself when it connects, for example codex.",
    projectField: "Project",
    projectFieldHint: "A word or two that the AI app says about its work.",
    foundLater:
      "palaia finds the open session when a message comes. If several are open, the one used last gets it. If none is open, the message is not delivered and palaia says so.",
    singleHint:
      "Only this session gets the messages, and it is over when the app closes it. Choose the AI app or the project to reach later sessions too.",
    loadFailed: "palaia could not load which AI apps are connected.",
    retry: "Try again",
    nameProject: (words: string) => `project “${words}”`,
  },
  de: {
    choose: "Auswählen …",
    every: "Alle KI-Apps",
    apps: "Eine KI-App",
    projects: "Wer an einem Projekt arbeitet",
    agents: "palaia-Agent",
    single: "Eine einzelne Sitzung",
    otherApp: "Andere KI-App …",
    otherProject: "Anderes Projekt …",
    appField: "Name der KI-App",
    appFieldHint: "So, wie sich die App beim Verbinden nennt, zum Beispiel codex.",
    projectField: "Projekt",
    projectFieldHint: "Ein, zwei Wörter, die die KI-App zu ihrer Arbeit angibt.",
    foundLater:
      "palaia sucht die offene Sitzung, wenn eine Nachricht kommt. Sind mehrere offen, bekommt sie die zuletzt benutzte. Ist keine offen, wird die Nachricht nicht zugestellt, und palaia sagt das.",
    singleHint:
      "Nur diese Sitzung bekommt die Nachrichten, und sie ist vorbei, sobald die App sie schließt. Wähl die KI-App oder das Projekt, damit auch spätere Sitzungen erreicht werden.",
    loadFailed: "palaia konnte nicht laden, welche KI-Apps verbunden sind.",
    retry: "Erneut versuchen",
    nameProject: (words: string) => `Projekt „${words}“`,
  },
  es: {
    choose: "Elegir…",
    every: "Todas las apps de IA",
    apps: "Una app de IA",
    projects: "Quien trabaje en un proyecto",
    agents: "Agente de palaia",
    single: "Una única sesión",
    otherApp: "Otra app de IA…",
    otherProject: "Otro proyecto…",
    appField: "Nombre de la app de IA",
    appFieldHint: "Como se llama la app al conectarse, por ejemplo codex.",
    projectField: "Proyecto",
    projectFieldHint: "Una o dos palabras que la app de IA dice sobre su trabajo.",
    foundLater:
      "palaia busca la sesión abierta cuando llega un mensaje. Si hay varias, lo recibe la usada por última vez. Si no hay ninguna, el mensaje no se entrega y palaia lo indica.",
    singleHint:
      "Solo esta sesión recibe los mensajes, y termina cuando la app la cierra. Elige la app de IA o el proyecto para llegar también a sesiones posteriores.",
    loadFailed: "palaia no pudo cargar qué apps de IA están conectadas.",
    retry: "Reintentar",
    nameProject: (words: string) => `proyecto «${words}»`,
  },
  fr: {
    choose: "Choisir…",
    every: "Toutes les apps d'IA",
    apps: "Une app d'IA",
    projects: "Celle qui travaille sur un projet",
    agents: "Agent palaia",
    single: "Une seule session",
    otherApp: "Une autre app d'IA…",
    otherProject: "Un autre projet…",
    appField: "Nom de l'app d'IA",
    appFieldHint: "Comme l'app se nomme en se connectant, par exemple codex.",
    projectField: "Projet",
    projectFieldHint: "Un ou deux mots que l'app d'IA donne sur son travail.",
    foundLater:
      "palaia cherche la session ouverte quand un message arrive. S'il y en a plusieurs, la dernière utilisée le reçoit. S'il n'y en a aucune, le message n'est pas livré et palaia le dit.",
    singleHint:
      "Seule cette session reçoit les messages, et elle est terminée dès que l'app la ferme. Choisis l'app d'IA ou le projet pour atteindre aussi les sessions suivantes.",
    loadFailed: "palaia n'a pas pu charger quelles apps d'IA sont connectées.",
    retry: "Réessayer",
    nameProject: (words: string) => `projet « ${words} »`,
  },
  it: {
    choose: "Scegli…",
    every: "Tutte le app di AI",
    apps: "Un'app di AI",
    projects: "Chi lavora a un progetto",
    agents: "Agente di palaia",
    single: "Una singola sessione",
    otherApp: "Un'altra app di AI…",
    otherProject: "Un altro progetto…",
    appField: "Nome dell'app di AI",
    appFieldHint: "Come si chiama l'app quando si collega, per esempio codex.",
    projectField: "Progetto",
    projectFieldHint: "Una o due parole che l'app di AI dice sul suo lavoro.",
    foundLater:
      "palaia cerca la sessione aperta quando arriva un messaggio. Se ce ne sono diverse, lo riceve quella usata per ultima. Se non ce n'è nessuna, il messaggio non viene consegnato e palaia lo dice.",
    singleHint:
      "Solo questa sessione riceve i messaggi, e finisce quando l'app la chiude. Scegli l'app di AI o il progetto per raggiungere anche le sessioni successive.",
    loadFailed: "palaia non è riuscita a caricare quali app di AI sono collegate.",
    retry: "Riprova",
    nameProject: (words: string) => `progetto «${words}»`,
  },
});

/** Every AI app palaia's messenger can reach. */
export const EVERY_APP = "*";
export const APP = "app:";
export const PROJECT = "project:";

/** The AI apps by the name they connect with, as people know them. */
export const APP_NAMES: Record<string, string> = {
  "claude-code": "Claude Code",
  "claude-desktop": "Claude Desktop",
  "claude-ai": "claude.ai",
  codex: "Codex",
  gemini: "Gemini",
};

/** Whether the hub looks for several AI apps with this instead of one: it
 * takes that only as a message to a group. */
export const isGroup = (to: string) => to.trim() === EVERY_APP || /^capability:/i.test(to.trim());

/** Whether `to` names somebody: not empty, and not a bare `app:`. */
export const namesSomebody = (to: string) => to.replace(/^(app|project):/, "").trim() !== "";

/** A recipient as a person reads it. */
export function recipientName(to: string, locale: Locale): string {
  const t = messagesFor(messengerRecipientMessages, locale);
  if (to === EVERY_APP) return t.every;
  if (to.startsWith(APP)) return APP_NAMES[to.slice(APP.length)] ?? to.slice(APP.length);
  if (to.startsWith(PROJECT)) return t.nameProject(to.slice(PROJECT.length));
  return to;
}
