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
  es: {
    stepOf: (position: number, total: number) => `Paso ${position} de ${total}`,
    progress: "Progreso de la configuración",
    steps: "Pasos",
    done: " (hecho)",
    skipped: " (omitido)",
    attention: " (requiere tu atención)",
  },
  fr: {
    stepOf: (position: number, total: number) => `Étape ${position} sur ${total}`,
    progress: "Progression de la configuration",
    steps: "Étapes",
    done: " (terminée)",
    skipped: " (ignorée)",
    attention: " (demande ton attention)",
  },
  it: {
    stepOf: (position: number, total: number) => `Passo ${position} di ${total}`,
    progress: "Avanzamento della configurazione",
    steps: "Passi",
    done: " (fatto)",
    skipped: " (saltato)",
    attention: " (richiede la tua attenzione)",
  },
});
