/**
 * Add-ons (SPEC-304), in English and German — see `lib/i18n.ts`. Reasons and
 * errors the hub sends, and its note for the server admin, stay in its
 * English.
 */
import { defineMessages } from "../lib/i18n";

export const marketplaceMessages = defineMessages("marketplace", {
  en: {
    title: "Add-ons",
    description: "Install a tool once and every connected AI app can use it.",
    tabInstalled: "Installed",
    tabBrowse: "Browse",

    kindRemote: "Connects over the internet",
    kindContainer: "Runs on this server",
    kindMcpb: "Installs in Claude Desktop",
    kindSkill: "Skill for an AI app",
    kindPlugin: "Plugin for an AI app",
    byPublisher: (publisher: string) => ` · by ${publisher}`,
    reviewed: "Reviewed by palaia",
    unreviewed: "Unreviewed",
    details: "Details",
    close: "Close",

    notReviewedTitle: "Not reviewed by palaia",
    addedByYou: "You added this one yourself.",
    notReviewedListed:
      "It comes from the add-on list this server follows, and palaia has not reviewed it. Check what it needs before you install it.",
    needsLabel: "What it needs",
    needsNothing: "Nothing beyond running.",
    needsAccess: (permissions: string) => `Access: ${permissions}`,
    runsVersion: "Runs on this server, exactly this version:",
    connectsTo: "Connects to",
    lookingUpVersion: "Looking up the current version…",
    lookingUpAddress: "Checking where it would connect…",
    cannotInstall: (reason: string) => `Can't install it: ${reason}`,
    planChanged:
      "What this add-on would run changed since you opened it. Check the details above, type any keys in again, then install again.",
    toolSets: "Advanced: which tool sets get it",
    install: "Install add-on",
    installing: "Installing…",
    installedToast: (name: string) => `${name} is installed. Your AI apps can use it now.`,
    needsSignIn:
      "A sign-in to the service. You sign in right after installing, and everyone using it through palaia acts as you there.",
    installedSignInToast: (name: string) => `${name} is installed. Sign in to it to use it.`,
    signedInBackToast: "Signed in. Its tools work now.",
    handedOff:
      "This one is set up in the AI app itself, not in palaia. Open the app's page to install it.",
    goToApps: "Go to AI apps",

    running: "Running",
    notRunning: "Not running",
    openScreen: "Open screen",
    update: "Update",
    remove: "Remove",
    updateTitle: (name: string) => `Update ${name}?`,
    updateConfirm: "Update add-on",
    updateText: "It restarts with this version and keeps its stored data:",
    updateKeeps: (names: string) => `It keeps these settings: ${names}.`,
    updateDrops: (names: string) =>
      `This version no longer uses these settings, so palaia deletes them: ${names}.`,
    updateAdds: (names: string) =>
      `This version asks for new settings, which stay empty: ${names}.`,
    updateChanged: (names: string) =>
      `This version keeps these settings differently: ${names}. Remove the add-on and install it again to enter them.`,
    updatedToast: (name: string) => `${name} is up to date.`,
    settings: "Settings",
    settingsTitle: (name: string) => `Settings of ${name}`,
    settingsSave: "Save settings",
    settingsRestarts: "It restarts with the new settings and keeps its stored data.",
    settingsReconnects: "palaia uses the new settings from its next request on.",
    settingsSavedToast: (name: string) => `${name} uses its new settings.`,
    removeTitle: (name: string) => `Remove ${name}?`,
    removeConfirm: "Remove add-on",
    removeText: "Your AI apps can no longer use its tools. You can install it again later.",
    removedToast: (name: string) => `${name} is removed.`,

    installedErrorTitle: "Couldn't load your add-ons",
    installedErrorText: "palaia didn't answer with the list of installed add-ons.",
    installedLoading: "Loading your add-ons…",
    noneInstalledTitle: "No add-ons installed",
    noneInstalledText:
      "Add-ons are tools every connected AI app can use, such as a browser that stays signed in to your websites.",
    browseButton: "Browse add-ons",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed === 1 ? "add-on" : "add-ons"} installed` +
      (updates > 0 ? ` · ${updates} ${updates === 1 ? "update" : "updates"} available` : ""),

    searchLabel: "Search add-ons",
    staleTitle: "Showing a saved copy",
    staleText: "palaia couldn't reach every source just now, so some add-ons may be out of date.",
    offerTitle: "What you find here",
    offerOfficial:
      "palaia's official add-ons, such as the Browser, and the tools you added here by hand.",
    offerIndex:
      "The add-ons of the reviewed list this server follows, and the tools you added here by hand.",
    addByHand:
      "To add another tool by hand, give its address to an AI app you allowed to manage palaia and ask it to add the tool to palaia's add-ons.",
    manageLink: "Choose which AI apps may manage palaia",
    learnMore: "Learn more",
    forAdmin: "For the server admin",
    loadErrorTitle: "Couldn't load add-ons",
    loadErrorText: "palaia didn't answer with the list of add-ons.",
    searchErrorTitle: "Couldn't search add-ons",
    loading: "Loading add-ons…",
    noMatchTitle: "No add-ons match",
    noMatchText: "Try a different search, or add the tool by hand as described above.",
  },
  de: {
    title: "Add-ons",
    description: "Installiere ein Werkzeug einmal, und jede verbundene KI-App kann es nutzen.",
    tabInstalled: "Installiert",
    tabBrowse: "Entdecken",

    kindRemote: "Verbindet sich über das Internet",
    kindContainer: "Läuft auf diesem Server",
    kindMcpb: "Wird in Claude Desktop installiert",
    kindSkill: "Skill für eine KI-App",
    kindPlugin: "Plugin für eine KI-App",
    byPublisher: (publisher: string) => ` · von ${publisher}`,
    reviewed: "Von palaia geprüft",
    unreviewed: "Ungeprüft",
    details: "Details",
    close: "Schließen",

    notReviewedTitle: "Nicht von palaia geprüft",
    addedByYou: "Du hast es selbst hinzugefügt.",
    notReviewedListed:
      "Es kommt aus der Add-on-Liste, der dieser Server folgt, und palaia hat es nicht geprüft. Sieh dir an, was es braucht, bevor du es installierst.",
    needsLabel: "Was es braucht",
    needsNothing: "Keine besonderen Zugriffe.",
    needsAccess: (permissions: string) => `Zugriff: ${permissions}`,
    runsVersion: "Läuft auf diesem Server, genau diese Version:",
    connectsTo: "Verbindet sich mit",
    lookingUpVersion: "Frage die aktuelle Version ab …",
    lookingUpAddress: "Prüfe, womit es sich verbinden würde …",
    cannotInstall: (reason: string) => `Kann nicht installiert werden: ${reason}`,
    planChanged:
      "Was dieses Add-on ausführen würde, hat sich geändert, seit du es geöffnet hast. Prüf die Angaben oben, gib Schlüssel neu ein und installiere dann noch einmal.",
    toolSets: "Erweitert: welche Tool-Sets es bekommen",
    install: "Add-on installieren",
    installing: "Installiere …",
    installedToast: (name: string) =>
      `${name} ist installiert. Deine KI-Apps können es jetzt nutzen.`,
    needsSignIn:
      "Eine Anmeldung beim Dienst. Du meldest dich direkt nach der Installation an, und alle, die ihn über palaia nutzen, handeln dort als du.",
    installedSignInToast: (name: string) => `${name} ist installiert. Melde dich an, um es zu nutzen.`,
    signedInBackToast: "Angemeldet. Seine Werkzeuge funktionieren jetzt.",
    handedOff:
      "Das richtest du in der KI-App selbst ein, nicht in palaia. Öffne die Seite der App, um es zu installieren.",
    goToApps: "Zu den KI-Apps",

    running: "Läuft",
    notRunning: "Läuft nicht",
    openScreen: "Bildschirm öffnen",
    update: "Aktualisieren",
    remove: "Entfernen",
    updateTitle: (name: string) => `${name} aktualisieren?`,
    updateConfirm: "Add-on aktualisieren",
    updateText: "Es startet mit dieser Version neu und behält seine gespeicherten Daten:",
    updateKeeps: (names: string) => `Es behält diese Einstellungen: ${names}.`,
    updateDrops: (names: string) =>
      `Diese Version braucht diese Einstellungen nicht mehr, palaia löscht sie: ${names}.`,
    updateAdds: (names: string) =>
      `Diese Version fragt nach neuen Einstellungen, die leer bleiben: ${names}.`,
    updateChanged: (names: string) =>
      `Diese Version speichert diese Einstellungen anders: ${names}. Entferne das Add-on und installiere es neu, um sie einzugeben.`,
    updatedToast: (name: string) => `${name} ist auf dem neuesten Stand.`,
    settings: "Einstellungen",
    settingsTitle: (name: string) => `Einstellungen von ${name}`,
    settingsSave: "Einstellungen speichern",
    settingsRestarts:
      "Es startet mit den neuen Einstellungen neu und behält seine gespeicherten Daten.",
    settingsReconnects: "palaia nutzt die neuen Einstellungen ab der nächsten Anfrage.",
    settingsSavedToast: (name: string) => `${name} nutzt jetzt die neuen Einstellungen.`,
    removeTitle: (name: string) => `${name} entfernen?`,
    removeConfirm: "Add-on entfernen",
    removeText:
      "Deine KI-Apps können seine Werkzeuge dann nicht mehr nutzen. Du kannst es später wieder installieren.",
    removedToast: (name: string) => `${name} ist entfernt.`,

    installedErrorTitle: "Deine Add-ons konnten nicht geladen werden",
    installedErrorText: "palaia hat die Liste der installierten Add-ons nicht geliefert.",
    installedLoading: "Lade deine Add-ons …",
    noneInstalledTitle: "Keine Add-ons installiert",
    noneInstalledText:
      "Add-ons sind Werkzeuge, die jede verbundene KI-App nutzen kann, etwa ein Browser, der bei deinen Websites angemeldet bleibt.",
    browseButton: "Add-ons entdecken",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed === 1 ? "Add-on" : "Add-ons"} installiert` +
      (updates > 0 ? ` · ${updates} ${updates === 1 ? "Update" : "Updates"} verfügbar` : ""),

    searchLabel: "Add-ons suchen",
    staleTitle: "Gespeicherte Kopie",
    staleText:
      "palaia hat gerade nicht jede Quelle erreicht, deshalb sind manche Add-ons vielleicht nicht aktuell.",
    offerTitle: "Was du hier findest",
    offerOfficial:
      "Die offiziellen Add-ons von palaia, etwa den Browser, und die Werkzeuge, die du hier von Hand hinzugefügt hast.",
    offerIndex:
      "Die Add-ons der geprüften Liste, der dieser Server folgt, und die Werkzeuge, die du hier von Hand hinzugefügt hast.",
    addByHand:
      "Um ein weiteres Werkzeug von Hand hinzuzufügen, gib seine Adresse einer KI-App, die palaia verwalten darf, und bitte sie, das Werkzeug zu den Add-ons von palaia hinzuzufügen.",
    manageLink: "Festlegen, welche KI-Apps palaia verwalten dürfen",
    learnMore: "Mehr erfahren",
    forAdmin: "Für die Server-Verwaltung",
    loadErrorTitle: "Add-ons konnten nicht geladen werden",
    loadErrorText: "palaia hat die Liste der Add-ons nicht geliefert.",
    searchErrorTitle: "Add-ons konnten nicht durchsucht werden",
    loading: "Lade Add-ons …",
    noMatchTitle: "Keine passenden Add-ons",
    noMatchText:
      "Versuch eine andere Suche, oder füg das Werkzeug wie oben beschrieben von Hand hinzu.",
  },
});
