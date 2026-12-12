/**
 * Settings › Devices and the page a device's sign-in link opens (SPEC-705),
 * in English and German — see `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const devicesMessages = defineMessages("devices", {
  en: {
    title: "Devices",
    description:
      "Computers that may use your saved credentials through palaia. They never see the credentials themselves.",
    back: "Settings",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load your devices",
    loadErrorText: "palaia didn't answer. It may be restarting.",
    needsSignInTitle: "Devices need dashboard sign-in",
    needsSignInText:
      "A device you approve can use your saved keys, so palaia only lets you approve devices after you sign in. Otherwise anyone on your network could approve one.",
    retry: "Try again",

    addTitle: "Add a device",
    addDescription:
      "Paste one line into a terminal on the computer. It installs the palaia command and signs the computer in. Then confirm it here.",
    unixLabel: "Mac and Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Copy",
    copyTitle: "Copy this line",
    copied: "Line copied. Paste it into the computer's terminal.",
    copyFailed: "Couldn't copy. Select the line and copy it yourself.",

    waitingTitle: "Waiting for you",
    waitingDescription:
      "Check that the code matches the one on the computer before you approve it.",
    code: (code: string) => `Code ${code}`,
    requested: (when: string) => `asked ${when}`,
    approve: "Approve",
    deny: "Deny",
    approved: (name: string) =>
      `${name} is approved. It finishes signing in by itself.`,
    denied: (name: string) => `${name} was denied.`,
    decideFailed:
      "Couldn't save your answer. The sign-in may have expired; start it again on the computer.",

    listTitle: "Signed-in devices",
    empty: "No devices yet. Add one with the line above.",
    colName: "Name",
    colSystem: "System",
    colSignedIn: "Signed in",
    colLastUse: "Last use",
    never: "Not used yet",
    signOut: "Sign out",
    signOutTitle: (name: string) => `Sign out ${name}?`,
    signOutText:
      "It can no longer use your credentials, starting with its next request. To use it again, add it again.",
    signOutConfirm: "Sign out device",
    signedOut: (name: string) => `${name} is signed out.`,
    signOutFailed: "Couldn't sign the device out. Try again.",

    confirmTitle: "Sign in a device",
    confirmDescription:
      "A computer asks to use your saved credentials through palaia.",
    enterCode: "Code shown on the computer",
    enterCodeHint: "Eight letters, like BCDF-GHJK.",
    continue: "Continue",
    notFoundTitle: "No sign-in with this code",
    notFoundText:
      "It has expired (after ten minutes) or the code is mistyped. Start the sign-in again on the computer.",
    wantsTitle: (name: string) => `${name} wants to sign in`,
    fieldName: "Computer",
    fieldSystem: "System",
    fieldTime: "Asked at",
    fieldCode: "Code",
    matchHint:
      "Approve only if you started this on your own computer and the code matches.",
    doneApproved:
      "Approved. The computer finishes signing in by itself in a few seconds.",
    doneDenied: "Denied. The computer is not signed in.",
    alreadyDecided: "This sign-in was already answered.",
    toDevices: "Go to Devices",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel or AMD" : arch,
  },
  de: {
    title: "Geräte",
    description:
      "Computer, die deine gespeicherten Zugangsdaten über palaia nutzen dürfen. Die Zugangsdaten selbst sehen sie nie.",
    back: "Einstellungen",
    loading: "Lädt …",
    loadErrorTitle: "Deine Geräte konnten nicht geladen werden",
    loadErrorText:
      "palaia hat nicht geantwortet. Vielleicht startet es gerade neu.",
    needsSignInTitle: "Geräte brauchen die Anmeldung fürs Dashboard",
    needsSignInText:
      "Ein Gerät, das du freigibst, kann deine gespeicherten Schlüssel nutzen. Deshalb lässt palaia dich Geräte erst nach der Anmeldung freigeben. Sonst könnte jeder in deinem Netzwerk eins freigeben.",
    retry: "Nochmal versuchen",

    addTitle: "Gerät hinzufügen",
    addDescription:
      "Füge eine Zeile in ein Terminal auf dem Computer ein. Sie installiert den palaia-Befehl und meldet den Computer an. Danach bestätigst du ihn hier.",
    unixLabel: "Mac und Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Kopieren",
    copyTitle: "Diese Zeile kopieren",
    copied: "Zeile kopiert. Füge sie im Terminal des Computers ein.",
    copyFailed:
      "Kopieren hat nicht geklappt. Markiere die Zeile und kopiere sie selbst.",

    waitingTitle: "Wartet auf dich",
    waitingDescription:
      "Prüfe, ob der Code mit dem auf dem Computer übereinstimmt, bevor du zustimmst.",
    code: (code: string) => `Code ${code}`,
    requested: (when: string) => `angefragt ${when}`,
    approve: "Zustimmen",
    deny: "Ablehnen",
    approved: (name: string) =>
      `${name} ist bestätigt. Die Anmeldung schließt sich von selbst ab.`,
    denied: (name: string) => `${name} wurde abgelehnt.`,
    decideFailed:
      "Deine Antwort konnte nicht gespeichert werden. Vielleicht ist die Anmeldung abgelaufen; starte sie auf dem Computer neu.",

    listTitle: "Angemeldete Geräte",
    empty: "Noch keine Geräte. Füge eines mit der Zeile oben hinzu.",
    colName: "Name",
    colSystem: "System",
    colSignedIn: "Angemeldet",
    colLastUse: "Zuletzt genutzt",
    never: "Noch nicht genutzt",
    signOut: "Abmelden",
    signOutTitle: (name: string) => `${name} abmelden?`,
    signOutText:
      "Ab seiner nächsten Anfrage kann es deine Zugangsdaten nicht mehr nutzen. Um es wieder zu nutzen, füge es neu hinzu.",
    signOutConfirm: "Gerät abmelden",
    signedOut: (name: string) => `${name} ist abgemeldet.`,
    signOutFailed:
      "Das Gerät konnte nicht abgemeldet werden. Versuch es nochmal.",

    confirmTitle: "Gerät anmelden",
    confirmDescription:
      "Ein Computer möchte deine gespeicherten Zugangsdaten über palaia nutzen.",
    enterCode: "Code, den der Computer zeigt",
    enterCodeHint: "Acht Buchstaben, zum Beispiel BCDF-GHJK.",
    continue: "Weiter",
    notFoundTitle: "Keine Anmeldung mit diesem Code",
    notFoundText:
      "Sie ist abgelaufen (nach zehn Minuten) oder der Code ist vertippt. Starte die Anmeldung auf dem Computer neu.",
    wantsTitle: (name: string) => `${name} möchte sich anmelden`,
    fieldName: "Computer",
    fieldSystem: "System",
    fieldTime: "Angefragt um",
    fieldCode: "Code",
    matchHint:
      "Stimme nur zu, wenn du das selbst auf deinem Computer gestartet hast und der Code übereinstimmt.",
    doneApproved:
      "Bestätigt. Der Computer schließt die Anmeldung in ein paar Sekunden selbst ab.",
    doneDenied: "Abgelehnt. Der Computer ist nicht angemeldet.",
    alreadyDecided: "Diese Anmeldung wurde schon beantwortet.",
    toDevices: "Zu den Geräten",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel oder AMD" : arch,
  },
});
