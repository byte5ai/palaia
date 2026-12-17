/**
 * AI apps › "How your AI apps use their memory" (`MemoryUse.tsx`) in every
 * language — see `lib/i18n.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const memoryUseMessages = defineMessages("memoryUse", {
  en: {
    title: "How your AI apps use their memory",
    lastDays: (days: number) => `Last ${days} days`,
    empty: (days: number) =>
      `No AI app looked anything up or saved anything in the last ${days} days.`,
    colApp: "App",
    colLooked: "Looked up",
    colSaved: "Saved",
    colHabit: "Habit",
    unnamedApp: "An app signed in with your palaia account",
    revoked: " · access revoked",
    savesWithoutLooking: "Saves without looking",
    neverLooked: "Saves without looking anything up first — install the palaia skill.",
    savedFirst: (saved: number, sessions: number) =>
      `${saved} of ${sessions} ${sessions === 1 ? "session" : "sessions"} saved before looking anything up.`,
    looksFirst: "Looks things up before saving.",
  },
  de: {
    title: "Wie deine KI-Apps ihr Gedächtnis nutzen",
    lastDays: (days: number) => `Letzte ${days} Tage`,
    empty: (days: number) =>
      `In den letzten ${days} Tagen hat keine KI-App etwas nachgeschlagen oder gespeichert.`,
    colApp: "App",
    colLooked: "Nachgeschlagen",
    colSaved: "Gespeichert",
    colHabit: "Verhalten",
    unnamedApp: "Eine App, die mit deinem palaia-Konto angemeldet ist",
    revoked: " · Zugriff widerrufen",
    savesWithoutLooking: "Speichert ohne nachzuschlagen",
    neverLooked: "Speichert, ohne vorher etwas nachzuschlagen — installiere den palaia-Skill.",
    savedFirst: (saved: number, sessions: number) =>
      `Bei ${saved} von ${sessions} ${sessions === 1 ? "Sitzung" : "Sitzungen"} wurde gespeichert, bevor etwas nachgeschlagen wurde.`,
    looksFirst: "Schlägt nach, bevor sie speichert.",
  },
  es: {
    title: "Cómo usan tus apps de IA su memoria",
    lastDays: (days: number) => `Últimos ${days} días`,
    empty: (days: number) =>
      `En los últimos ${days} días, ninguna app de IA consultó ni guardó nada.`,
    colApp: "App",
    colLooked: "Consultas",
    colSaved: "Guardados",
    colHabit: "Hábito",
    unnamedApp: "Una app con la sesión iniciada en tu cuenta de palaia",
    revoked: " · acceso revocado",
    savesWithoutLooking: "Guarda sin consultar",
    neverLooked: "Guarda sin consultar nada antes — instala el skill de palaia.",
    savedFirst: (saved: number, sessions: number) =>
      `En ${saved} de ${sessions} ${sessions === 1 ? "sesión" : "sesiones"} se guardó antes de consultar nada.`,
    looksFirst: "Consulta antes de guardar.",
  },
  fr: {
    title: "Comment tes apps d'IA utilisent leur mémoire",
    lastDays: (days: number) => `${days} derniers jours`,
    empty: (days: number) =>
      `Au cours des ${days} derniers jours, aucune app d'IA n'a consulté ni enregistré quoi que ce soit.`,
    colApp: "App",
    colLooked: "Consultations",
    colSaved: "Enregistrements",
    colHabit: "Habitude",
    unnamedApp: "Une app connectée avec ton compte palaia",
    revoked: " · accès révoqué",
    savesWithoutLooking: "Enregistre sans consulter",
    neverLooked: "Enregistre sans rien consulter avant — installe la skill palaia.",
    savedFirst: (saved: number, sessions: number) =>
      `Dans ${saved} ${saved <= 1 ? "session" : "sessions"} sur ${sessions}, l'enregistrement a précédé toute consultation.`,
    looksFirst: "Consulte avant d'enregistrer.",
  },
  it: {
    title: "Come le tue app di AI usano la loro memoria",
    lastDays: (days: number) => `Ultimi ${days} giorni`,
    empty: (days: number) =>
      `Negli ultimi ${days} giorni nessuna app di AI ha consultato o salvato nulla.`,
    colApp: "App",
    colLooked: "Consultazioni",
    colSaved: "Salvataggi",
    colHabit: "Abitudine",
    unnamedApp: "Un'app che ha effettuato l'accesso con il tuo account palaia",
    revoked: " · accesso revocato",
    savesWithoutLooking: "Salva senza consultare",
    neverLooked: "Salva senza consultare nulla prima — installa lo skill di palaia.",
    savedFirst: (saved: number, sessions: number) =>
      `In ${saved} ${saved === 1 ? "sessione" : "sessioni"} su ${sessions} si è salvato prima di consultare qualcosa.`,
    looksFirst: "Consulta prima di salvare.",
  },
});
