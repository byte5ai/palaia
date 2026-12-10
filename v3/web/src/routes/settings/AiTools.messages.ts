import { defineMessages } from "../../lib/i18n";

export const aiToolsMessages = defineMessages("aiTools", {
  en: {
    title: "AI tools",
    settings: "Settings",
    description:
      "AI tools on the palaia server that can tidy up your memories with your own subscription.",
    privacy:
      "palaia never sees or stores your sign-ins: each tool keeps its own, and runs count against your own plan's usage limits.",
    checkAgain: "Check again",
    checking: "Checking…",
    loading: "Looking for AI tools on the server…",
    loadFailed: "Couldn't read which AI tools are on the server.",
    tryAgain: "Try again",
    unavailableTitle: "This palaia can't use AI tools on its server",
    unavailableText:
      "That needs a small extra service on the server, which the palaia installer sets up when you agree to it. " +
      "Installs with Docker Compose or from an app store don't have it. You can use an API key instead.",
    toModel: "Choose a model",
    movedTitle: "Sign in to your AI tools again",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Since this server was secured, palaia runs the AI tools as its own user ${user}, no longer as ${fromUser}. ` +
      `Their sign-ins stayed with ${fromUser}, and palaia doesn't use them. Install or sign in again below: ${tools}.`,
    stateNotInstalled: "Not installed",
    stateSignedOut: "Not signed in",
    stateSignInUnknown: "Sign-in not checked",
    stateSignedIn: "Signed in",
    stateChecking: "Checking",
    stateCannotConfine: "Can't be used",
    textNotInstalled: "Not on this server yet.",
    textSignedOut: "Installed. Sign in with your own account to use it.",
    textSignInUnknown:
      "Installed. palaia couldn't check the sign-in just now, so it may well be signed in. Choose Check again.",
    textSignedIn: "Signed in.",
    plan: (plan: string) => `Signed in · plan: ${plan}`,
    textChecking: "Making sure it can be kept to palaia's own tools. This takes a moment.",
    cannotConfine: (reason: string) =>
      `Found, but palaia can't keep it from running other programs or changing files: ${reason}`,
    cannotConfineNoReason:
      "Found, but palaia can't keep it from running other programs or changing files, so it isn't offered.",
    version: (version: string) => `Version ${version}`,
    install: "Install",
    signIn: "Sign in",
    signOut: "Sign out",
    signOutInside: (label: string) =>
      `${label} signs out only from inside itself: open it on the server and use its /logout command.`,
    ramWarning: (label: string, gb: string) =>
      `${label} asks for at least 4 GB of memory; this server has ${gb} GB. It may run slowly or not start.`,
    ramWarningUnknown: (label: string) =>
      `${label} asks for at least 4 GB of memory, and this server has less. It may run slowly or not start.`,
    installing: (label: string) => `Installing ${label}…`,
    installDone: (label: string) => `${label} is installed.`,
    installFailed: (code: number) => `The install didn't finish (exit code ${code}).`,
    installNoResult: "The install ended without a result.",
    installOutput: (label: string) => `Install output for ${label}`,
    close: "Close",
    signOutTitle: (label: string) => `Sign out of ${label} on the palaia server?`,
    signOutText:
      "palaia can't use it until you sign in again. Your account and plan stay as they are.",
    signedOut: (label: string) => `Signed out of ${label}.`,
    signOutFailed: (code: number) => `Signing out didn't work (exit code ${code}).`,
    signInDone: (label: string) => `Sign-in for ${label} finished.`,
    signInEnded: (label: string, code: number) =>
      `Sign-in for ${label} ended without success (exit code ${code}).`,
    signInTimedOut: "The sign-in window closed after 15 minutes. Start again when you are ready.",
  },
  de: {
    title: "KI-Werkzeuge",
    settings: "Einstellungen",
    description:
      "KI-Werkzeuge auf dem palaia-Server, die deine Erinnerungen mit deinem eigenen Abo aufräumen können.",
    privacy:
      "palaia sieht und speichert deine Anmeldungen nie: Jedes Werkzeug verwaltet seine eigene, und jeder Lauf zählt auf die Nutzungsgrenzen deines eigenen Tarifs.",
    checkAgain: "Erneut prüfen",
    checking: "Wird geprüft …",
    loading: "Suche KI-Werkzeuge auf dem Server …",
    loadFailed: "Konnte nicht lesen, welche KI-Werkzeuge auf dem Server sind.",
    tryAgain: "Noch einmal versuchen",
    unavailableTitle: "Dieses palaia kann keine KI-Werkzeuge auf seinem Server nutzen",
    unavailableText:
      "Dafür braucht es einen kleinen Zusatzdienst auf dem Server, den der palaia-Installer einrichtet, wenn du zustimmst. " +
      "Installationen mit Docker Compose oder aus einem App-Store haben ihn nicht. Du kannst stattdessen einen API-Schlüssel nutzen.",
    toModel: "Modell wählen",
    movedTitle: "Melde dich erneut bei deinen KI-Werkzeugen an",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Seit dieser Server abgesichert ist, startet palaia die KI-Werkzeuge als eigenen Benutzer ${user}, nicht mehr als ${fromUser}. ` +
      `Ihre Anmeldungen sind bei ${fromUser} geblieben, und palaia nutzt sie nicht. Installiere sie oder melde dich unten erneut an: ${tools}.`,
    stateNotInstalled: "Nicht installiert",
    stateSignedOut: "Nicht angemeldet",
    stateSignInUnknown: "Anmeldung nicht geprüft",
    stateSignedIn: "Angemeldet",
    stateChecking: "Wird geprüft",
    stateCannotConfine: "Nicht nutzbar",
    textNotInstalled: "Noch nicht auf diesem Server.",
    textSignedOut: "Installiert. Melde dich mit deinem eigenen Konto an, um es zu nutzen.",
    textSignInUnknown:
      "Installiert. palaia konnte die Anmeldung gerade nicht prüfen, vielleicht bist du angemeldet. Wähle „Erneut prüfen“.",
    textSignedIn: "Angemeldet.",
    plan: (plan: string) => `Angemeldet · Tarif: ${plan}`,
    textChecking:
      "Prüft, ob es sich auf palaias eigene Werkzeuge beschränken lässt. Das dauert einen Moment.",
    cannotConfine: (reason: string) =>
      `Gefunden, aber palaia kann es nicht davon abhalten, andere Programme zu starten oder Dateien zu ändern: ${reason}`,
    cannotConfineNoReason:
      "Gefunden, aber palaia kann es nicht davon abhalten, andere Programme zu starten oder Dateien zu ändern, deshalb wird es nicht angeboten.",
    version: (version: string) => `Version ${version}`,
    install: "Installieren",
    signIn: "Anmelden",
    signOut: "Abmelden",
    signOutInside: (label: string) =>
      `${label} meldet sich nur von innen ab: Öffne es auf dem Server und nutze dort seinen Befehl /logout.`,
    ramWarning: (label: string, gb: string) =>
      `${label} verlangt mindestens 4 GB Arbeitsspeicher; dieser Server hat ${gb} GB. Es läuft dann vielleicht langsam oder startet nicht.`,
    ramWarningUnknown: (label: string) =>
      `${label} verlangt mindestens 4 GB Arbeitsspeicher, und dieser Server hat weniger. Es läuft dann vielleicht langsam oder startet nicht.`,
    installing: (label: string) => `${label} wird installiert …`,
    installDone: (label: string) => `${label} ist installiert.`,
    installFailed: (code: number) => `Die Installation ist nicht fertig geworden (Exit-Code ${code}).`,
    installNoResult: "Die Installation hat ohne Ergebnis aufgehört.",
    installOutput: (label: string) => `Ausgabe der Installation von ${label}`,
    close: "Schließen",
    signOutTitle: (label: string) => `Von ${label} auf dem palaia-Server abmelden?`,
    signOutText:
      "palaia kann es erst wieder nutzen, wenn du dich erneut anmeldest. Dein Konto und dein Tarif bleiben, wie sie sind.",
    signedOut: (label: string) => `Von ${label} abgemeldet.`,
    signOutFailed: (code: number) => `Das Abmelden hat nicht geklappt (Exit-Code ${code}).`,
    signInDone: (label: string) => `Anmeldung bei ${label} abgeschlossen.`,
    signInEnded: (label: string, code: number) =>
      `Die Anmeldung bei ${label} hat ohne Erfolg aufgehört (Exit-Code ${code}).`,
    signInTimedOut:
      "Das Anmeldefenster hat sich nach 15 Minuten geschlossen. Fang neu an, wenn du so weit bist.",
  },
});

export const signInMessages = defineMessages("aiToolSignIn", {
  en: {
    title: (label: string) => `Sign in to ${label}`,
    starting: "Starting the sign-in…",
    terminal: (label: string) => `Sign-in for ${label}`,
    openLink: "Open link",
    openLinkTo: (host: string) => `Open link (${host})`,
    codeLabel: "Your code",
    codeHint: "Open the link, enter this code.",
    copy: "Copy code",
    copied: "Code copied.",
    copyFailed: "Couldn't copy the code. Select it and copy it by hand.",
    cancel: "Cancel sign-in",
    close: "Close",
    connectionLost: "The connection to the sign-in ended. Close this and try again.",
    hintClaude:
      "Open the link and sign in. The page then shows a code: paste it into the box below and press Enter.",
    hintCodex:
      "Open the link and enter the code. This only works when sign-in with a device code is turned on in your ChatGPT account's security settings (for a work account, your admin turns it on).",
    hintAgy:
      "Follow the steps below. When the page shows a code after you signed in, paste it into the box below and press Enter.",
    hintGrok: "Open the link and enter the code. The sign-in finishes by itself.",
    typeHere: "Click into the box below to type or paste.",
  },
  de: {
    title: (label: string) => `Bei ${label} anmelden`,
    starting: "Anmeldung wird gestartet …",
    terminal: (label: string) => `Anmeldung bei ${label}`,
    openLink: "Link öffnen",
    openLinkTo: (host: string) => `Link öffnen (${host})`,
    codeLabel: "Dein Code",
    codeHint: "Öffne den Link und gib diesen Code ein.",
    copy: "Code kopieren",
    copied: "Code kopiert.",
    copyFailed: "Code konnte nicht kopiert werden. Markiere ihn und kopiere ihn von Hand.",
    cancel: "Anmeldung abbrechen",
    close: "Schließen",
    connectionLost: "Die Verbindung zur Anmeldung ist beendet. Schließe dies und versuch es noch einmal.",
    hintClaude:
      "Öffne den Link und melde dich an. Die Seite zeigt dann einen Code: Füge ihn in das Feld unten ein und drück Enter.",
    hintCodex:
      "Öffne den Link und gib den Code ein. Das klappt nur, wenn die Anmeldung mit Gerätecode in den Sicherheitseinstellungen deines ChatGPT-Kontos eingeschaltet ist (bei einem Firmenkonto schaltet sie dein Admin ein).",
    hintAgy:
      "Folge den Schritten unten. Wenn die Seite nach der Anmeldung einen Code zeigt, füge ihn in das Feld unten ein und drück Enter.",
    hintGrok: "Öffne den Link und gib den Code ein. Die Anmeldung schließt sich von selbst ab.",
    typeHere: "Klick in das Feld unten, um zu tippen oder einzufügen.",
  },
});

/** Fallbacks for the stable `code` of an `/api/ai-tools/*` error, used when
 * the hub sends no `detail` of its own. */
export const aiToolErrorMessages = defineMessages("aiToolErrors", {
  en: {
    bad_request: "palaia's server didn't accept this request. Reload the page and try again.",
    not_confined:
      "palaia could not make sure this tool only reaches your memory, so it is not used.",
    busy: "palaia is already installing or signing in to this tool. Wait until that finishes.",
    not_found: "This tool is not installed on the server.",
    unsupported: "This tool has no sign-out command; sign out inside the tool itself.",
    start_failed: "The tool could not be started on the server.",
    output_limit:
      "The sign-in printed far more than a sign-in does, so palaia stopped it. Start the sign-in again.",
    internal: "The helper on the server ran into an error. Check again in a moment.",
    no_helper:
      "This palaia can't use AI tools on its server: the small extra service for them isn't set up.",
    unknown: "Something went wrong with the AI tools on the server. Check again in a moment.",
  },
  de: {
    bad_request:
      "Der palaia-Server hat diese Anfrage nicht angenommen. Lade die Seite neu und versuch es noch einmal.",
    not_confined:
      "palaia konnte nicht sicherstellen, dass dieses Werkzeug nur dein Gedächtnis erreicht, deshalb wird es nicht genutzt.",
    busy: "palaia installiert dieses Werkzeug schon oder meldet es gerade an. Warte, bis das fertig ist.",
    not_found: "Dieses Werkzeug ist auf dem Server nicht installiert.",
    unsupported:
      "Dieses Werkzeug hat keinen Befehl zum Abmelden; melde dich im Werkzeug selbst ab.",
    start_failed: "Das Werkzeug konnte auf dem Server nicht gestartet werden.",
    output_limit:
      "Die Anmeldung hat weit mehr ausgegeben, als eine Anmeldung braucht, deshalb hat palaia sie gestoppt. Starte die Anmeldung noch einmal.",
    internal:
      "Der Hilfsdienst auf dem Server ist auf einen Fehler gestoßen. Prüf es gleich noch einmal.",
    no_helper:
      "Dieses palaia kann keine KI-Werkzeuge auf seinem Server nutzen: Der kleine Zusatzdienst dafür ist nicht eingerichtet.",
    unknown:
      "Bei den KI-Werkzeugen auf dem Server ist etwas schiefgelaufen. Prüf es gleich noch einmal.",
  },
});
