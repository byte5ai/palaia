import { defineMessages } from "./i18n";

export const errorMessages = defineMessages("errors", {
  en: {
    unreachable:
      "Can't reach palaia. Check that it is still running and that this browser is on " +
      "the address shown at install, then try again.",
    unexpected: (status: number) =>
      `palaia answered with an unexpected error (status ${status}). ` +
      "Try again; if it keeps happening, restart palaia.",
  },
  de: {
    unreachable:
      "palaia ist nicht erreichbar. Prüf, ob palaia noch läuft und ob dieser Browser die " +
      "Adresse geöffnet hat, die bei der Installation angezeigt wurde. Versuch es dann noch einmal.",
    unexpected: (status: number) =>
      `palaia hat mit einem unerwarteten Fehler geantwortet (Status ${status}). ` +
      "Versuch es noch einmal; wenn es wieder passiert, starte palaia neu.",
  },
  es: {
    unreachable:
      "No se puede acceder a palaia. Comprueba que sigue en marcha y que este navegador está " +
      "en la dirección que se mostró al instalar; luego vuelve a intentarlo.",
    unexpected: (status: number) =>
      `palaia respondió con un error inesperado (estado ${status}). ` +
      "Vuelve a intentarlo; si sigue pasando, reinicia palaia.",
  },
  fr: {
    unreachable:
      "palaia est injoignable. Vérifie qu'il tourne toujours et que ce navigateur est sur " +
      "l'adresse affichée lors de l'installation, puis réessaie.",
    unexpected: (status: number) =>
      `palaia a répondu par une erreur inattendue (statut ${status}). ` +
      "Réessaie ; si cela continue, redémarre palaia.",
  },
  it: {
    unreachable:
      "palaia non è raggiungibile. Controlla che sia ancora in esecuzione e che questo browser " +
      "sia all'indirizzo mostrato durante l'installazione, poi riprova.",
    unexpected: (status: number) =>
      `palaia ha risposto con un errore imprevisto (stato ${status}). ` +
      "Riprova; se succede ancora, riavvia palaia.",
  },
});
