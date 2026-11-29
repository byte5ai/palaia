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
    waitingForFirstUse: "Waiting for first use",
    readyToConnect: "Ready to connect",
    connectedLastRequest: (ago: string) => `Connected — last request ${ago}.`,
    keyCreatedDesktop: "Access key created. Copy the settings below, then test the connection.",
    keyCreated: "Access key created. Paste it into the app, then test the connection.",
    introDesktop: "Connect directly from a computer that can reach this palaia.",
    intro: (app: string) => `Create an access key for ${app}, then paste one command.`,
    desktopSettingsTab: "Desktop settings",
    codexCliTab: "Codex CLI",
    commandTab: "Command",
    promptTab: "Prompt",
    configFileTab: "Config file",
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
    advanced: "Advanced",
    creatingKey: "Creating access key…",
    createKey: "Create access key",
    setUp: "Set up the connection",
    pasteInto: (app: string) => `Paste into ${app}`,
    howToConnect: (app: string) => `How to connect ${app}`,
    copy: "Copy",
    copySettings: "Copy settings",
    download: (file: string) => `Download ${file}`,
    saveWhere: (app: string) => `Save it where ${app} reads its settings.`,
    copyPrompt: "Copy prompt",
    setsItselfUp: "The app sets itself up and reports back.",
    keyShownOnce: "Access key (shown once)",
    keepKeyLocal: "Keep the key in your local settings. Paste only the test prompt into chat.",
    keyInCommand: "It’s already in the command above. Copy it now — palaia can’t show it again.",
    keyLost:
      "This connection needs the access key shown when it was created. Lost it? Replace the " +
      "access key below — the old one stops working.",
    test: "Test the connection",
    copyTestPrompt: "Copy test prompt",
    askApp: (app: string) =>
      `Ask ${app}: “What do you remember about this project?” This turns green when palaia ` +
      "receives the request.",
    waitingFirstRequest: "Waiting for the first request…",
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
    waitingForFirstUse: "Wartet auf die erste Nutzung",
    readyToConnect: "Bereit zum Verbinden",
    connectedLastRequest: (ago: string) => `Verbunden – letzte Anfrage ${ago}.`,
    keyCreatedDesktop:
      "Zugangsschlüssel erstellt. Kopier die Einstellungen unten und teste dann die Verbindung.",
    keyCreated: "Zugangsschlüssel erstellt. Füg ihn in die App ein und teste dann die Verbindung.",
    introDesktop: "Verbinde dich direkt von einem Computer, der dieses palaia erreicht.",
    intro: (app: string) =>
      `Erstell einen Zugangsschlüssel für ${app} und füg dann einen Befehl ein.`,
    desktopSettingsTab: "Desktop-Einstellungen",
    codexCliTab: "Codex CLI",
    commandTab: "Befehl",
    promptTab: "Prompt",
    configFileTab: "Konfigurationsdatei",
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
    advanced: "Erweitert",
    creatingKey: "Zugangsschlüssel wird erstellt…",
    createKey: "Zugangsschlüssel erstellen",
    setUp: "Verbindung einrichten",
    pasteInto: (app: string) => `In ${app} einfügen`,
    howToConnect: (app: string) => `So verbindest du ${app}`,
    copy: "Kopieren",
    copySettings: "Einstellungen kopieren",
    download: (file: string) => `${file} herunterladen`,
    saveWhere: (app: string) => `Speichere sie dort, wo ${app} seine Einstellungen liest.`,
    copyPrompt: "Prompt kopieren",
    setsItselfUp: "Die App richtet sich selbst ein und meldet sich zurück.",
    keyShownOnce: "Zugangsschlüssel (wird nur einmal gezeigt)",
    keepKeyLocal:
      "Lass den Schlüssel in deinen lokalen Einstellungen. Füg nur den Test-Prompt in den Chat ein.",
    keyInCommand:
      "Er steht schon im Befehl oben. Kopier ihn jetzt – palaia kann ihn nicht noch einmal zeigen.",
    keyLost:
      "Diese Verbindung braucht den Zugangsschlüssel, der beim Erstellen angezeigt wurde. " +
      "Verloren? Ersetz den Zugangsschlüssel unten – der alte funktioniert dann nicht mehr.",
    test: "Verbindung testen",
    copyTestPrompt: "Test-Prompt kopieren",
    askApp: (app: string) =>
      `Frag ${app}: „Was weißt du über dieses Projekt?“ Das hier wird grün, sobald palaia die ` +
      "Anfrage bekommt.",
    waitingFirstRequest: "Warte auf die erste Anfrage…",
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
