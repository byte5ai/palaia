/**
 * The connect panel's texts (`ConnectPanel.tsx`, an app on the private
 * network), in English and German — see `lib/i18n.ts`. The app's name comes
 * in as `app`; the texts of the app list itself are in
 * `lib/clients.messages.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const connectPanelMessages = defineMessages("connectPanel", {
  en: {
    toolSet: "Tool set",
    toolSetOption: (label: string, tools: number) => `${label} · ${tools} tools`,
    toolSetHint: (app: string) =>
      `Tool sets limit which memories and tools ${app} sees. Fewer tools help an AI pick the ` +
      "right one. Change them under Settings › Advanced.",
    revoked: (app: string) => `${app} can no longer use palaia.`,
    more: "More options",
    waitingFor: (app: string) => `Waiting for ${app} …`,
    lastRequest: (ago: string) => `Last request ${ago}`,
    signedInAgo: (ago: string) => `Signed in ${ago}`,
    connectAgainHint: (app: string) =>
      `Setting up ${app} on another computer, or again on this one? Connect again.`,
    connectAgain: "Connect again",
    signOut: "Sign out",
    signOutTitle: (app: string) => `Sign ${app} out?`,
    signOutBody: (app: string) =>
      `${app} can no longer renew its sign-in. It stops reading and saving your memories ` +
      "once the current one runs out, within 15 minutes by default. To connect it again, " +
      "paste the command again.",
    signedOut: (app: string) => `${app} is signed out.`,
    signInIntro: (app: string) =>
      `${app} signs in with your palaia account, so there is no access key to copy.`,
    pasteInTerminal: "Paste this into a terminal and press Enter",
    signInNext: "Your browser opens: sign in with your palaia account and click Allow.",
    letAppSetUp: (app: string) => `Or let ${app} set it up`,
    pasteIntoChat: (app: string) => `Paste it into a chat with ${app}.`,
    keyInsteadHint: "No browser on this computer, or signing in doesn’t work? Use an access key.",
    useKeyInstead: "Use an access key instead",
    signInInsteadHint: (app: string) =>
      `${app} can also sign in with your palaia account, with no key to copy.`,
    useSignInInstead: "Sign in with your account instead",
    createKeyTitle: (app: string) => `Create an access key for ${app}`,
    createKeyHint: "Next you paste one command, and the key is already in it.",
    alreadySetUp: (app: string) => `Already set up ${app}? Then try it`,
    replaceToContinue:
      "Not set up yet, or the key is lost? palaia shows a key only once, so replace it: you get " +
      "a new command, and the old key stops working.",
    askIt: (app: string) => `Ask ${app}: “What do you remember about this project?”`,
    desktopTestThen: "Then start a chat and send this:",
    replacedDesktop: "New access key created. Update your local settings.",
    replaced: "New access key created. Paste the new command into the app.",
    replacedOldMayWork: (detail: string) =>
      `New access key created, but the old one may still work. ${detail} Replace the access ` +
      "key again to turn it off.",
    copied: (what: string) => `${what} copied.`,
    copyFailed: "Couldn't copy. Select the text and copy it yourself.",
    command: "Command",
    settings: "Settings",
    prompt: "Prompt",
    accessKey: "Access key",
    testPrompt: "Test prompt",
    connected: "Connected",
    introDesktop: "Connect directly from a computer that can reach this palaia.",
    desktopSettingsTab: "Desktop settings",
    codexCliTab: "Codex CLI",
    title: (app: string) => `Connect ${app}`,
    chooseWhat: (app: string) => `Choose what ${app} can use`,
    memory: "Memory",
    read: "Read",
    save: "Save",
    readMemory: (memory: string) => `Read ${memory}`,
    saveToMemory: (memory: string) => `Save to ${memory}`,
    uncheckSave: "Uncheck Save for read-only access.",
    selectOne: "Select at least one memory.",
    noMemoryYet: "This tool set has no memory yet. The key works as soon as you create one.",
    everyMemory: "Every memory, read and save.",
    creatingKey: "Creating access key…",
    createKey: "Create access key",
    managePalaia: (app: string) =>
      `Let ${app} manage palaia: updates, settings, backups, connections`,
    managePalaiaHint:
      "Only tick this for an app you trust like yourself. It could change every setting and " +
      "start every action the dashboard has. You can take it back under AI apps.",
    setUp: "Set up the connection",
    pasteInto: (app: string) => `Paste into ${app}`,
    howToConnect: (app: string) => `How to connect ${app}`,
    copy: "Copy",
    copySettings: "Copy settings",
    download: (file: string) => `Download ${file}`,
    saveWhere: (app: string) => `Save it where ${app} reads its settings.`,
    copyPrompt: "Copy prompt",
    keyShownOnce: "Access key (shown once)",
    keepKeyLocal: "Keep the key in your local settings. Paste only the test prompt into chat.",
    keyInCommand: "It’s already in the command above. palaia can’t show it again.",
    replaceKey: "Replace access key",
    revokeAccess: "Revoke access",
    revokeTitle: (app: string) => `Revoke access for ${app}?`,
    revokeBody: (app: string) =>
      `${app} stops reading and saving your memories right away. You can connect it again ` +
      "later with a new access key.",
    replaceTitle: (app: string) => `Replace the access key for ${app}?`,
    replaceBody: (app: string) =>
      "palaia creates a new key with the same permissions and turns the old one off. " +
      `${app} stops working until you paste the new command.`,
  },
  de: {
    toolSet: "Tool-Set",
    toolSetOption: (label: string, tools: number) => `${label} · ${tools} Tools`,
    toolSetHint: (app: string) =>
      `Ein Tool-Set legt fest, welche Gedächtnisse und Tools ${app} sieht. Mit weniger Tools ` +
      "findet eine KI leichter das richtige. Ändern kannst du sie unter Settings › Advanced.",
    revoked: (app: string) => `${app} kann palaia nicht mehr nutzen.`,
    more: "Weitere Optionen",
    waitingFor: (app: string) => `Warte auf ${app} …`,
    lastRequest: (ago: string) => `Letzte Anfrage ${ago}`,
    signedInAgo: (ago: string) => `Angemeldet ${ago}`,
    connectAgainHint: (app: string) =>
      `${app} auf einem anderen Computer oder hier noch einmal einrichten? Verbinde neu.`,
    connectAgain: "Neu verbinden",
    signOut: "Abmelden",
    signOutTitle: (app: string) => `${app} abmelden?`,
    signOutBody: (app: string) =>
      `${app} kann seine Anmeldung nicht mehr erneuern. Sobald die aktuelle abläuft, ` +
      "standardmäßig nach höchstens 15 Minuten, kann die App deine Gedächtnisse nicht mehr " +
      "lesen und nichts mehr darin speichern. Um sie wieder zu verbinden, füg den Befehl " +
      "noch einmal ein.",
    signedOut: (app: string) => `${app} ist abgemeldet.`,
    signInIntro: (app: string) =>
      `${app} meldet sich mit deinem palaia-Konto an, du musst also keinen Zugangsschlüssel ` +
      "kopieren.",
    pasteInTerminal: "Füg das in ein Terminal ein und drück Enter",
    signInNext:
      "Dein Browser öffnet sich: Melde dich mit deinem palaia-Konto an und klick auf Allow.",
    letAppSetUp: (app: string) => `Oder lass ${app} das einrichten`,
    pasteIntoChat: (app: string) => `Füg das in einen Chat mit ${app} ein.`,
    keyInsteadHint:
      "Kein Browser auf diesem Computer, oder die Anmeldung klappt nicht? Nimm einen " +
      "Zugangsschlüssel.",
    useKeyInstead: "Stattdessen einen Zugangsschlüssel nutzen",
    signInInsteadHint: (app: string) =>
      `${app} kann sich auch mit deinem palaia-Konto anmelden, ganz ohne Schlüssel zum Kopieren.`,
    useSignInInstead: "Stattdessen mit deinem Konto anmelden",
    createKeyTitle: (app: string) => `Erstell einen Zugangsschlüssel für ${app}`,
    createKeyHint: "Danach fügst du einen Befehl ein, in dem der Schlüssel schon steht.",
    alreadySetUp: (app: string) => `${app} schon eingerichtet? Dann probier es aus`,
    replaceToContinue:
      "Noch nicht eingerichtet, oder der Schlüssel ist weg? palaia zeigt einen Schlüssel nur " +
      "einmal, also ersetz ihn: Du bekommst einen neuen Befehl, und der alte Schlüssel " +
      "funktioniert nicht mehr.",
    askIt: (app: string) => `Frag ${app}: „Was weißt du über dieses Projekt?“`,
    desktopTestThen: "Beginne dann einen Chat und schick das hier:",
    replacedDesktop: "Neuer Zugangsschlüssel erstellt. Aktualisier deine lokalen Einstellungen.",
    replaced: "Neuer Zugangsschlüssel erstellt. Füg den neuen Befehl in die App ein.",
    replacedOldMayWork: (detail: string) =>
      `Neuer Zugangsschlüssel erstellt, aber der alte funktioniert vielleicht noch. ${detail} ` +
      "Ersetz den Zugangsschlüssel noch einmal, um ihn abzuschalten.",
    copied: (what: string) => `${what} kopiert.`,
    copyFailed: "Kopieren ging nicht. Markier den Text und kopier ihn selbst.",
    command: "Befehl",
    settings: "Einstellungen",
    prompt: "Prompt",
    accessKey: "Zugangsschlüssel",
    testPrompt: "Test-Prompt",
    connected: "Verbunden",
    introDesktop: "Verbinde dich direkt von einem Computer, der dieses palaia erreicht.",
    desktopSettingsTab: "Desktop-Einstellungen",
    codexCliTab: "Codex CLI",
    title: (app: string) => `${app} verbinden`,
    chooseWhat: (app: string) => `Wähl, was ${app} nutzen darf`,
    memory: "Gedächtnis",
    read: "Lesen",
    save: "Speichern",
    readMemory: (memory: string) => `${memory} lesen`,
    saveToMemory: (memory: string) => `In ${memory} speichern`,
    uncheckSave: "Nimm das Häkchen bei Speichern weg, wenn die App nur lesen soll.",
    selectOne: "Wähl mindestens ein Gedächtnis.",
    noMemoryYet:
      "Dieses Tool-Set hat noch kein Gedächtnis. Der Schlüssel funktioniert, sobald du eins " +
      "anlegst.",
    everyMemory: "Jedes Gedächtnis, lesen und speichern.",
    creatingKey: "Zugangsschlüssel wird erstellt…",
    createKey: "Zugangsschlüssel erstellen",
    managePalaia: (app: string) =>
      `${app} darf palaia verwalten: Updates, Einstellungen, Backups, Verbindungen`,
    managePalaiaHint:
      "Setz den Haken nur bei einer App, der du wie dir selbst vertraust. Sie könnte jede " +
      "Einstellung ändern und alles starten, was das Dashboard kann. Unter „AI apps“ kannst du es " +
      "jederzeit zurücknehmen.",
    setUp: "Verbindung einrichten",
    pasteInto: (app: string) => `In ${app} einfügen`,
    howToConnect: (app: string) => `So verbindest du ${app}`,
    copy: "Kopieren",
    copySettings: "Einstellungen kopieren",
    download: (file: string) => `${file} herunterladen`,
    saveWhere: (app: string) => `Speichere sie dort, wo ${app} seine Einstellungen liest.`,
    copyPrompt: "Prompt kopieren",
    keyShownOnce: "Zugangsschlüssel (wird nur einmal gezeigt)",
    keepKeyLocal:
      "Lass den Schlüssel in deinen lokalen Einstellungen. Füg nur den Test-Prompt in den Chat ein.",
    keyInCommand: "Er steht schon im Befehl oben. palaia kann ihn nicht noch einmal zeigen.",
    replaceKey: "Zugangsschlüssel ersetzen",
    revokeAccess: "Zugriff entziehen",
    revokeTitle: (app: string) => `${app} den Zugriff entziehen?`,
    revokeBody: (app: string) =>
      `${app} kann deine Gedächtnisse ab sofort nicht mehr lesen und nichts mehr darin ` +
      "speichern. Mit einem neuen Zugangsschlüssel kannst du die App später wieder verbinden.",
    replaceTitle: (app: string) => `Zugangsschlüssel für ${app} ersetzen?`,
    replaceBody: (app: string) =>
      "palaia erstellt einen neuen Schlüssel mit denselben Rechten und schaltet den alten ab. " +
      `${app} funktioniert erst wieder, wenn du den neuen Befehl einfügst.`,
  },
});
