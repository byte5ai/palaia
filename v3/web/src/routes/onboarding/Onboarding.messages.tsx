/**
 * The first-run setup's own texts (Onboarding.tsx, steps.ts and
 * RestartByHand.tsx), in English and German — see `lib/i18n.ts`. Labels of
 * other pages that are not translated yet (Settings › Access & sign-in) stay
 * as those pages show them.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../../lib/i18n";

export const onboardingMessages = defineMessages("onboarding", {
  en: {
    documentTitle: "Set up · palaia",
    leaveSetup: "Leave setup",
    cantReach: "Can't reach palaia",
    loading: "Loading setup…",
    noAnswerTitle: "palaia doesn't answer right now",
    triesAgain: (error: string) => `${error} This page tries again by itself.`,
    needsALook: "palaia needs a look",
    stillReachable: "Until then, palaia can still be reached from the internet.",
    continue: "Continue",
    // The steps, as the step list names them.
    stepGoal: "How you'll use palaia",
    stepMemory: "Your first memory",
    stepAccount: "Your account",
    stepCloud: "Cloud access",
    stepConnect: "Connect an AI app",
    stepModel: "Tidying up",
    stepConsolidation: "When to tidy up",
    stepDone: "Done",
    // How you'll use palaia
    goalTitle: "How do you want to use palaia?",
    goalDescription: "You can change this later in Settings › Access & sign-in.",
    goalCloudTitle: "With ChatGPT and Claude",
    goalCloudText:
      "Your AI apps — also the Claude app on your phone or Mac — reach palaia over a secure " +
      "web address and sign in with your account. This dashboard stays on your private network.",
    goalPrivateTitle: "Only on my own devices",
    goalPrivateText:
      "For AI apps on computers in your private network, such as Claude Desktop or Claude " +
      "Code CLI. ChatGPT and claude.ai can't connect.",
    recommended: "Recommended",
    internetOffTitle: "This turns off access from the internet",
    internetOffText:
      "Only devices on your network or VPN can reach palaia afterwards. ChatGPT, claude.ai and " +
      "other apps that connect from the internet stop working.",
    // Your first memory
    memoryReadyTitle: "Your memory is ready",
    memoryReadyOne: (name: string) => `“${name}” is where your AI apps save and find notes.`,
    memoryReadyMany: (count: number) => `${count} memories are ready for your AI apps.`,
    keyError: "Use lowercase letters, numbers and dashes, starting with a letter or number.",
    memoryTitle: "Create your first memory",
    memoryDescription:
      "A memory is a folder of notes your AI apps read and write. You can add more later.",
    createMemory: "Create memory",
    nameLabel: "Name",
    nameHint: "Lowercase letters, numbers and dashes, e.g. work.",
    purposeLabel: "What it's for",
    purposeHint: "AI apps read this to choose the right memory. Leave it empty to add it later.",
    purposePlaceholder: "Projects, decisions and notes",
    moreOptions: "More options",
    folderLabel: "Folder",
    folderHint: "Leave empty to keep it in palaia's data folder.",
    exampleNotes: "Add two example notes",
    exampleNotesNote: "— delete them any time",
    history: "Every change is saved with its history, so you can undo it.",
    // Your account
    accountReadyTitle: "Your account is set up",
    accountReadyCloud:
      "You sign in with it to this dashboard and when an AI app connects to palaia.",
    accountReadyPrivate: "You sign in with it to this dashboard.",
    restartSignInTitle: "Restart palaia to turn on sign-in",
    restartSignInText:
      "After the restart, palaia asks for your password, then setup continues here.",
    passwordsDiffer: "The two passwords are not the same.",
    accountTitle: "Create your account",
    accountCloud:
      "You sign in with this account to the dashboard and whenever ChatGPT or Claude " +
      "connects. AI apps never see the password.",
    accountPrivate:
      "Optional. With an account, this dashboard asks for your password; without one, " +
      "anyone on your private network can open it.",
    skip: "Skip",
    createAccount: "Create account",
    username: "Username",
    password: "Password",
    passwordHint: (length: number) => `At least ${length} characters.`,
    repeatPassword: "Repeat the password",
    suggestPassword: "Suggest a password",
    suggestAnother: "Suggest another",
    suggestedLabel: "Suggested password",
    suggestedHint:
      "It's in both fields now. Save it in your password manager or write it down before you " +
      "continue: palaia can't show it again.",
    copy: "Copy",
    passwordCopied: "Password copied.",
    passwordCopyFailed: "Couldn't copy. Select the password and copy it yourself.",
    signInRestartNote: "Turning sign-in on restarts palaia once.",
    // Done
    doneTitle: "You're set up",
    openPalaia: "Open palaia",
    connectAnother: "Connect another AI app",
    rowMemory: "Memory",
    noneYet: "None yet",
    rowAccount: "Account",
    setUp: "Set up",
    notSetUp: "Not set up",
    rowCloud: "Cloud access",
    on: "On",
    off: "Off",
    rowApp: "AI app",
    connected: "Connected",
    waitingFirst: "Waiting for the first request",
    pillDone: "Done",
    pillOpen: "Open",
    // Issue 745: the sentence that starts bringing an existing memory in,
    // the same one the install skill gives at its end.
    migrateHint: (phrase: string) =>
      `Have notes or an AI memory somewhere else? Any time, tell an AI app connected to ` +
      `palaia “${phrase}”. Nothing in the old tool is changed.`,
    migratePhrase: "bring my old memory into palaia",
    // RestartByHand
    restartByHandTitle: "Restart palaia on its server",
    restartByHandText: (command: ReactNode) => (
      <>This palaia can't restart itself here. Run {command} where it runs.</>
    ),
    restartByHandContinues: "This page continues by itself once palaia is back.",
  },
  de: {
    documentTitle: "Einrichten · palaia",
    leaveSetup: "Einrichtung verlassen",
    cantReach: "palaia ist nicht erreichbar",
    loading: "Die Einrichtung wird geladen…",
    noAnswerTitle: "palaia antwortet gerade nicht",
    triesAgain: (error: string) => `${error} Die Seite versucht es von selbst noch einmal.`,
    needsALook: "Bei palaia stimmt etwas nicht",
    stillReachable: "Bis dahin ist palaia noch aus dem Internet erreichbar.",
    continue: "Weiter",
    stepGoal: "Wie du palaia nutzt",
    stepMemory: "Dein erstes Gedächtnis",
    stepAccount: "Dein Konto",
    stepCloud: "Cloud-Zugang",
    stepConnect: "Eine KI-App verbinden",
    stepModel: "Aufräumen",
    stepConsolidation: "Wann aufräumen",
    stepDone: "Fertig",
    goalTitle: "Wie willst du palaia nutzen?",
    goalDescription: "Du kannst das später unter Settings › Access & sign-in ändern.",
    goalCloudTitle: "Mit ChatGPT und Claude",
    goalCloudText:
      "Deine KI-Apps, auch die Claude-App auf deinem Handy oder Mac, erreichen palaia über " +
      "eine sichere Webadresse und melden sich mit deinem Konto an. Dieses Dashboard bleibt " +
      "in deinem privaten Netzwerk.",
    goalPrivateTitle: "Nur auf meinen eigenen Geräten",
    goalPrivateText:
      "Für KI-Apps auf Computern in deinem privaten Netzwerk, etwa Claude Desktop oder " +
      "Claude Code CLI. ChatGPT und claude.ai können sich nicht verbinden.",
    recommended: "Empfohlen",
    internetOffTitle: "Damit schaltest du den Zugang aus dem Internet aus",
    internetOffText:
      "Danach erreichen nur noch Geräte in deinem Netzwerk oder VPN palaia. ChatGPT, " +
      "claude.ai und andere Apps, die sich über das Internet verbinden, funktionieren dann " +
      "nicht mehr.",
    memoryReadyTitle: "Dein Gedächtnis ist bereit",
    memoryReadyOne: (name: string) => `In „${name}“ speichern und finden deine KI-Apps Notizen.`,
    memoryReadyMany: (count: number) => `${count} Gedächtnisse stehen deinen KI-Apps bereit.`,
    keyError:
      "Nimm Kleinbuchstaben, Ziffern und Bindestriche, am Anfang einen Buchstaben oder eine " +
      "Ziffer.",
    memoryTitle: "Leg dein erstes Gedächtnis an",
    memoryDescription:
      "Ein Gedächtnis ist ein Ordner mit Notizen, die deine KI-Apps lesen und schreiben. " +
      "Weitere kannst du später anlegen.",
    createMemory: "Gedächtnis anlegen",
    nameLabel: "Name",
    nameHint: "Kleinbuchstaben, Ziffern und Bindestriche, z. B. work.",
    purposeLabel: "Wofür es da ist",
    purposeHint:
      "Daran erkennen KI-Apps das richtige Gedächtnis. Lass es leer, wenn du es später " +
      "ergänzen willst.",
    purposePlaceholder: "Projekte, Entscheidungen und Notizen",
    moreOptions: "Weitere Optionen",
    folderLabel: "Ordner",
    folderHint: "Lass es leer, dann liegt es in palaias Datenordner.",
    exampleNotes: "Zwei Beispielnotizen anlegen",
    exampleNotesNote: "– du kannst sie jederzeit löschen",
    history: "Jede Änderung wird mit ihrem Verlauf gespeichert, du kannst sie also rückgängig machen.",
    accountReadyTitle: "Dein Konto ist eingerichtet",
    accountReadyCloud:
      "Damit meldest du dich hier im Dashboard an und wenn sich eine KI-App mit palaia verbindet.",
    accountReadyPrivate: "Damit meldest du dich hier im Dashboard an.",
    restartSignInTitle: "Starte palaia neu, um die Anmeldung einzuschalten",
    restartSignInText:
      "Nach dem Neustart fragt palaia nach deinem Passwort, dann geht die Einrichtung hier weiter.",
    passwordsDiffer: "Die beiden Passwörter sind nicht gleich.",
    accountTitle: "Leg dein Konto an",
    accountCloud:
      "Mit diesem Konto meldest du dich im Dashboard an und jedes Mal, wenn sich ChatGPT oder " +
      "Claude verbindet. KI-Apps sehen das Passwort nie.",
    accountPrivate:
      "Optional. Mit einem Konto fragt dieses Dashboard nach deinem Passwort; ohne Konto kann " +
      "es jeder in deinem privaten Netzwerk öffnen.",
    skip: "Überspringen",
    createAccount: "Konto anlegen",
    username: "Benutzername",
    password: "Passwort",
    passwordHint: (length: number) => `Mindestens ${length} Zeichen.`,
    repeatPassword: "Passwort wiederholen",
    suggestPassword: "Passwort vorschlagen",
    suggestAnother: "Anderes vorschlagen",
    suggestedLabel: "Vorgeschlagenes Passwort",
    suggestedHint:
      "Es steht jetzt in beiden Feldern. Speicher es in deinem Passwort-Manager oder schreib " +
      "es auf, bevor du weitermachst: palaia kann es dir nicht noch einmal zeigen.",
    copy: "Kopieren",
    passwordCopied: "Passwort kopiert.",
    passwordCopyFailed: "Kopieren ging nicht. Markier das Passwort und kopier es selbst.",
    signInRestartNote: "Wenn du die Anmeldung einschaltest, startet palaia einmal neu.",
    doneTitle: "Alles eingerichtet",
    openPalaia: "palaia öffnen",
    connectAnother: "Weitere KI-App verbinden",
    rowMemory: "Gedächtnis",
    noneYet: "Noch keins",
    rowAccount: "Konto",
    setUp: "Eingerichtet",
    notSetUp: "Nicht eingerichtet",
    rowCloud: "Cloud-Zugang",
    on: "An",
    off: "Aus",
    rowApp: "KI-App",
    connected: "Verbunden",
    waitingFirst: "Wartet auf die erste Anfrage",
    pillDone: "Erledigt",
    pillOpen: "Offen",
    migrateHint: (phrase: string) =>
      `Notizen oder ein KI-Gedächtnis woanders? Sag jederzeit einer mit palaia verbundenen ` +
      `KI-App „${phrase}“. Im alten Tool ändert sich nichts.`,
    migratePhrase: "Hol mein altes Gedächtnis nach palaia",
    restartByHandTitle: "Starte palaia auf seinem Server neu",
    restartByHandText: (command: ReactNode) => (
      <>Dieses palaia kann sich hier nicht selbst neu starten. Führ {command} dort aus, wo es läuft.</>
    ),
    restartByHandContinues: "Die Seite macht von selbst weiter, sobald palaia wieder da ist.",
  },
});
