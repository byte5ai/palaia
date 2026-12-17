/**
 * The "this needs dashboard sign-in" state (SPEC-705), in every language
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
  es: {
    turnOn: "Activar el inicio de sesión del panel",
    turningOn: "Activando…",
    createOwner: "Crear la cuenta de propietario",
    needsOwner: "El inicio de sesión necesita antes una cuenta de propietario.",
    restartsOnce: "Para aplicarlo, palaia se reinicia una vez.",
    afterRestart:
      "El inicio de sesión del panel está activado. Después del reinicio, inicia sesión y vuelve aquí.",
  },
  fr: {
    turnOn: "Activer la connexion au tableau de bord",
    turningOn: "Activation…",
    createOwner: "Créer le compte propriétaire",
    needsOwner: "La connexion nécessite d'abord un compte propriétaire.",
    restartsOnce: "palaia redémarre une fois pour l'appliquer.",
    afterRestart:
      "La connexion au tableau de bord est activée. Après le redémarrage, connecte-toi et reviens ici.",
  },
  it: {
    turnOn: "Attiva l'accesso alla dashboard",
    turningOn: "Attivazione…",
    createOwner: "Crea l'account del proprietario",
    needsOwner: "Per l'accesso serve prima un account del proprietario.",
    restartsOnce: "Per applicarlo, palaia si riavvia una volta.",
    afterRestart:
      "L'accesso alla dashboard è attivato. Dopo il riavvio, accedi e torna qui.",
  },
});
