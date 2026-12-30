import { defineMessages } from "../lib/i18n";

/** Issue 1083: the Telegram rule editor's texts for the people a rule
 * accepts messages from, kept apart from the screen's `telegramMessages`. */
export const telegramSendersMessages = defineMessages("telegramSenders", {
  en: {
    label: "Only these people",
    hint: "Optional. Telegram user ids, separated by commas. Messages from anyone else are not delivered, and the list of recent messages shows their id. Leave it empty for everyone in the chat.",
    sessionHint:
      "The people listed here can also allow or deny the Claude Code session's tool use from Telegram.",
    invalid: "Enter Telegram user ids: numbers, separated by commas.",
    only: (count: number) =>
      count === 1 ? "only 1 person" : `only ${count} people`,
  },
  de: {
    label: "Nur diese Personen",
    hint: "Optional. Telegram-Nutzer-IDs, durch Kommas getrennt. Nachrichten von allen anderen werden nicht zugestellt, und die Liste der letzten Nachrichten zeigt ihre ID. Leer lassen für alle im Chat.",
    sessionHint:
      "Die hier genannten Personen können außerdem in Telegram erlauben oder ablehnen, dass die Claude-Code-Sitzung ein Tool benutzt.",
    invalid: "Gib Telegram-Nutzer-IDs ein: Zahlen, durch Kommas getrennt.",
    only: (count: number) =>
      count === 1 ? "nur 1 Person" : `nur ${count} Personen`,
  },
  es: {
    label: "Solo estas personas",
    hint: "Opcional. IDs de usuario de Telegram, separados por comas. Los mensajes de cualquier otra persona no se entregan, y la lista de mensajes recientes muestra su ID. Déjalo vacío para todos los del chat.",
    sessionHint:
      "Las personas indicadas aquí también pueden permitir o denegar desde Telegram que la sesión de Claude Code use una herramienta.",
    invalid: "Introduce IDs de usuario de Telegram: números, separados por comas.",
    only: (count: number) =>
      count === 1 ? "solo 1 persona" : `solo ${count} personas`,
  },
  fr: {
    label: "Seulement ces personnes",
    hint: "Facultatif. Identifiants d’utilisateurs Telegram, séparés par des virgules. Les messages de toute autre personne ne sont pas livrés, et la liste des messages récents affiche son identifiant. Laisse vide pour tout le monde dans le chat.",
    sessionHint:
      "Les personnes indiquées ici peuvent aussi autoriser ou refuser depuis Telegram qu’une session Claude Code utilise un outil.",
    invalid:
      "Saisis des identifiants d’utilisateurs Telegram : des nombres, séparés par des virgules.",
    only: (count: number) =>
      count === 1 ? "seulement 1 personne" : `seulement ${count} personnes`,
  },
  it: {
    label: "Solo queste persone",
    hint: "Facoltativo. ID utente di Telegram, separati da virgole. I messaggi di chiunque altro non vengono consegnati, e l’elenco dei messaggi recenti mostra il suo ID. Lascia vuoto per tutti nella chat.",
    sessionHint:
      "Le persone indicate qui possono anche consentire o negare da Telegram che la sessione di Claude Code usi uno strumento.",
    invalid: "Inserisci ID utente di Telegram: numeri, separati da virgole.",
    only: (count: number) =>
      count === 1 ? "solo 1 persona" : `solo ${count} persone`,
  },
});

/** The editor's text as user ids, or `null` when something in it is not
 * one. Empty text is the empty list: everyone in the chat. A person named
 * twice counts once (issue 1362). */
export function parseSenders(text: string): number[] | null {
  const items = text.split(/[\s,]+/).filter(Boolean);
  const ids = items.map(Number);
  if (!items.every((item, at) => /^[1-9][0-9]*$/.test(item) && Number.isSafeInteger(ids[at]))) return null;
  return [...new Set(ids)];
}
