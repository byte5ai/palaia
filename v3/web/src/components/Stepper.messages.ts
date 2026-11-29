import { defineMessages } from "../lib/i18n";

export const stepperMessages = defineMessages("stepper", {
  en: {
    stepOf: (position: number, total: number) => `Step ${position} of ${total}`,
    progress: "Setup progress",
    steps: "Steps",
    done: " (done)",
    skipped: " (skipped)",
    attention: " (needs attention)",
  },
  de: {
    stepOf: (position: number, total: number) => `Schritt ${position} von ${total}`,
    progress: "Fortschritt der Einrichtung",
    steps: "Schritte",
    done: " (erledigt)",
    skipped: " (übersprungen)",
    attention: " (braucht deine Aufmerksamkeit)",
  },
});
