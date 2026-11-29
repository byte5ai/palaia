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
});
