/**
 * The add-on settings form (`ConfigSchemaForm.tsx`), in English and German —
 * see `lib/i18n.ts`. Field labels and hints come from the add-on's own
 * `config_schema` and stay as it writes them.
 */
import { defineMessages } from "../lib/i18n";

export const configFormMessages = defineMessages("configForm", {
  en: {
    nothingToSetUp: "Nothing to set up. It's ready to install.",
    chooseOne: "Choose one…",
    secretHint: "Saved in palaia and never shown again.",
    storedSecretHint:
      "A value is saved. Type a new one to replace it, or leave the field empty to keep it.",
    removeStored: "Remove the saved value",
    folderHint: "A folder on the server palaia runs on, shared with the add-on.",
  },
  de: {
    nothingToSetUp: "Hier gibt es nichts einzustellen. Es kann installiert werden.",
    chooseOne: "Wähle eins …",
    secretHint: "Wird in palaia gespeichert und nie wieder angezeigt.",
    storedSecretHint:
      "Ein Wert ist gespeichert. Gib einen neuen ein, um ihn zu ersetzen, oder lass das Feld leer, um ihn zu behalten.",
    removeStored: "Gespeicherten Wert entfernen",
    folderHint: "Ein Ordner auf dem Server, auf dem palaia läuft, den das Add-on mitbenutzt.",
  },
});
