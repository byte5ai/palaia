import { defineMessages } from "./i18n";

export const clipboardMessages = defineMessages("clipboard", {
  en: {
    selected: "Couldn't copy automatically. The text is selected: press Ctrl+C (⌘C on a Mac).",
  },
  de: {
    selected:
      "Automatisch kopieren ging nicht. Der Text ist markiert: Drück Strg+C (⌘C auf dem Mac).",
  },
});
