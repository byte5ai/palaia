/**
 * Signing in to an outside server (SPEC-706), in English and German — see
 * `lib/i18n.ts`. Reasons the hub sends stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const addonSignInMessages = defineMessages("addonSignIn", {
  en: {
    signInNeeded: "Sign-in needed",
    moreAccess: "Asks for more access",
    signIn: "Sign in",
    signOut: "Sign out",
    signOutTitle: (name: string) => `Sign out of ${name}?`,
    signOutText:
      "palaia forgets this sign-in. Its tools stop working until you sign in again.",
    signedOutToast: (name: string) => `Signed out of ${name}.`,

    title: (name: string) => `Sign in to ${name}`,
    description:
      "You sign in on the service's own page. palaia keeps the sign-in encrypted on this server and never shows it.",
    loading: "Asking the service how to sign in…",
    cannotStart: (reason: string) => `Can't sign in: ${reason}`,
    actsAsYouTitle: "Everyone using it through palaia acts as you",
    actsAsYou:
      "Every AI app and person connected to palaia uses this service under your account, with the access you allow here.",
    stepUp: (scopes: string) =>
      `The service asked for more access than you allowed: ${scopes}. Check what you allow, then sign in again.`,
    signsInAt: "Signs in at",
    accessLabel: "Access you allow",
    accessHint: "Preselected is what the service asks for. Allow less if you want.",
    noAccessListed: "The service names no access levels; it decides what to grant.",
    extraAccess: "More access, by name",
    extraAccessHint: "Separate several names with spaces.",
    start: "Continue to sign-in",
    starting: "Preparing…",
    openPage: "Open the sign-in page",
    pasteSteps: [
      "Open the sign-in page and allow access.",
      "Your browser then shows an error page, because nothing on your computer answers that address. That is expected.",
      "Copy the full address from the browser's address bar and paste it here.",
    ],
    pasteLabel: "Address after signing in",
    finish: "Finish sign-in",
    finishing: "Finishing…",
    returnSteps:
      "Open the sign-in page and allow access. That tab then comes back to palaia and the sign-in is done.",
    check: "I've signed in",
    checking: "Checking…",
    notYet: "Not signed in yet. Finish on the service's page first.",
    signedInToast: (name: string) => `Signed in to ${name}. Its tools work now.`,
    cancel: "Cancel",

    clientTitle: "This service needs a client you register yourself",
    clientText:
      "It does not let palaia register itself. Register palaia with the service, give it this return address, then enter what the service gives you:",
    ownClient: "Advanced: use a client you registered yourself",
    ownClientText: "Give the service this return address:",
    clientId: "Client ID",
    clientSecret: "Client secret",
    clientSecretHint: "Only if the service gave you one. It is stored encrypted.",
    saveClient: "Save client",
    savingClient: "Saving…",
    removeClient: "Forget this client",
    usesOwnClient: "Signs in with the client you registered.",
  },
  de: {
    signInNeeded: "Anmeldung nötig",
    moreAccess: "Will mehr Zugriff",
    signIn: "Anmelden",
    signOut: "Abmelden",
    signOutTitle: (name: string) => `Von ${name} abmelden?`,
    signOutText:
      "palaia vergisst diese Anmeldung. Seine Werkzeuge funktionieren erst wieder, wenn du dich erneut anmeldest.",
    signedOutToast: (name: string) => `Von ${name} abgemeldet.`,

    title: (name: string) => `Bei ${name} anmelden`,
    description:
      "Du meldest dich auf der Seite des Dienstes an. palaia bewahrt die Anmeldung verschlüsselt auf diesem Server auf und zeigt sie nie an.",
    loading: "Frage den Dienst, wie die Anmeldung geht …",
    cannotStart: (reason: string) => `Anmeldung nicht möglich: ${reason}`,
    actsAsYouTitle: "Alle, die es über palaia nutzen, handeln als du",
    actsAsYou:
      "Jede KI-App und jede Person, die mit palaia verbunden ist, nutzt diesen Dienst unter deinem Konto, mit dem Zugriff, den du hier erlaubst.",
    stepUp: (scopes: string) =>
      `Der Dienst will mehr Zugriff, als du erlaubt hast: ${scopes}. Prüfe, was du erlaubst, und melde dich erneut an.`,
    signsInAt: "Anmeldung bei",
    accessLabel: "Zugriff, den du erlaubst",
    accessHint: "Vorausgewählt ist, was der Dienst verlangt. Du kannst weniger erlauben.",
    noAccessListed: "Der Dienst nennt keine Zugriffsstufen; er entscheidet selbst, was er gewährt.",
    extraAccess: "Weiterer Zugriff, mit Namen",
    extraAccessHint: "Mehrere Namen durch Leerzeichen trennen.",
    start: "Weiter zur Anmeldung",
    starting: "Bereite vor …",
    openPage: "Anmeldeseite öffnen",
    pasteSteps: [
      "Öffne die Anmeldeseite und erlaube den Zugriff.",
      "Dein Browser zeigt danach eine Fehlerseite, weil auf deinem Rechner nichts unter dieser Adresse antwortet. Das ist so gewollt.",
      "Kopiere die vollständige Adresse aus der Adresszeile des Browsers und füge sie hier ein.",
    ],
    pasteLabel: "Adresse nach der Anmeldung",
    finish: "Anmeldung abschließen",
    finishing: "Schließe ab …",
    returnSteps:
      "Öffne die Anmeldeseite und erlaube den Zugriff. Der Tab kehrt danach zu palaia zurück, und die Anmeldung ist fertig.",
    check: "Ich habe mich angemeldet",
    checking: "Prüfe …",
    notYet: "Noch nicht angemeldet. Schließe die Anmeldung zuerst auf der Seite des Dienstes ab.",
    signedInToast: (name: string) => `Bei ${name} angemeldet. Seine Werkzeuge funktionieren jetzt.`,
    cancel: "Abbrechen",

    clientTitle: "Dieser Dienst braucht einen Client, den du selbst registrierst",
    clientText:
      "Er lässt palaia sich nicht selbst registrieren. Registriere palaia beim Dienst, gib dabei diese Rücksprungadresse an und trage dann ein, was der Dienst dir gibt:",
    ownClient: "Erweitert: einen selbst registrierten Client verwenden",
    ownClientText: "Gib dem Dienst diese Rücksprungadresse:",
    clientId: "Client-ID",
    clientSecret: "Client-Secret",
    clientSecretHint: "Nur, wenn der Dienst dir eines gegeben hat. Es wird verschlüsselt gespeichert.",
    saveClient: "Client speichern",
    savingClient: "Speichere …",
    removeClient: "Diesen Client vergessen",
    usesOwnClient: "Meldet sich mit dem Client an, den du registriert hast.",
  },
});
