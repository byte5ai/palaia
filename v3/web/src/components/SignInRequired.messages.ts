/**
 * The "this needs dashboard sign-in" state (SPEC-705), in English and German
 * — see `lib/i18n.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const signInRequiredMessages = defineMessages("signInRequired", {
  en: {
    turnOn: "Turn on dashboard sign-in",
    turningOn: "Turning on…",
    createOwner: "Create the owner account",
    needsOwner: "Sign-in needs an owner account first.",
    restartsOnce: "palaia restarts once to apply it.",
    afterRestart: "Dashboard sign-in is turned on. After the restart, sign in and come back here.",
  },
  de: {
    turnOn: "Anmeldung fürs Dashboard einschalten",
    turningOn: "Wird eingeschaltet …",
    createOwner: "Inhaber-Konto anlegen",
    needsOwner: "Für die Anmeldung braucht es zuerst ein Inhaber-Konto.",
    restartsOnce: "palaia startet dafür einmal neu.",
    afterRestart:
      "Die Anmeldung fürs Dashboard ist eingeschaltet. Melde dich nach dem Neustart an und komm hierher zurück.",
  },
});
