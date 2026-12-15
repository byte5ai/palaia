import { defineMessages } from "../../lib/i18n";

export const consolidationStepMessages = defineMessages("consolidationStep", {
  en: {
    titleOne: (memory: string) => `Should palaia tidy up “${memory}”?`,
    titleMany: "Should palaia tidy up your memories?",
    description:
      "Choose whether and when palaia tidies up. Nothing changes in your notes until you've answered. “Don't tidy up” is an answer, too.",
    memoryHeading: (memory: string) => `Memory “${memory}”`,
    modelLine: (label: string) => `Judged by: ${label}`,
    noModelTitle: "No model is chosen yet",
    noModelText:
      "Nothing is tidied up until you choose a model in Settings › Model. Your answer is saved anyway.",
    save: "Save and continue",
    loadFailed: "Couldn't load the tidy-up settings",
    tryAgain: "Try again",
    loading: "Loading…",
    answeredTitle: "Tidying up is answered",
    answeredText: "You can change it any time under Memories › Consolidation.",
    continue: "Continue",
    finishRefused: "Setup can't be finished yet",
  },
  de: {
    titleOne: (memory: string) => `Soll palaia „${memory}“ aufräumen?`,
    titleMany: "Soll palaia deine Gedächtnisse aufräumen?",
    description:
      "Entscheide, ob und wann palaia aufräumt. An deinen Notizen ändert sich nichts, bevor du geantwortet hast. „Nicht aufräumen“ ist auch eine Antwort.",
    memoryHeading: (memory: string) => `Gedächtnis „${memory}“`,
    modelLine: (label: string) => `Beurteilt von: ${label}`,
    noModelTitle: "Noch kein Modell gewählt",
    noModelText:
      "Es wird nichts aufgeräumt, bis du unter Einstellungen › Modell ein Modell wählst. Deine Antwort wird trotzdem gespeichert.",
    save: "Speichern und weiter",
    loadFailed: "Die Aufräum-Einstellungen konnten nicht geladen werden",
    tryAgain: "Nochmal versuchen",
    loading: "Wird geladen …",
    answeredTitle: "Aufräumen ist beantwortet",
    answeredText: "Du kannst das jederzeit unter Memories › Consolidation ändern.",
    continue: "Weiter",
    finishRefused: "Die Einrichtung kann noch nicht abgeschlossen werden",
  },
});
