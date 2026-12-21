/**
 * Add-ons (SPEC-304), in English, German, Spanish, French and Italian — see `lib/i18n.ts`. Reasons and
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
    kindContainer: "Installs on this server",
    installedPill: "Installed",
    installedHere: "Installed on this server",
    manage: "Manage",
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
    needsAccess: (permissions: string) => `Needs ${permissions}.`,
    /** Issue 1217: a permission in words; one palaia does not know keeps its name. */
    permissionName: (permission: string) =>
      ({ network: "internet access", filesystem: "write access to its own files" } as Record<string, string>)[
        permission
      ] ?? permission,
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
    routeLabel: "Route",
    routeDirect: "this server's own connection",
    routeProxy: "Proxy",
    routeTailscale: "Tailscale exit node",
    routeReachable: "reachable",
    routeStarting: "being checked",
    routeUnreachable: "unreachable",
    openScreen: "Open screen",
    update: "Update",
    remove: "Remove",
    updateTitle: (name: string) => `Update ${name}?`,
    updateConfirm: "Update add-on",
    updateIntro: (name: string, version: string) =>
      `${name} ${version} is ready. ${name} restarts briefly; everything it has saved stays.`,
    updateIntroNoVersion: (name: string) =>
      `A new version of ${name} is ready. ${name} restarts briefly; everything it has saved stays.`,
    updateKeepsAll: "Your settings stay as they are.",
    updateNewSettings:
      "This version brings new settings. You find them afterwards under Settings; until you change them, each new setting has its default value, or stays empty if it has none.",
    updateNeedsSettings: (names: string) => `Afterwards, set these under Settings: ${names}.`,
    updateDrops: (names: string) => `No longer needed, so palaia deletes: ${names}.`,
    updateChanged: (names: string) =>
      `This version stores ${names} differently. Remove the add-on and install it again to enter the values.`,
    updateNewSource: (now: string, before: string) =>
      `This version comes from another source: ${now} (until now: ${before}).`,
    technicalDetails: "Technical details",
    exactVersion: "Exact version:",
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
    catalogOnline: (date: string) =>
      `palaia's official add-ons are up to date: catalog of ${date}, loaded online and signature checked.`,
    catalogBundledCurrent: (date: string) =>
      `palaia's official add-ons are up to date: the catalog of ${date} that came with this palaia version is the newest.`,
    catalogFailedTitle: "Couldn't check for new add-on versions",
    catalogSaved: (date: string) =>
      `palaia couldn't load the current catalog of its official add-ons, so it shows the one it last loaded online, from ${date}. Newer versions may be missing until it loads again. Nothing is installed from a catalog palaia could not check.`,
    catalogBundled: (date: string) =>
      `palaia couldn't load the current catalog of its official add-ons, so it shows the one that came with this palaia version, from ${date}. Newer versions may be missing until it loads again. Nothing is installed from a catalog palaia could not check.`,
    catalogCheckAgain: "Check again",
    catalogHeldBackTitle: "Some add-ons need a newer palaia",
    catalogHeldBack: (ids: string) =>
      `These add-ons stay at the version that came with this palaia version, because their newer version needs a newer palaia: ${ids}.`,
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
    description: "Installiere ein Tool einmal, und jede verbundene KI-App kann es nutzen.",
    tabInstalled: "Installiert",
    tabBrowse: "Entdecken",

    kindRemote: "Verbindet sich über das Internet",
    kindContainer: "Wird auf diesem Server installiert",
    installedPill: "Installiert",
    installedHere: "Auf diesem Server installiert",
    manage: "Verwalten",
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
    needsAccess: (permissions: string) => `Braucht ${permissions}.`,
    /** Issue 1217: a permission in words; one palaia does not know keeps its name. */
    permissionName: (permission: string) =>
      ({ network: "Internetzugang", filesystem: "Schreibzugriff auf eigene Dateien" } as Record<string, string>)[
        permission
      ] ?? permission,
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
    signedInBackToast: "Angemeldet. Seine Tools funktionieren jetzt.",
    handedOff:
      "Das richtest du in der KI-App selbst ein, nicht in palaia. Öffne die Seite der App, um es zu installieren.",
    goToApps: "Zu den KI-Apps",

    running: "Läuft",
    notRunning: "Läuft nicht",
    routeLabel: "Weg ins Internet",
    routeDirect: "die eigene Verbindung dieses Servers",
    routeProxy: "Proxy",
    routeTailscale: "Tailscale-Exit-Node",
    routeReachable: "erreichbar",
    routeStarting: "wird geprüft",
    routeUnreachable: "nicht erreichbar",
    openScreen: "Bildschirm öffnen",
    update: "Aktualisieren",
    remove: "Entfernen",
    updateTitle: (name: string) => `${name} aktualisieren?`,
    updateConfirm: "Add-on aktualisieren",
    updateIntro: (name: string, version: string) =>
      `${name} ${version} ist da. ${name} startet dafür kurz neu; alles, was es gespeichert hat, bleibt erhalten.`,
    updateIntroNoVersion: (name: string) =>
      `Eine neue Version von ${name} ist da. ${name} startet dafür kurz neu; alles, was es gespeichert hat, bleibt erhalten.`,
    updateKeepsAll: "Deine Einstellungen bleiben, wie sie sind.",
    updateNewSettings:
      "Diese Version bringt neue Einstellungen mit. Du findest sie danach unter „Einstellungen“; bis du etwas änderst, gilt für jede neue Einstellung ihre Voreinstellung, oder sie bleibt leer, wenn sie keine hat.",
    updateNeedsSettings: (names: string) => `Lege danach unter „Einstellungen“ noch fest: ${names}.`,
    updateDrops: (names: string) => `Nicht mehr gebraucht, darum löscht palaia: ${names}.`,
    updateChanged: (names: string) =>
      `Diese Version speichert ${names} anders. Entferne das Add-on und installiere es neu, um die Werte einzugeben.`,
    updateNewSource: (now: string, before: string) =>
      `Diese Version kommt aus einer anderen Quelle: ${now} (bisher: ${before}).`,
    technicalDetails: "Technische Details",
    exactVersion: "Genaue Version:",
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
      "Deine KI-Apps können seine Tools dann nicht mehr nutzen. Du kannst es später wieder installieren.",
    removedToast: (name: string) => `${name} ist entfernt.`,

    installedErrorTitle: "Deine Add-ons konnten nicht geladen werden",
    installedErrorText: "palaia hat die Liste der installierten Add-ons nicht geliefert.",
    installedLoading: "Lade deine Add-ons …",
    noneInstalledTitle: "Keine Add-ons installiert",
    noneInstalledText:
      "Add-ons sind Tools, die jede verbundene KI-App nutzen kann, etwa ein Browser, der bei deinen Websites angemeldet bleibt.",
    browseButton: "Add-ons entdecken",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed === 1 ? "Add-on" : "Add-ons"} installiert` +
      (updates > 0 ? ` · ${updates} ${updates === 1 ? "Update" : "Updates"} verfügbar` : ""),

    searchLabel: "Add-ons suchen",
    catalogOnline: (date: string) =>
      `Die offiziellen Add-ons von palaia sind aktuell: Katalog vom ${date}, online geladen, Signatur geprüft.`,
    catalogBundledCurrent: (date: string) =>
      `Die offiziellen Add-ons von palaia sind aktuell: Der Katalog vom ${date}, der mit dieser palaia-Version kam, ist der neueste.`,
    catalogFailedTitle: "Neue Versionen von Add-ons konnten nicht geprüft werden",
    catalogSaved: (date: string) =>
      `palaia konnte den aktuellen Katalog seiner offiziellen Add-ons nicht laden und zeigt den zuletzt online geladenen vom ${date}. Neuere Versionen können fehlen, bis er wieder lädt. Aus einem Katalog, den palaia nicht prüfen konnte, wird nichts installiert.`,
    catalogBundled: (date: string) =>
      `palaia konnte den aktuellen Katalog seiner offiziellen Add-ons nicht laden und zeigt den, der mit dieser palaia-Version kam, vom ${date}. Neuere Versionen können fehlen, bis er wieder lädt. Aus einem Katalog, den palaia nicht prüfen konnte, wird nichts installiert.`,
    catalogCheckAgain: "Erneut prüfen",
    catalogHeldBackTitle: "Manche Add-ons brauchen ein neueres palaia",
    catalogHeldBack: (ids: string) =>
      `Diese Add-ons bleiben bei der Version, die mit dieser palaia-Version kam, weil ihre neuere Version ein neueres palaia braucht: ${ids}.`,
    staleTitle: "Gespeicherte Kopie",
    staleText:
      "palaia hat gerade nicht jede Quelle erreicht, deshalb sind manche Add-ons vielleicht nicht aktuell.",
    offerTitle: "Was du hier findest",
    offerOfficial:
      "Die offiziellen Add-ons von palaia, etwa den Browser, und die Tools, die du hier von Hand hinzugefügt hast.",
    offerIndex:
      "Die Add-ons der geprüften Liste, der dieser Server folgt, und die Tools, die du hier von Hand hinzugefügt hast.",
    addByHand:
      "Um ein weiteres Tool von Hand hinzuzufügen, gib seine Adresse einer KI-App, die palaia verwalten darf, und bitte sie, das Tool zu den Add-ons von palaia hinzuzufügen.",
    manageLink: "Festlegen, welche KI-Apps palaia verwalten dürfen",
    learnMore: "Mehr erfahren",
    forAdmin: "Für die Server-Verwaltung",
    loadErrorTitle: "Add-ons konnten nicht geladen werden",
    loadErrorText: "palaia hat die Liste der Add-ons nicht geliefert.",
    searchErrorTitle: "Add-ons konnten nicht durchsucht werden",
    loading: "Lade Add-ons …",
    noMatchTitle: "Keine passenden Add-ons",
    noMatchText:
      "Versuch eine andere Suche, oder füg das Tool wie oben beschrieben von Hand hinzu.",
  },
  es: {
    title: "Complementos",
    description: "Instala una herramienta una vez y todas las apps de IA conectadas podrán usarla.",
    tabInstalled: "Instalados",
    tabBrowse: "Explorar",

    kindRemote: "Se conecta por internet",
    kindContainer: "Se instala en este servidor",
    installedPill: "Instalado",
    installedHere: "Instalado en este servidor",
    manage: "Gestionar",
    kindMcpb: "Se instala en Claude Desktop",
    kindSkill: "Skill para una app de IA",
    kindPlugin: "Plugin para una app de IA",
    byPublisher: (publisher: string) => ` · de ${publisher}`,
    reviewed: "Revisado por palaia",
    unreviewed: "Sin revisar",
    details: "Detalles",
    close: "Cerrar",

    notReviewedTitle: "No revisado por palaia",
    addedByYou: "Lo añadiste tú mismo.",
    notReviewedListed:
      "Viene de la lista de complementos que sigue este servidor, y palaia no lo ha revisado. Comprueba lo que necesita antes de instalarlo.",
    needsLabel: "Lo que necesita",
    needsNothing: "Nada aparte de ejecutarse.",
    needsAccess: (permissions: string) => `Necesita ${permissions}.`,
    /** Issue 1217: a permission in words; one palaia does not know keeps its name. */
    permissionName: (permission: string) =>
      ({ network: "acceso a internet", filesystem: "escribir en sus propios archivos" } as Record<string, string>)[
        permission
      ] ?? permission,
    runsVersion: "Se ejecuta en este servidor, exactamente esta versión:",
    connectsTo: "Se conecta a",
    lookingUpVersion: "Consultando la versión actual…",
    lookingUpAddress: "Comprobando a dónde se conectaría…",
    cannotInstall: (reason: string) => `No se puede instalar: ${reason}`,
    planChanged:
      "Lo que ejecutaría este complemento ha cambiado desde que lo abriste. Revisa los detalles de arriba, vuelve a escribir las claves y luego instala de nuevo.",
    toolSets: "Avanzado: qué conjuntos de herramientas lo reciben",
    install: "Instalar complemento",
    installing: "Instalando…",
    installedToast: (name: string) => `${name} está instalado. Tus apps de IA ya pueden usarlo.`,
    needsSignIn:
      "Un inicio de sesión en el servicio. Inicias sesión justo después de instalar, y todos los que lo usen a través de palaia actúan allí como tú.",
    installedSignInToast: (name: string) => `${name} está instalado. Inicia sesión para usarlo.`,
    signedInBackToast: "Sesión iniciada. Sus herramientas ya funcionan.",
    handedOff:
      "Este se configura en la propia app de IA, no en palaia. Abre la página de la app para instalarlo.",
    goToApps: "Ir a las apps de IA",

    running: "En marcha",
    notRunning: "Detenido",
    routeLabel: "Ruta",
    routeDirect: "la conexión propia de este servidor",
    routeProxy: "Proxy",
    routeTailscale: "nodo de salida de Tailscale",
    routeReachable: "accesible",
    routeStarting: "comprobándose",
    routeUnreachable: "no accesible",
    openScreen: "Abrir pantalla",
    update: "Actualizar",
    remove: "Quitar",
    updateTitle: (name: string) => `¿Actualizar ${name}?`,
    updateConfirm: "Actualizar complemento",
    updateIntro: (name: string, version: string) =>
      `${name} ${version} está disponible. ${name} se reinicia un momento; todo lo que ha guardado se conserva.`,
    updateIntroNoVersion: (name: string) =>
      `Hay una versión nueva de ${name}. ${name} se reinicia un momento; todo lo que ha guardado se conserva.`,
    updateKeepsAll: "Tus ajustes se quedan como están.",
    updateNewSettings:
      "Esta versión trae ajustes nuevos. Los encontrarás después en Ajustes; hasta que los cambies, cada ajuste nuevo usa su valor predeterminado, o queda vacío si no tiene ninguno.",
    updateNeedsSettings: (names: string) => `Después, define en Ajustes: ${names}.`,
    updateDrops: (names: string) => `Ya no hace falta, así que palaia borra: ${names}.`,
    updateChanged: (names: string) =>
      `Esta versión guarda ${names} de otra forma. Quita el complemento e instálalo de nuevo para introducir los valores.`,
    updateNewSource: (now: string, before: string) =>
      `Esta versión viene de otra fuente: ${now} (hasta ahora: ${before}).`,
    technicalDetails: "Detalles técnicos",
    exactVersion: "Versión exacta:",
    updatedToast: (name: string) => `${name} está al día.`,
    settings: "Ajustes",
    settingsTitle: (name: string) => `Ajustes de ${name}`,
    settingsSave: "Guardar ajustes",
    settingsRestarts: "Se reinicia con los nuevos ajustes y conserva sus datos guardados.",
    settingsReconnects: "palaia usa los nuevos ajustes a partir de su próxima solicitud.",
    settingsSavedToast: (name: string) => `${name} usa sus nuevos ajustes.`,
    removeTitle: (name: string) => `¿Quitar ${name}?`,
    removeConfirm: "Quitar complemento",
    removeText: "Tus apps de IA ya no podrán usar sus herramientas. Puedes volver a instalarlo más tarde.",
    removedToast: (name: string) => `${name} se ha quitado.`,

    installedErrorTitle: "No se pudieron cargar tus complementos",
    installedErrorText: "palaia no devolvió la lista de complementos instalados.",
    installedLoading: "Cargando tus complementos…",
    noneInstalledTitle: "No hay complementos instalados",
    noneInstalledText:
      "Los complementos son herramientas que puede usar cualquier app de IA conectada, por ejemplo un navegador que mantiene tu sesión iniciada en tus sitios web.",
    browseButton: "Explorar complementos",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed === 1 ? "complemento instalado" : "complementos instalados"}` +
      (updates > 0
        ? ` · ${updates} ${updates === 1 ? "actualización disponible" : "actualizaciones disponibles"}`
        : ""),

    searchLabel: "Buscar complementos",
    catalogOnline: (date: string) =>
      `Los complementos oficiales de palaia están al día: catálogo del ${date}, cargado en línea y con la firma comprobada.`,
    catalogBundledCurrent: (date: string) =>
      `Los complementos oficiales de palaia están al día: el catálogo del ${date} que vino con esta versión de palaia es el más reciente.`,
    catalogFailedTitle: "No se pudo comprobar si hay versiones nuevas de complementos",
    catalogSaved: (date: string) =>
      `palaia no pudo cargar el catálogo actual de sus complementos oficiales, así que muestra el último que cargó en línea, del ${date}. Pueden faltar versiones más nuevas hasta que vuelva a cargar. No se instala nada de un catálogo que palaia no pudo comprobar.`,
    catalogBundled: (date: string) =>
      `palaia no pudo cargar el catálogo actual de sus complementos oficiales, así que muestra el que vino con esta versión de palaia, del ${date}. Pueden faltar versiones más nuevas hasta que vuelva a cargar. No se instala nada de un catálogo que palaia no pudo comprobar.`,
    catalogCheckAgain: "Comprobar de nuevo",
    catalogHeldBackTitle: "Algunos complementos necesitan un palaia más nuevo",
    catalogHeldBack: (ids: string) =>
      `Estos complementos se quedan en la versión que vino con esta versión de palaia, porque su versión más nueva necesita un palaia más nuevo: ${ids}.`,
    staleTitle: "Mostrando una copia guardada",
    staleText: "palaia no pudo llegar a todas las fuentes ahora mismo, así que algunos complementos pueden estar desactualizados.",
    offerTitle: "Lo que encuentras aquí",
    offerOfficial:
      "Los complementos oficiales de palaia, como el navegador, y las herramientas que añadiste aquí a mano.",
    offerIndex:
      "Los complementos de la lista revisada que sigue este servidor y las herramientas que añadiste aquí a mano.",
    addByHand:
      "Para añadir otra herramienta a mano, dale su dirección a una app de IA a la que hayas permitido administrar palaia y pídele que la añada a los complementos de palaia.",
    manageLink: "Elegir qué apps de IA pueden administrar palaia",
    learnMore: "Saber más",
    forAdmin: "Para quien administra el servidor",
    loadErrorTitle: "No se pudieron cargar los complementos",
    loadErrorText: "palaia no devolvió la lista de complementos.",
    searchErrorTitle: "No se pudo buscar entre los complementos",
    loading: "Cargando complementos…",
    noMatchTitle: "Ningún complemento coincide",
    noMatchText: "Prueba con otra búsqueda o añade la herramienta a mano, como se describe arriba.",
  },
  fr: {
    title: "Modules",
    description: "Installe un outil une fois, et toutes les apps d'IA connectées peuvent l'utiliser.",
    tabInstalled: "Installés",
    tabBrowse: "Parcourir",

    kindRemote: "Se connecte via internet",
    kindContainer: "S'installe sur ce serveur",
    installedPill: "Installé",
    installedHere: "Installé sur ce serveur",
    manage: "Gérer",
    kindMcpb: "S'installe dans Claude Desktop",
    kindSkill: "Skill pour une app d'IA",
    kindPlugin: "Plugin pour une app d'IA",
    byPublisher: (publisher: string) => ` · par ${publisher}`,
    reviewed: "Vérifié par palaia",
    unreviewed: "Non vérifié",
    details: "Détails",
    close: "Fermer",

    notReviewedTitle: "Non vérifié par palaia",
    addedByYou: "Tu l'as ajouté toi-même.",
    notReviewedListed:
      "Il vient de la liste de modules que suit ce serveur, et palaia ne l'a pas vérifié. Regarde ce dont il a besoin avant de l'installer.",
    needsLabel: "Ce dont il a besoin",
    needsNothing: "Rien de plus que de tourner.",
    needsAccess: (permissions: string) => `A besoin de ${permissions}.`,
    /** Issue 1217: a permission in words; one palaia does not know keeps its name. */
    permissionName: (permission: string) =>
      ({ network: "l'accès à internet", filesystem: "l'écriture dans ses propres fichiers" } as Record<string, string>)[
        permission
      ] ?? permission,
    runsVersion: "Tourne sur ce serveur, exactement cette version :",
    connectsTo: "Se connecte à",
    lookingUpVersion: "Recherche de la version actuelle…",
    lookingUpAddress: "Vérification de ce à quoi il se connecterait…",
    cannotInstall: (reason: string) => `Installation impossible : ${reason}`,
    planChanged:
      "Ce que ce module exécuterait a changé depuis que tu l'as ouvert. Vérifie les détails ci-dessus, ressaisis les clés éventuelles, puis installe à nouveau.",
    toolSets: "Avancé : quels jeux d'outils le reçoivent",
    install: "Installer le module",
    installing: "Installation…",
    installedToast: (name: string) => `${name} est installé. Tes apps d'IA peuvent l'utiliser maintenant.`,
    needsSignIn:
      "Une connexion au service. Tu te connectes juste après l'installation, et tous ceux qui l'utilisent via palaia y agissent comme toi.",
    installedSignInToast: (name: string) => `${name} est installé. Connecte-toi pour l'utiliser.`,
    signedInBackToast: "Connecté. Ses outils fonctionnent maintenant.",
    handedOff:
      "Celui-ci se configure dans l'app d'IA elle-même, pas dans palaia. Ouvre la page de l'app pour l'installer.",
    goToApps: "Aller aux apps d'IA",

    running: "En marche",
    notRunning: "À l'arrêt",
    routeLabel: "Itinéraire",
    routeDirect: "la connexion propre à ce serveur",
    routeProxy: "Proxy",
    routeTailscale: "nœud de sortie Tailscale",
    routeReachable: "joignable",
    routeStarting: "en cours de vérification",
    routeUnreachable: "injoignable",
    openScreen: "Ouvrir l'écran",
    update: "Mettre à jour",
    remove: "Retirer",
    updateTitle: (name: string) => `Mettre à jour ${name} ?`,
    updateConfirm: "Mettre à jour le module",
    updateIntro: (name: string, version: string) =>
      `${name} ${version} est disponible. ${name} redémarre un instant ; tout ce qu'il a enregistré est conservé.`,
    updateIntroNoVersion: (name: string) =>
      `Une nouvelle version de ${name} est disponible. ${name} redémarre un instant ; tout ce qu'il a enregistré est conservé.`,
    updateKeepsAll: "Tes réglages restent tels quels.",
    updateNewSettings:
      "Cette version apporte de nouveaux réglages. Tu les trouveras ensuite dans Réglages ; tant que tu ne les changes pas, chaque nouveau réglage prend sa valeur par défaut, ou reste vide s'il n'en a pas.",
    updateNeedsSettings: (names: string) => `Ensuite, définis dans Réglages : ${names}.`,
    updateDrops: (names: string) => `Plus nécessaire, donc palaia supprime : ${names}.`,
    updateChanged: (names: string) =>
      `Cette version enregistre ${names} autrement. Retire le module et réinstalle-le pour saisir les valeurs.`,
    updateNewSource: (now: string, before: string) =>
      `Cette version vient d'une autre source : ${now} (jusqu'ici : ${before}).`,
    technicalDetails: "Détails techniques",
    exactVersion: "Version exacte :",
    updatedToast: (name: string) => `${name} est à jour.`,
    settings: "Réglages",
    settingsTitle: (name: string) => `Réglages de ${name}`,
    settingsSave: "Enregistrer les réglages",
    settingsRestarts: "Il redémarre avec les nouveaux réglages et garde ses données enregistrées.",
    settingsReconnects: "palaia utilise les nouveaux réglages dès sa prochaine requête.",
    settingsSavedToast: (name: string) => `${name} utilise ses nouveaux réglages.`,
    removeTitle: (name: string) => `Retirer ${name} ?`,
    removeConfirm: "Retirer le module",
    removeText: "Tes apps d'IA ne pourront plus utiliser ses outils. Tu pourras le réinstaller plus tard.",
    removedToast: (name: string) => `${name} est retiré.`,

    installedErrorTitle: "Impossible de charger tes modules",
    installedErrorText: "palaia n'a pas renvoyé la liste des modules installés.",
    installedLoading: "Chargement de tes modules…",
    noneInstalledTitle: "Aucun module installé",
    noneInstalledText:
      "Les modules sont des outils que toute app d'IA connectée peut utiliser, par exemple un navigateur qui reste connecté à tes sites web.",
    browseButton: "Parcourir les modules",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed <= 1 ? "module installé" : "modules installés"}` +
      (updates > 0
        ? ` · ${updates} ${updates <= 1 ? "mise à jour disponible" : "mises à jour disponibles"}`
        : ""),

    searchLabel: "Rechercher des modules",
    catalogOnline: (date: string) =>
      `Les modules officiels de palaia sont à jour : catalogue du ${date}, chargé en ligne, signature vérifiée.`,
    catalogBundledCurrent: (date: string) =>
      `Les modules officiels de palaia sont à jour : le catalogue du ${date} livré avec cette version de palaia est le plus récent.`,
    catalogFailedTitle: "Impossible de vérifier les nouvelles versions des modules",
    catalogSaved: (date: string) =>
      `palaia n'a pas pu charger le catalogue actuel de ses modules officiels ; il affiche le dernier chargé en ligne, du ${date}. Des versions plus récentes peuvent manquer jusqu'au prochain chargement réussi. Rien n'est installé depuis un catalogue que palaia n'a pas pu vérifier.`,
    catalogBundled: (date: string) =>
      `palaia n'a pas pu charger le catalogue actuel de ses modules officiels ; il affiche celui livré avec cette version de palaia, du ${date}. Des versions plus récentes peuvent manquer jusqu'au prochain chargement réussi. Rien n'est installé depuis un catalogue que palaia n'a pas pu vérifier.`,
    catalogCheckAgain: "Vérifier à nouveau",
    catalogHeldBackTitle: "Certains modules demandent un palaia plus récent",
    catalogHeldBack: (ids: string) =>
      `Ces modules restent à la version livrée avec cette version de palaia, car leur version plus récente demande un palaia plus récent : ${ids}.`,
    staleTitle: "Affichage d'une copie enregistrée",
    staleText: "palaia n'a pas pu joindre toutes les sources à l'instant, donc certains modules peuvent ne pas être à jour.",
    offerTitle: "Ce que tu trouves ici",
    offerOfficial:
      "Les modules officiels de palaia, comme le navigateur, et les outils que tu as ajoutés ici à la main.",
    offerIndex:
      "Les modules de la liste vérifiée que suit ce serveur, et les outils que tu as ajoutés ici à la main.",
    addByHand:
      "Pour ajouter un autre outil à la main, donne son adresse à une app d'IA que tu as autorisée à gérer palaia et demande-lui de l'ajouter aux modules de palaia.",
    manageLink: "Choisir quelles apps d'IA peuvent gérer palaia",
    learnMore: "En savoir plus",
    forAdmin: "Pour l'administrateur du serveur",
    loadErrorTitle: "Impossible de charger les modules",
    loadErrorText: "palaia n'a pas renvoyé la liste des modules.",
    searchErrorTitle: "Impossible de rechercher des modules",
    loading: "Chargement des modules…",
    noMatchTitle: "Aucun module ne correspond",
    noMatchText: "Essaie une autre recherche, ou ajoute l'outil à la main comme décrit ci-dessus.",
  },
  it: {
    title: "Componenti aggiuntivi",
    description: "Installa uno strumento una volta e ogni app di AI collegata potrà usarlo.",
    tabInstalled: "Installati",
    tabBrowse: "Sfoglia",

    kindRemote: "Si collega tramite internet",
    kindContainer: "Si installa su questo server",
    installedPill: "Installato",
    installedHere: "Installato su questo server",
    manage: "Gestisci",
    kindMcpb: "Si installa in Claude Desktop",
    kindSkill: "Skill per un'app di AI",
    kindPlugin: "Plugin per un'app di AI",
    byPublisher: (publisher: string) => ` · di ${publisher}`,
    reviewed: "Verificato da palaia",
    unreviewed: "Non verificato",
    details: "Dettagli",
    close: "Chiudi",

    notReviewedTitle: "Non verificato da palaia",
    addedByYou: "L'hai aggiunto tu stesso.",
    notReviewedListed:
      "Viene dall'elenco di componenti aggiuntivi che questo server segue, e palaia non lo ha verificato. Controlla di cosa ha bisogno prima di installarlo.",
    needsLabel: "Di cosa ha bisogno",
    needsNothing: "Nient'altro che essere eseguito.",
    needsAccess: (permissions: string) => `Richiede ${permissions}.`,
    /** Issue 1217: a permission in words; one palaia does not know keeps its name. */
    permissionName: (permission: string) =>
      ({ network: "l'accesso a internet", filesystem: "la scrittura nei propri file" } as Record<string, string>)[
        permission
      ] ?? permission,
    runsVersion: "Gira su questo server, esattamente questa versione:",
    connectsTo: "Si collega a",
    lookingUpVersion: "Cerco la versione attuale…",
    lookingUpAddress: "Controllo a cosa si collegherebbe…",
    cannotInstall: (reason: string) => `Impossibile installarlo: ${reason}`,
    planChanged:
      "Ciò che questo componente aggiuntivo eseguirebbe è cambiato da quando l'hai aperto. Controlla i dettagli qui sopra, inserisci di nuovo le eventuali chiavi, poi installa di nuovo.",
    toolSets: "Avanzato: quali set di strumenti lo ricevono",
    install: "Installa il componente aggiuntivo",
    installing: "Installazione…",
    installedToast: (name: string) => `${name} è installato. Le tue app di AI possono usarlo subito.`,
    needsSignIn:
      "Un accesso al servizio. Accedi subito dopo l'installazione, e chiunque lo usi tramite palaia agisce lì come te.",
    installedSignInToast: (name: string) => `${name} è installato. Accedi per usarlo.`,
    signedInBackToast: "Accesso effettuato. I suoi strumenti ora funzionano.",
    handedOff:
      "Questo si configura nell'app di AI stessa, non in palaia. Apri la pagina dell'app per installarlo.",
    goToApps: "Vai alle app di AI",

    running: "In esecuzione",
    notRunning: "Non in esecuzione",
    routeLabel: "Percorso",
    routeDirect: "la connessione propria di questo server",
    routeProxy: "Proxy",
    routeTailscale: "nodo di uscita Tailscale",
    routeReachable: "raggiungibile",
    routeStarting: "in verifica",
    routeUnreachable: "non raggiungibile",
    openScreen: "Apri la schermata",
    update: "Aggiorna",
    remove: "Rimuovi",
    updateTitle: (name: string) => `Aggiornare ${name}?`,
    updateConfirm: "Aggiorna il componente aggiuntivo",
    updateIntro: (name: string, version: string) =>
      `${name} ${version} è disponibile. ${name} si riavvia per un momento; tutto ciò che ha salvato resta.`,
    updateIntroNoVersion: (name: string) =>
      `È disponibile una nuova versione di ${name}. ${name} si riavvia per un momento; tutto ciò che ha salvato resta.`,
    updateKeepsAll: "Le tue impostazioni restano come sono.",
    updateNewSettings:
      "Questa versione porta nuove impostazioni. Le trovi poi in Impostazioni; finché non le cambi, ogni nuova impostazione usa il suo valore predefinito, o resta vuota se non ne ha.",
    updateNeedsSettings: (names: string) => `Poi imposta in Impostazioni: ${names}.`,
    updateDrops: (names: string) => `Non serve più, quindi palaia elimina: ${names}.`,
    updateChanged: (names: string) =>
      `Questa versione salva ${names} in modo diverso. Rimuovi il componente aggiuntivo e installalo di nuovo per inserire i valori.`,
    updateNewSource: (now: string, before: string) =>
      `Questa versione arriva da un'altra fonte: ${now} (finora: ${before}).`,
    technicalDetails: "Dettagli tecnici",
    exactVersion: "Versione esatta:",
    updatedToast: (name: string) => `${name} è aggiornato.`,
    settings: "Impostazioni",
    settingsTitle: (name: string) => `Impostazioni di ${name}`,
    settingsSave: "Salva impostazioni",
    settingsRestarts: "Si riavvia con le nuove impostazioni e mantiene i dati salvati.",
    settingsReconnects: "palaia usa le nuove impostazioni dalla prossima richiesta.",
    settingsSavedToast: (name: string) => `${name} usa le nuove impostazioni.`,
    removeTitle: (name: string) => `Rimuovere ${name}?`,
    removeConfirm: "Rimuovi il componente aggiuntivo",
    removeText: "Le tue app di AI non potranno più usare i suoi strumenti. Potrai reinstallarlo più tardi.",
    removedToast: (name: string) => `${name} è rimosso.`,

    installedErrorTitle: "Impossibile caricare i tuoi componenti aggiuntivi",
    installedErrorText: "palaia non ha restituito l'elenco dei componenti aggiuntivi installati.",
    installedLoading: "Caricamento dei tuoi componenti aggiuntivi…",
    noneInstalledTitle: "Nessun componente aggiuntivo installato",
    noneInstalledText:
      "I componenti aggiuntivi sono strumenti che ogni app di AI collegata può usare, ad esempio un browser che resta connesso ai tuoi siti web.",
    browseButton: "Sfoglia i componenti aggiuntivi",
    installedSummary: (installed: number, updates: number) =>
      `${installed} ${installed === 1 ? "componente aggiuntivo installato" : "componenti aggiuntivi installati"}` +
      (updates > 0
        ? ` · ${updates} ${updates === 1 ? "aggiornamento disponibile" : "aggiornamenti disponibili"}`
        : ""),

    searchLabel: "Cerca componenti aggiuntivi",
    catalogOnline: (date: string) =>
      `I componenti aggiuntivi ufficiali di palaia sono aggiornati: catalogo del ${date}, caricato online e con la firma verificata.`,
    catalogBundledCurrent: (date: string) =>
      `I componenti aggiuntivi ufficiali di palaia sono aggiornati: il catalogo del ${date} arrivato con questa versione di palaia è il più recente.`,
    catalogFailedTitle: "Impossibile verificare le nuove versioni dei componenti",
    catalogSaved: (date: string) =>
      `palaia non è riuscito a caricare il catalogo attuale dei suoi componenti aggiuntivi ufficiali, quindi mostra l'ultimo caricato online, del ${date}. Le versioni più recenti possono mancare finché non si carica di nuovo. Da un catalogo che palaia non ha potuto verificare non si installa nulla.`,
    catalogBundled: (date: string) =>
      `palaia non è riuscito a caricare il catalogo attuale dei suoi componenti aggiuntivi ufficiali, quindi mostra quello arrivato con questa versione di palaia, del ${date}. Le versioni più recenti possono mancare finché non si carica di nuovo. Da un catalogo che palaia non ha potuto verificare non si installa nulla.`,
    catalogCheckAgain: "Verifica di nuovo",
    catalogHeldBackTitle: "Alcuni componenti richiedono un palaia più recente",
    catalogHeldBack: (ids: string) =>
      `Questi componenti restano alla versione arrivata con questa versione di palaia, perché la loro versione più recente richiede un palaia più recente: ${ids}.`,
    staleTitle: "Mostro una copia salvata",
    staleText: "palaia non è riuscita a raggiungere tutte le fonti proprio ora, quindi alcuni componenti aggiuntivi potrebbero non essere aggiornati.",
    offerTitle: "Cosa trovi qui",
    offerOfficial:
      "I componenti aggiuntivi ufficiali di palaia, come il browser, e gli strumenti che hai aggiunto qui a mano.",
    offerIndex:
      "I componenti aggiuntivi dell'elenco verificato che questo server segue, e gli strumenti che hai aggiunto qui a mano.",
    addByHand:
      "Per aggiungere a mano un altro strumento, dai il suo indirizzo a un'app di AI a cui hai permesso di gestire palaia e chiedile di aggiungerlo ai componenti aggiuntivi di palaia.",
    manageLink: "Scegli quali app di AI possono gestire palaia",
    learnMore: "Scopri di più",
    forAdmin: "Per chi amministra il server",
    loadErrorTitle: "Impossibile caricare i componenti aggiuntivi",
    loadErrorText: "palaia non ha restituito l'elenco dei componenti aggiuntivi.",
    searchErrorTitle: "Impossibile cercare tra i componenti aggiuntivi",
    loading: "Caricamento dei componenti aggiuntivi…",
    noMatchTitle: "Nessun componente aggiuntivo corrisponde",
    noMatchText: "Prova un'altra ricerca, oppure aggiungi lo strumento a mano come descritto sopra.",
  },
});
