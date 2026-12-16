import { defineMessages } from "./i18n";

export const clipboardMessages = defineMessages("clipboard", {
  en: {
    selected: "Couldn't copy automatically. The text is selected: press Ctrl+C (⌘C on a Mac).",
  },
  de: {
    selected:
      "Automatisch kopieren ging nicht. Der Text ist markiert: Drück Strg+C (⌘C auf dem Mac).",
  },
  es: {
    selected: "No se pudo copiar automáticamente. El texto está seleccionado: pulsa Ctrl+C (⌘C en Mac).",
  },
  fr: {
    selected:
      "Impossible de copier automatiquement. Le texte est sélectionné : appuie sur Ctrl+C (⌘C sur Mac).",
  },
  it: {
    selected:
      "Impossibile copiare automaticamente. Il testo è selezionato: premi Ctrl+C (⌘C su Mac).",
  },
});
