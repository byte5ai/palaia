/**
 * The texts shared by every place that asks whether and when a memory is
 * tidied up (SPEC-702 "The user decides"): the setup step, the import
 * screen and Memories › Consolidation. In every language — see `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const consolidationChoiceMessages = defineMessages(
  "consolidationChoice",
  {
    en: {
      modeOffName: "Don't tidy up",
      modeOffText: "palaia never changes your notes on its own.",
      modeSuggestName: "Suggest changes for me to approve",
      modeSuggestText:
        "palaia finds duplicates and clutter and proposes what to do about them. Nothing changes until you approve it.",
      modeAutoName: "Tidy up automatically",
      modeAutoText:
        "palaia merges duplicates, files and links notes by itself. Nothing is deleted, and every change can be undone.",
      whenTitle: "When",
      afterImport: "After every import into this memory",
      scheduleLabel: "On a schedule",
      scheduleOff: "Not on a schedule",
      scheduleDaily: "Every day",
      scheduleWeekly: "Every week",
      timeLabel: "At",
      weekdayLabel: "On",
      weekdays: [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
        "Saturday",
        "Sunday",
      ],
      timeZoneHint: "The time is the palaia server's local time.",
    },
    de: {
      modeOffName: "Nicht aufräumen",
      modeOffText: "palaia ändert deine Notizen nie von allein.",
      modeSuggestName: "Änderungen vorschlagen, ich entscheide",
      modeSuggestText:
        "palaia findet Doppeltes und Unordnung und schlägt vor, was man damit tun kann. Es ändert sich erst etwas, wenn du zustimmst.",
      modeAutoName: "Automatisch aufräumen",
      modeAutoText:
        "palaia führt Doppeltes zusammen, sortiert und verknüpft Notizen selbst. Nichts wird gelöscht, und jede Änderung lässt sich rückgängig machen.",
      whenTitle: "Wann",
      afterImport: "Nach jedem Import in dieses Gedächtnis",
      scheduleLabel: "Nach Zeitplan",
      scheduleOff: "Nicht nach Zeitplan",
      scheduleDaily: "Jeden Tag",
      scheduleWeekly: "Jede Woche",
      timeLabel: "Um",
      weekdayLabel: "Am",
      weekdays: [
        "Montag",
        "Dienstag",
        "Mittwoch",
        "Donnerstag",
        "Freitag",
        "Samstag",
        "Sonntag",
      ],
      timeZoneHint: "Die Uhrzeit ist die Ortszeit des palaia-Servers.",
    },
    es: {
      modeOffName: "No ordenar",
      modeOffText: "palaia nunca cambia tus notas por su cuenta.",
      modeSuggestName: "Sugerir cambios, yo decido",
      modeSuggestText:
        "palaia encuentra duplicados y desorden y propone qué hacer con ellos. No cambia nada hasta que lo apruebes.",
      modeAutoName: "Ordenar automáticamente",
      modeAutoText:
        "palaia fusiona duplicados, ordena y enlaza notas por sí misma. No se borra nada, y cada cambio se puede deshacer.",
      whenTitle: "Cuándo",
      afterImport: "Tras cada importación en esta memoria",
      scheduleLabel: "Según un horario",
      scheduleOff: "Sin horario",
      scheduleDaily: "Cada día",
      scheduleWeekly: "Cada semana",
      timeLabel: "A las",
      weekdayLabel: "El",
      weekdays: [
        "lunes",
        "martes",
        "miércoles",
        "jueves",
        "viernes",
        "sábado",
        "domingo",
      ],
      timeZoneHint: "La hora es la hora local del servidor de palaia.",
    },
    fr: {
      modeOffName: "Ne pas ranger",
      modeOffText: "palaia ne modifie jamais tes notes toute seule.",
      modeSuggestName: "Suggérer des modifications, je décide",
      modeSuggestText:
        "palaia repère les doublons et le désordre et propose quoi en faire. Rien ne change tant que tu n'as pas approuvé.",
      modeAutoName: "Ranger automatiquement",
      modeAutoText:
        "palaia fusionne les doublons, classe et relie les notes toute seule. Rien n'est supprimé, et chaque modification peut être annulée.",
      whenTitle: "Quand",
      afterImport: "Après chaque import dans cette mémoire",
      scheduleLabel: "Selon un calendrier",
      scheduleOff: "Pas de calendrier",
      scheduleDaily: "Chaque jour",
      scheduleWeekly: "Chaque semaine",
      timeLabel: "À",
      weekdayLabel: "Le",
      weekdays: [
        "lundi",
        "mardi",
        "mercredi",
        "jeudi",
        "vendredi",
        "samedi",
        "dimanche",
      ],
      timeZoneHint: "L'heure est l'heure locale du serveur palaia.",
    },
    it: {
      modeOffName: "Non riordinare",
      modeOffText: "palaia non cambia mai le tue note da sola.",
      modeSuggestName: "Suggerisci modifiche, decido io",
      modeSuggestText:
        "palaia trova doppioni e disordine e propone cosa farne. Non cambia nulla finché non approvi.",
      modeAutoName: "Riordina automaticamente",
      modeAutoText:
        "palaia unisce i doppioni, classifica e collega le note da sola. Non viene cancellato nulla, e ogni modifica si può annullare.",
      whenTitle: "Quando",
      afterImport: "Dopo ogni importazione in questa memoria",
      scheduleLabel: "Secondo programma",
      scheduleOff: "Nessun programma",
      scheduleDaily: "Ogni giorno",
      scheduleWeekly: "Ogni settimana",
      timeLabel: "Alle",
      weekdayLabel: "Il",
      weekdays: [
        "lunedì",
        "martedì",
        "mercoledì",
        "giovedì",
        "venerdì",
        "sabato",
        "domenica",
      ],
      timeZoneHint: "L'orario è l'ora locale del server di palaia.",
    },
  },
);
