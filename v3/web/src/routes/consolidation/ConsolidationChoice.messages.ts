/**
 * The texts shared by every place that asks whether and when a memory is
 * tidied up (SPEC-702 "The user decides"): the setup step, the import
 * screen and Memories › Consolidation. English and German — see `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const consolidationChoiceMessages = defineMessages("consolidationChoice", {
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
});
