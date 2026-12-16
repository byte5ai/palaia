/** The Memories page's header and tabs in every language — see `lib/i18n.ts`. */
import { defineMessages } from "../lib/i18n";

export const memoriesMessages = defineMessages("memoriesPage", {
  en: {
    title: "Memories",
    description: "What your AI apps saved, and what palaia wants you to check.",
    import: "Import",
    browse: "Browse",
    needsReview: "Needs review",
    consolidation: "Consolidation",
  },
  de: {
    title: "Gedächtnisse",
    description: "Was deine KI-Apps gespeichert haben und was palaia dich prüfen lassen will.",
    import: "Importieren",
    browse: "Durchsuchen",
    needsReview: "Zu prüfen",
    consolidation: "Aufräumen",
  },
  es: {
    title: "Memorias",
    description: "Lo que guardaron tus apps de IA y lo que palaia quiere que revises.",
    import: "Importar",
    browse: "Explorar",
    needsReview: "Por revisar",
    consolidation: "Consolidación",
  },
  fr: {
    title: "Mémoires",
    description: "Ce que tes apps d'IA ont enregistré, et ce que palaia veut que tu vérifies.",
    import: "Importer",
    browse: "Parcourir",
    needsReview: "À vérifier",
    consolidation: "Consolidation",
  },
  it: {
    title: "Memorie",
    description: "Cosa hanno salvato le tue app di AI e cosa palaia vuole che tu controlli.",
    import: "Importa",
    browse: "Sfoglia",
    needsReview: "Da controllare",
    consolidation: "Consolidamento",
  },
});
