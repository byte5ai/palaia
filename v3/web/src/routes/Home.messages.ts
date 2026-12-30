/**
 * Overview (`Home.tsx`) in every language — see `lib/i18n.ts`. What the hub
 * sends (an error's detail, a start-up problem, a component's status word)
 * stays as it comes.
 */
import { fullStop } from "../lib/format";
import { defineMessages } from "../lib/i18n";

export const homeMessages = defineMessages("home", {
  en: {
    pageTitle: "Overview",
    loading: "Loading…",
    loadingOverview: "Loading your overview…",

    openCredentials: "Open Credentials",
    openBackups: "Open Backups",
    open: "Open",

    backupSignIn: "Turn on dashboard sign-in to download backups.",
    backupDownload: "Download a copy of your memories and settings.",
    backupNone: "No backup written yet.",
    backupNoAuto: "No automatic backups. Download one any time.",
    backupFailed: (ago: string) => `Last automatic backup failed ${ago}.`,
    backupLast: (ago: string) => `Last backup ${ago}.`,

    unreachableTitle: "Can't reach palaia",
    unreachableText:
      "Check that palaia is still running and that you opened the address shown at install. This page reconnects by itself.",
    loadErrorTitle: "Couldn't load your memories",
    loadErrorText: (detail: string) => `palaia answered with an error. ${detail}`,
    tryAgain: "Try again",
    connecting: "Connecting to palaia…",
    finishTitle: "Finish setting up palaia",
    finishText: "Create a memory so your AI apps have somewhere to save.",
    continueSetup: "Continue setup",
    attentionTitle: "palaia needs attention",
    attentionText: "Part of palaia reports a problem. Restarting palaia often fixes it.",
    running: "palaia is running",
    connectText: "Connect an AI app so it can start saving to your memories.",
    connectApp: "Connect an AI app",

    memoriesAndNotes: (memories: number, notes: number) =>
      `${memories} ${memories === 1 ? "memory" : "memories"} · ${notes} ${notes === 1 ? "note" : "notes"}`,
    appsConnected: (n: number) => `${n} ${n === 1 ? "AI app" : "AI apps"} connected`,
    appConnected: "AI app connected",
    noAppYet: "No AI app connected yet",
    notesToFile: (n: number) => `${n} ${n === 1 ? "note" : "notes"} to file`,
    toFile: (n: number) => `${n} to file`,
    toFileTitle: "Captured notes waiting to be sorted",
    indexTitle: (notes: number) =>
      `Your ${notes} ${notes === 1 ? "note" : "notes"} can be found by their words now. The search index adds finding them by meaning. It is still being built.`,
    indexPill: (percent: number) => `Search works · search index ${percent}% built`,
    details: "Details",
    notesCount: (n: number) => `${n} ${n === 1 ? "note" : "notes"}`,

    startUpProblem: "palaia found this while starting",

    agentsFailingTitle: (names: string[]) =>
      names.length === 1 ? `The agent ${names[0]} keeps failing` : `${names.length} agents keep failing`,
    agentsFailingText: (names: string, n: number) =>
      `The last three runs of ${names} all failed. Under Agents, Runs shows what went wrong. This note goes away once ${n === 1 ? "a run succeeds" : "each of them has run successfully"}.`,
    memoryFree: (free: string, total: string) => `${free} of ${total} RAM free`,
    memoryLowTitle: "The server has hardly any free memory",
    memoryLowText: (free: string, total: string) =>
      `${free} of ${total} are free. If nothing is left, programs on the server stop. Remove add-ons you don't need, or give the server more memory.`,
    memoryLowOpen: "Open add-ons",
    diskFree: (free: string, total: string) => `${free} of ${total} disk space free`,
    diskLowTitle: "The server has hardly any free disk space",
    diskLowText: (free: string, total: string) =>
      `${free} of ${total} are free. If nothing is left, palaia can't save notes or install updates. Delete files on the server that you don't need, or give it a larger disk.`,
    agentsFailingOpen: "Open agents",

    addonUpdatesTitle: (n: number) =>
      n === 1 ? "An update for an add-on is ready" : `Updates for ${n} add-ons are ready`,
    addonUpdatesText: (names: string) => `New version available: ${names}. You update it under Add-ons.`,
    addonUpdatesOpen: "Open add-ons",
    tidyTitle: "palaia does not tidy up your memory yet",
    tidyText:
      "Filing new notes, merging duplicates and marking outdated ones needs an AI model. Best is an AI tool you already pay for: Claude, ChatGPT (Codex), Google (Antigravity) or Grok, signed in on your palaia server. An API key works too.",
    tidySetUp: "Set up",
    tidyDecline: "Don't tidy up",
    whenTitle: "Choose when palaia tidies up",
    whenText: (names: string) =>
      `Nobody has chosen yet whether and when palaia tidies up ${names}. Until then, everything there stays as it is.`,
    whenOpen: "Choose",
    brokenTitle: "palaia can't tidy up right now",
    brokenSignedOut: (tool: string) => `${tool} is signed out on the palaia server, so new notes stay in the inbox.`,
    brokenMissing: (tool: string) => `${tool} is no longer installed on the palaia server, so new notes stay in the inbox.`,
    brokenUnusable: (tool: string) => `palaia can't run ${tool} safely on this server, so new notes stay in the inbox.`,
    brokenLimit: "The API key reached its monthly limit, so new notes stay in the inbox until next month or until you raise it.",
    brokenFix: "Fix",
    movedTitle: "Sign in to your AI tools again",
    movedOpen: "Open AI tools",
    dismiss: "Dismiss",
    dismissFailed: "Couldn't hide that notice. Try again.",
    movedText: (fromUser: string, tools: string) =>
      `Since this server was secured, palaia runs the AI tools as its own user, no longer as ${fromUser}. Their sign-ins stayed with ${fromUser}. Check ${tools} under Settings › AI tools, and install or sign in again where it asks.`,

    celebrationTitle: (duration: string) => `First note saved — setup took ${duration}.`,
    celebrationText:
      "Measured from install to an AI app's first saved note. The time stays on this server.",

    cardMemories: "Memories",
    openMemories: "Open Memories",
    cardApps: "AI apps",
    connectedWord: "Connected",
    nConnected: (n: number) => `${n} connected`,
    noAppConnected: "No AI app connected yet.",
    appsFailed: "Couldn't load your AI apps",
    appsThatSignIn: "Apps that sign in",
    withAccount: "Connected with your palaia account",
    lastRequest: (ago: string) => `Last request ${ago}`,
    waitingFirstUse: "Waiting for first use",
    openApps: "Open AI apps",
    cardBackup: "Backup",
    backedUp: "Backed up",
    failed: "Failed",
    needsSignIn: "Needs sign-in",

    activity: "Activity",
    live: "Live",
    liveTitle: "New and changed notes appear here as they happen",
    noActivity: "No activity yet. New and changed notes appear here.",
    recentActivity: "Recent activity",
  },
  de: {
    pageTitle: "Übersicht",
    loading: "Lädt …",
    loadingOverview: "Deine Übersicht wird geladen …",

    openCredentials: "Zugangsdaten öffnen",
    openBackups: "Backups öffnen",
    open: "Öffnen",

    backupSignIn: "Schalte die Dashboard-Anmeldung ein, um Backups herunterzuladen.",
    backupDownload: "Lade eine Kopie deiner Gedächtnisse und Einstellungen herunter.",
    backupNone: "Noch kein Backup geschrieben.",
    backupNoAuto: "Keine automatischen Backups. Du kannst jederzeit eines herunterladen.",
    backupFailed: (ago: string) => `Das letzte automatische Backup ist fehlgeschlagen (${ago}).`,
    backupLast: (ago: string) => fullStop(`Letztes Backup: ${ago}`),

    unreachableTitle: "palaia ist nicht erreichbar",
    unreachableText:
      "Prüfe, ob palaia noch läuft und ob du die bei der Installation angezeigte Adresse geöffnet hast. Diese Seite verbindet sich von selbst neu.",
    loadErrorTitle: "Deine Gedächtnisse konnten nicht geladen werden",
    loadErrorText: (detail: string) => `palaia hat mit einem Fehler geantwortet. ${detail}`,
    tryAgain: "Noch einmal versuchen",
    connecting: "Verbindung zu palaia wird hergestellt …",
    finishTitle: "Richte palaia fertig ein",
    finishText: "Lege ein Gedächtnis an, damit deine KI-Apps einen Ort zum Speichern haben.",
    continueSetup: "Einrichtung fortsetzen",
    attentionTitle: "palaia braucht Aufmerksamkeit",
    attentionText:
      "Ein Teil von palaia meldet ein Problem. Ein Neustart von palaia behebt es oft.",
    running: "palaia läuft",
    connectText: "Verbinde eine KI-App, damit sie in deinen Gedächtnissen speichern kann.",
    connectApp: "KI-App verbinden",

    memoriesAndNotes: (memories: number, notes: number) =>
      `${memories} ${memories === 1 ? "Gedächtnis" : "Gedächtnisse"} · ${notes} ${notes === 1 ? "Notiz" : "Notizen"}`,
    appsConnected: (n: number) => `${n} ${n === 1 ? "KI-App" : "KI-Apps"} verbunden`,
    appConnected: "KI-App verbunden",
    noAppYet: "Noch keine KI-App verbunden",
    notesToFile: (n: number) => `${n} ${n === 1 ? "Notiz" : "Notizen"} zum Einsortieren`,
    toFile: (n: number) => `${n} zum Einsortieren`,
    toFileTitle: "Erfasste Notizen, die noch sortiert werden müssen",
    indexTitle: (notes: number) =>
      notes === 1
        ? "Deine Notiz ist jetzt über ihre Wörter auffindbar. Der Suchindex macht sie zusätzlich über ihre Bedeutung auffindbar. Er wird noch aufgebaut."
        : `Deine ${notes} Notizen sind jetzt über ihre Wörter auffindbar. Der Suchindex macht sie zusätzlich über ihre Bedeutung auffindbar. Er wird noch aufgebaut.`,
    indexPill: (percent: number) => `Suche funktioniert · Suchindex zu ${percent} % aufgebaut`,
    details: "Details",
    notesCount: (n: number) => `${n} ${n === 1 ? "Notiz" : "Notizen"}`,

    startUpProblem: "palaia hat beim Start Folgendes gefunden",

    agentsFailingTitle: (names: string[]) =>
      names.length === 1 ? `Der Agent ${names[0]} schlägt immer wieder fehl` : `${names.length} Agenten schlagen immer wieder fehl`,
    agentsFailingText: (names: string, n: number) =>
      `Die letzten drei Läufe von ${names} sind alle fehlgeschlagen. Woran es lag, steht auf der Seite Agenten unter Läufe. Dieser Hinweis verschwindet, sobald ${n === 1 ? "ein Lauf gelingt" : "jeder von ihnen erfolgreich gelaufen ist"}.`,
    memoryFree: (free: string, total: string) => `${free} von ${total} Speicher frei`,
    memoryLowTitle: "Der Server hat kaum noch freien Speicher",
    memoryLowText: (free: string, total: string) =>
      `${free} von ${total} sind frei. Ist nichts mehr frei, werden Programme auf dem Server beendet. Entferne Add-ons, die du nicht brauchst, oder gib dem Server mehr Speicher.`,
    memoryLowOpen: "Add-ons öffnen",
    diskFree: (free: string, total: string) => `${free} von ${total} Festplatte frei`,
    diskLowTitle: "Auf der Festplatte des Servers ist kaum noch Platz",
    diskLowText: (free: string, total: string) =>
      `${free} von ${total} sind frei. Ist nichts mehr frei, kann palaia keine Notizen speichern und keine Updates installieren. Lösche auf dem Server Dateien, die du nicht brauchst, oder gib ihm eine größere Festplatte.`,
    agentsFailingOpen: "Agenten öffnen",

    addonUpdatesTitle: (n: number) =>
      n === 1 ? "Ein Update für ein Add-on ist da" : `Updates für ${n} Add-ons sind da`,
    addonUpdatesText: (names: string) => `Neue Version verfügbar: ${names}. Du aktualisierst unter Add-ons.`,
    addonUpdatesOpen: "Add-ons öffnen",
    tidyTitle: "palaia räumt dein Gedächtnis noch nicht auf",
    tidyText:
      "Neue Notizen einsortieren, Doppeltes zusammenführen und Veraltetes markieren braucht ein KI-Modell. Am besten ein KI-Werkzeug, für das du schon bezahlst: Claude, ChatGPT (Codex), Google (Antigravity) oder Grok, angemeldet auf deinem palaia-Server. Ein API-Schlüssel geht auch.",
    tidySetUp: "Einrichten",
    tidyDecline: "Nicht aufräumen",
    whenTitle: "Lege fest, wann palaia aufräumt",
    whenText: (names: string) =>
      `Für ${names} hat noch niemand gewählt, ob und wann palaia aufräumt. Bis dahin bleibt dort alles, wie es ist.`,
    whenOpen: "Festlegen",
    brokenTitle: "palaia kann gerade nicht aufräumen",
    brokenSignedOut: (tool: string) => `${tool} ist auf dem palaia-Server abgemeldet, darum bleiben neue Notizen im Eingang liegen.`,
    brokenMissing: (tool: string) => `${tool} ist auf dem palaia-Server nicht mehr installiert, darum bleiben neue Notizen im Eingang liegen.`,
    brokenUnusable: (tool: string) => `palaia kann ${tool} auf diesem Server nicht sicher ausführen, darum bleiben neue Notizen im Eingang liegen.`,
    brokenLimit: "Der API-Schlüssel hat sein Monatslimit erreicht, darum bleiben neue Notizen im Eingang liegen, bis der nächste Monat beginnt oder du das Limit erhöhst.",
    brokenFix: "Beheben",
    movedTitle: "Melde dich erneut bei deinen KI-Werkzeugen an",
    movedOpen: "KI-Werkzeuge öffnen",
    dismiss: "Ausblenden",
    dismissFailed: "Der Hinweis ließ sich nicht ausblenden. Versuch es noch einmal.",
    movedText: (fromUser: string, tools: string) =>
      `Seit dieser Server abgesichert ist, startet palaia die KI-Werkzeuge als eigenen Benutzer, nicht mehr als ${fromUser}. Ihre Anmeldungen sind bei ${fromUser} geblieben. Prüfe ${tools} unter Einstellungen › KI-Werkzeuge und installiere sie oder melde dich erneut an, wo es verlangt wird.`,

    celebrationTitle: (duration: string) =>
      fullStop(`Erste Notiz gespeichert — die Einrichtung dauerte ${duration}`),
    celebrationText:
      "Gemessen von der Installation bis zur ersten gespeicherten Notiz einer KI-App. Die Zeit bleibt auf diesem Server.",

    cardMemories: "Gedächtnisse",
    openMemories: "Gedächtnisse öffnen",
    cardApps: "KI-Apps",
    connectedWord: "Verbunden",
    nConnected: (n: number) => `${n} verbunden`,
    noAppConnected: "Noch keine KI-App verbunden.",
    appsFailed: "Deine KI-Apps konnten nicht geladen werden",
    appsThatSignIn: "Apps mit Anmeldung",
    withAccount: "Mit deinem palaia-Konto verbunden",
    lastRequest: (ago: string) => `Letzte Anfrage ${ago}`,
    waitingFirstUse: "Wartet auf die erste Nutzung",
    openApps: "KI-Apps öffnen",
    cardBackup: "Backup",
    backedUp: "Gesichert",
    failed: "Fehlgeschlagen",
    needsSignIn: "Anmeldung nötig",

    activity: "Aktivität",
    live: "Live",
    liveTitle: "Neue und geänderte Notizen erscheinen hier, sobald sie passieren",
    noActivity: "Noch keine Aktivität. Neue und geänderte Notizen erscheinen hier.",
    recentActivity: "Letzte Aktivität",
  },
  es: {
    pageTitle: "Resumen",
    loading: "Cargando…",
    loadingOverview: "Cargando tu resumen…",

    openCredentials: "Abrir credenciales",
    openBackups: "Abrir copias de seguridad",
    open: "Abrir",

    backupSignIn: "Activa el inicio de sesión del panel para descargar copias de seguridad.",
    backupDownload: "Descarga una copia de tus memorias y ajustes.",
    backupNone: "Todavía no se ha creado ninguna copia de seguridad.",
    backupNoAuto: "No hay copias de seguridad automáticas. Puedes descargar una cuando quieras.",
    backupFailed: (ago: string) => `La última copia de seguridad automática falló ${ago}.`,
    backupLast: (ago: string) => `Última copia de seguridad: ${ago}.`,

    unreachableTitle: "No se puede llegar a palaia",
    unreachableText:
      "Comprueba que palaia sigue en marcha y que has abierto la dirección que se mostró al instalar. Esta página se reconecta sola.",
    loadErrorTitle: "No se pudieron cargar tus memorias",
    loadErrorText: (detail: string) => `palaia respondió con un error. ${detail}`,
    tryAgain: "Volver a intentarlo",
    connecting: "Conectando con palaia…",
    finishTitle: "Termina de configurar palaia",
    finishText: "Crea una memoria para que tus apps de IA tengan dónde guardar.",
    continueSetup: "Continuar la configuración",
    attentionTitle: "palaia necesita atención",
    attentionText: "Una parte de palaia informa de un problema. Reiniciar palaia suele solucionarlo.",
    running: "palaia está en marcha",
    connectText: "Conecta una app de IA para que pueda empezar a guardar en tus memorias.",
    connectApp: "Conectar una app de IA",

    memoriesAndNotes: (memories: number, notes: number) =>
      `${memories} ${memories === 1 ? "memoria" : "memorias"} · ${notes} ${notes === 1 ? "nota" : "notas"}`,
    appsConnected: (n: number) =>
      `${n} ${n === 1 ? "app de IA conectada" : "apps de IA conectadas"}`,
    appConnected: "App de IA conectada",
    noAppYet: "Todavía no hay ninguna app de IA conectada",
    notesToFile: (n: number) => `${n} ${n === 1 ? "nota" : "notas"} por ordenar`,
    toFile: (n: number) => `${n} por ordenar`,
    toFileTitle: "Notas capturadas que esperan a ser ordenadas",
    indexTitle: (notes: number) =>
      notes === 1
        ? "Tu nota ya se puede encontrar por sus palabras. El índice de búsqueda añade encontrarla por su significado. Todavía se está construyendo."
        : `Tus ${notes} notas ya se pueden encontrar por sus palabras. El índice de búsqueda añade encontrarlas por su significado. Todavía se está construyendo.`,
    indexPill: (percent: number) => `La búsqueda funciona · índice de búsqueda al ${percent} %`,
    details: "Detalles",
    notesCount: (n: number) => `${n} ${n === 1 ? "nota" : "notas"}`,

    startUpProblem: "palaia encontró esto al arrancar",

    agentsFailingTitle: (names: string[]) =>
      names.length === 1 ? `El agente ${names[0]} falla una y otra vez` : `${names.length} agentes fallan una y otra vez`,
    agentsFailingText: (names: string, n: number) =>
      `Las tres últimas ejecuciones de ${names} han fallado. En la página Agentes, Ejecuciones muestra qué salió mal. Este aviso desaparece en cuanto ${n === 1 ? "una ejecución termine bien" : "cada uno de ellos se ejecute con éxito"}.`,
    memoryFree: (free: string, total: string) => `${free} de ${total} de RAM libres`,
    memoryLowTitle: "Al servidor casi no le queda memoria libre",
    memoryLowText: (free: string, total: string) =>
      `Quedan libres ${free} de ${total}. Si se agotan, se cierran programas del servidor. Quita los complementos que no necesites o dale más memoria al servidor.`,
    memoryLowOpen: "Abrir complementos",
    diskFree: (free: string, total: string) => `${free} de ${total} de disco libres`,
    diskLowTitle: "Al servidor casi no le queda espacio en disco",
    diskLowText: (free: string, total: string) =>
      `Quedan libres ${free} de ${total}. Si se agotan, palaia no puede guardar notas ni instalar actualizaciones. Borra del servidor los archivos que no necesites o dale un disco más grande.`,
    agentsFailingOpen: "Abrir agentes",

    addonUpdatesTitle: (n: number) =>
      n === 1 ? "Hay una actualización para un complemento" : `Hay actualizaciones para ${n} complementos`,
    addonUpdatesText: (names: string) => `Nueva versión disponible: ${names}. Actualiza en Complementos.`,
    addonUpdatesOpen: "Abrir complementos",
    tidyTitle: "palaia aún no ordena tu memoria",
    tidyText:
      "Archivar notas nuevas, fusionar duplicados y marcar lo obsoleto necesita un modelo de IA. Lo mejor es una herramienta de IA que ya pagas: Claude, ChatGPT (Codex), Google (Antigravity) o Grok, con la sesión iniciada en tu servidor palaia. También sirve una clave de API.",
    tidySetUp: "Configurar",
    tidyDecline: "No ordenar",
    whenTitle: "Elige cuándo ordena palaia",
    whenText: (names: string) =>
      `Nadie ha elegido todavía si y cuándo palaia ordena ${names}. Hasta entonces, todo sigue como está.`,
    whenOpen: "Elegir",
    brokenTitle: "palaia no puede ordenar ahora",
    brokenSignedOut: (tool: string) => `${tool} tiene la sesión cerrada en el servidor de palaia, así que las notas nuevas se quedan en la bandeja de entrada.`,
    brokenMissing: (tool: string) => `${tool} ya no está instalado en el servidor de palaia, así que las notas nuevas se quedan en la bandeja de entrada.`,
    brokenUnusable: (tool: string) => `palaia no puede ejecutar ${tool} de forma segura en este servidor, así que las notas nuevas se quedan en la bandeja de entrada.`,
    brokenLimit: "La clave de API alcanzó su límite mensual, así que las notas nuevas se quedan en la bandeja de entrada hasta el mes que viene o hasta que lo subas.",
    brokenFix: "Arreglar",
    movedTitle: "Vuelve a iniciar sesión en tus herramientas de IA",
    movedOpen: "Abrir herramientas de IA",
    dismiss: "Descartar",
    dismissFailed: "No se pudo ocultar el aviso. Inténtalo de nuevo.",
    movedText: (fromUser: string, tools: string) =>
      `Desde que se protegió este servidor, palaia ejecuta las herramientas de IA con su propio usuario, ya no como ${fromUser}. Sus inicios de sesión se quedaron con ${fromUser}. Revisa ${tools} en Ajustes › Herramientas de IA, e instálalas o inicia sesión de nuevo donde te lo pida.`,

    celebrationTitle: (duration: string) =>
      `Primera nota guardada — la configuración tardó ${duration}.`,
    celebrationText:
      "Se mide desde la instalación hasta la primera nota guardada por una app de IA. El tiempo se queda en este servidor.",

    cardMemories: "Memorias",
    openMemories: "Abrir memorias",
    cardApps: "Apps de IA",
    connectedWord: "Conectada",
    nConnected: (n: number) => `${n} ${n === 1 ? "conectada" : "conectadas"}`,
    noAppConnected: "Todavía no hay ninguna app de IA conectada.",
    appsFailed: "No se pudieron cargar tus apps de IA",
    appsThatSignIn: "Apps con inicio de sesión",
    withAccount: "Conectada con tu cuenta de palaia",
    lastRequest: (ago: string) => `Última solicitud ${ago}`,
    waitingFirstUse: "Esperando el primer uso",
    openApps: "Abrir apps de IA",
    cardBackup: "Copia de seguridad",
    backedUp: "Copia hecha",
    failed: "Falló",
    needsSignIn: "Requiere inicio de sesión",

    activity: "Actividad",
    live: "En directo",
    liveTitle: "Las notas nuevas y modificadas aparecen aquí en cuanto ocurren",
    noActivity: "Todavía no hay actividad. Las notas nuevas y modificadas aparecen aquí.",
    recentActivity: "Actividad reciente",
  },
  fr: {
    pageTitle: "Aperçu",
    loading: "Chargement…",
    loadingOverview: "Chargement de ton aperçu…",

    openCredentials: "Ouvrir les identifiants",
    openBackups: "Ouvrir les sauvegardes",
    open: "Ouvrir",

    backupSignIn: "Active la connexion au tableau de bord pour télécharger des sauvegardes.",
    backupDownload: "Télécharge une copie de tes mémoires et de tes réglages.",
    backupNone: "Aucune sauvegarde n'a encore été écrite.",
    backupNoAuto: "Aucune sauvegarde automatique. Tu peux en télécharger une à tout moment.",
    backupFailed: (ago: string) => `La dernière sauvegarde automatique a échoué ${ago}.`,
    backupLast: (ago: string) => `Dernière sauvegarde : ${ago}.`,

    unreachableTitle: "Impossible de joindre palaia",
    unreachableText:
      "Vérifie que palaia tourne toujours et que tu as ouvert l'adresse affichée à l'installation. Cette page se reconnecte toute seule.",
    loadErrorTitle: "Impossible de charger tes mémoires",
    loadErrorText: (detail: string) => `palaia a répondu par une erreur. ${detail}`,
    tryAgain: "Réessayer",
    connecting: "Connexion à palaia…",
    finishTitle: "Termine la configuration de palaia",
    finishText: "Crée une mémoire pour que tes apps d'IA aient un endroit où enregistrer.",
    continueSetup: "Poursuivre la configuration",
    attentionTitle: "palaia demande ton attention",
    attentionText: "Une partie de palaia signale un problème. Redémarrer palaia le règle souvent.",
    running: "palaia fonctionne",
    connectText: "Connecte une app d'IA pour qu'elle puisse enregistrer dans tes mémoires.",
    connectApp: "Connecter une app d'IA",

    memoriesAndNotes: (memories: number, notes: number) =>
      `${memories} ${memories <= 1 ? "mémoire" : "mémoires"} · ${notes} ${notes <= 1 ? "note" : "notes"}`,
    appsConnected: (n: number) => `${n} ${n <= 1 ? "app d'IA connectée" : "apps d'IA connectées"}`,
    appConnected: "App d'IA connectée",
    noAppYet: "Aucune app d'IA connectée pour l'instant",
    notesToFile: (n: number) => `${n} ${n <= 1 ? "note" : "notes"} à ranger`,
    toFile: (n: number) => `${n} à ranger`,
    toFileTitle: "Notes capturées en attente de rangement",
    indexTitle: (notes: number) =>
      notes <= 1
        ? "Ta note peut déjà être retrouvée par ses mots. L'index de recherche ajoute la recherche par le sens. Il est encore en cours de construction."
        : `Tes ${notes} notes peuvent déjà être retrouvées par leurs mots. L'index de recherche ajoute la recherche par le sens. Il est encore en cours de construction.`,
    indexPill: (percent: number) => `La recherche fonctionne · index de recherche construit à ${percent} %`,
    details: "Détails",
    notesCount: (n: number) => `${n} ${n <= 1 ? "note" : "notes"}`,

    startUpProblem: "palaia a trouvé ceci au démarrage",

    agentsFailingTitle: (names: string[]) =>
      names.length === 1 ? `L'agent ${names[0]} échoue à chaque fois` : `${names.length} agents échouent à chaque fois`,
    agentsFailingText: (names: string, n: number) =>
      `Les trois dernières exécutions de ${names} ont toutes échoué. Sur la page Agents, Exécutions montre ce qui n'a pas marché. Cet avis disparaît dès ${n === 1 ? "qu'une exécution réussit" : "que chacun d'eux a tourné avec succès"}.`,
    memoryFree: (free: string, total: string) => `${free} de RAM libre sur ${total}`,
    memoryLowTitle: "Le serveur n'a presque plus de mémoire libre",
    memoryLowText: (free: string, total: string) =>
      `${free} sur ${total} sont libres. S'il n'en reste plus, des programmes du serveur s'arrêtent. Retire les modules dont tu n'as pas besoin ou donne plus de mémoire au serveur.`,
    memoryLowOpen: "Ouvrir les modules",
    diskFree: (free: string, total: string) => `${free} d'espace disque libre sur ${total}`,
    diskLowTitle: "Le serveur n'a presque plus d'espace disque",
    diskLowText: (free: string, total: string) =>
      `${free} sur ${total} sont libres. S'il n'en reste plus, palaia ne peut plus enregistrer de notes ni installer de mises à jour. Supprime du serveur les fichiers dont tu n'as pas besoin ou donne-lui un disque plus grand.`,
    agentsFailingOpen: "Ouvrir les agents",

    addonUpdatesTitle: (n: number) =>
      n === 1 ? "Une mise à jour de module est prête" : `Des mises à jour pour ${n} modules sont prêtes`,
    addonUpdatesText: (names: string) => `Nouvelle version disponible : ${names}. Mets à jour dans Modules.`,
    addonUpdatesOpen: "Ouvrir les modules",
    tidyTitle: "palaia ne range pas encore ta mémoire",
    tidyText:
      "Classer les nouvelles notes, fusionner les doublons et marquer ce qui est dépassé demande un modèle d'IA. Le mieux est un outil d'IA que tu paies déjà : Claude, ChatGPT (Codex), Google (Antigravity) ou Grok, connecté sur ton serveur palaia. Une clé d'API fonctionne aussi.",
    tidySetUp: "Configurer",
    tidyDecline: "Ne pas ranger",
    whenTitle: "Choisis quand palaia range",
    whenText: (names: string) =>
      `Personne n'a encore choisi si et quand palaia range ${names}. D'ici là, tout y reste tel quel.`,
    whenOpen: "Choisir",
    brokenTitle: "palaia ne peut pas ranger pour l'instant",
    brokenSignedOut: (tool: string) => `${tool} est déconnecté sur le serveur palaia, donc les nouvelles notes restent dans la boîte de réception.`,
    brokenMissing: (tool: string) => `${tool} n'est plus installé sur le serveur palaia, donc les nouvelles notes restent dans la boîte de réception.`,
    brokenUnusable: (tool: string) => `palaia ne peut pas exécuter ${tool} en sécurité sur ce serveur, donc les nouvelles notes restent dans la boîte de réception.`,
    brokenLimit: "La clé d'API a atteint sa limite mensuelle, donc les nouvelles notes restent dans la boîte de réception jusqu'au mois prochain ou jusqu'à ce que tu la relèves.",
    brokenFix: "Corriger",
    movedTitle: "Reconnecte-toi à tes outils d'IA",
    movedOpen: "Ouvrir les outils d'IA",
    dismiss: "Ignorer",
    dismissFailed: "Impossible de masquer cet avis. Réessaie.",
    movedText: (fromUser: string, tools: string) =>
      `Depuis la sécurisation de ce serveur, palaia lance les outils d'IA sous son propre utilisateur, plus sous ${fromUser}. Leurs connexions sont restées chez ${fromUser}. Vérifie ${tools} sous Réglages › Outils d'IA, puis installe-les ou reconnecte-toi là où c'est demandé.`,

    celebrationTitle: (duration: string) =>
      `Première note enregistrée — la configuration a pris ${duration}.`,
    celebrationText:
      "Mesuré de l'installation à la première note enregistrée par une app d'IA. Cette durée reste sur ce serveur.",

    cardMemories: "Mémoires",
    openMemories: "Ouvrir les mémoires",
    cardApps: "Apps d'IA",
    connectedWord: "Connectée",
    nConnected: (n: number) => `${n} ${n <= 1 ? "connectée" : "connectées"}`,
    noAppConnected: "Aucune app d'IA connectée pour l'instant.",
    appsFailed: "Impossible de charger tes apps d'IA",
    appsThatSignIn: "Apps avec connexion",
    withAccount: "Connectée avec ton compte palaia",
    lastRequest: (ago: string) => `Dernière requête ${ago}`,
    waitingFirstUse: "En attente de la première utilisation",
    openApps: "Ouvrir les apps d'IA",
    cardBackup: "Sauvegarde",
    backedUp: "Sauvegardé",
    failed: "Échec",
    needsSignIn: "Connexion requise",

    activity: "Activité",
    live: "En direct",
    liveTitle: "Les notes nouvelles et modifiées apparaissent ici dès qu'elles changent",
    noActivity: "Aucune activité pour l'instant. Les notes nouvelles et modifiées apparaissent ici.",
    recentActivity: "Activité récente",
  },
  it: {
    pageTitle: "Panoramica",
    loading: "Caricamento…",
    loadingOverview: "Caricamento della tua panoramica…",

    openCredentials: "Apri le credenziali",
    openBackups: "Apri i backup",
    open: "Apri",

    backupSignIn: "Attiva l'accesso alla dashboard per scaricare i backup.",
    backupDownload: "Scarica una copia delle tue memorie e delle impostazioni.",
    backupNone: "Nessun backup scritto finora.",
    backupNoAuto: "Nessun backup automatico. Puoi scaricarne uno quando vuoi.",
    backupFailed: (ago: string) => `L'ultimo backup automatico non è riuscito ${ago}.`,
    backupLast: (ago: string) => `Ultimo backup: ${ago}.`,

    unreachableTitle: "palaia non è raggiungibile",
    unreachableText:
      "Controlla che palaia sia ancora in esecuzione e di aver aperto l'indirizzo mostrato all'installazione. Questa pagina si ricollega da sola.",
    loadErrorTitle: "Impossibile caricare le tue memorie",
    loadErrorText: (detail: string) => `palaia ha risposto con un errore. ${detail}`,
    tryAgain: "Riprova",
    connecting: "Connessione a palaia…",
    finishTitle: "Completa la configurazione di palaia",
    finishText: "Crea una memoria, così le tue app di AI hanno un posto dove salvare.",
    continueSetup: "Continua la configurazione",
    attentionTitle: "palaia richiede attenzione",
    attentionText: "Una parte di palaia segnala un problema. Riavviare palaia spesso lo risolve.",
    running: "palaia è in esecuzione",
    connectText: "Collega un'app di AI, così può iniziare a salvare nelle tue memorie.",
    connectApp: "Collega un'app di AI",

    memoriesAndNotes: (memories: number, notes: number) =>
      `${memories} ${memories === 1 ? "memoria" : "memorie"} · ${notes} ${notes === 1 ? "nota" : "note"}`,
    appsConnected: (n: number) =>
      `${n} ${n === 1 ? "app di AI collegata" : "app di AI collegate"}`,
    appConnected: "App di AI collegata",
    noAppYet: "Nessuna app di AI collegata finora",
    notesToFile: (n: number) => `${n} ${n === 1 ? "nota" : "note"} da riordinare`,
    toFile: (n: number) => `${n} da riordinare`,
    toFileTitle: "Note catturate in attesa di essere riordinate",
    indexTitle: (notes: number) =>
      notes === 1
        ? "La tua nota si può già trovare con le sue parole. L'indice di ricerca aggiunge la ricerca per significato. È ancora in costruzione."
        : `Le tue ${notes} note si possono già trovare con le loro parole. L'indice di ricerca aggiunge la ricerca per significato. È ancora in costruzione.`,
    indexPill: (percent: number) => `La ricerca funziona · indice di ricerca al ${percent}%`,
    details: "Dettagli",
    notesCount: (n: number) => `${n} ${n === 1 ? "nota" : "note"}`,

    startUpProblem: "palaia ha trovato questo all'avvio",

    agentsFailingTitle: (names: string[]) =>
      names.length === 1 ? `L'agente ${names[0]} continua a fallire` : `${names.length} agenti continuano a fallire`,
    agentsFailingText: (names: string, n: number) =>
      `Le ultime tre esecuzioni di ${names} sono tutte fallite. Nella pagina Agenti, Esecuzioni mostra che cosa è andato storto. Questo avviso scompare appena ${n === 1 ? "un'esecuzione riesce" : "ognuno di loro è stato eseguito con successo"}.`,
    memoryFree: (free: string, total: string) => `${free} di RAM liberi su ${total}`,
    memoryLowTitle: "Il server non ha quasi più memoria libera",
    memoryLowText: (free: string, total: string) =>
      `Sono liberi ${free} su ${total}. Se finiscono, alcuni programmi del server vengono chiusi. Rimuovi i componenti che non ti servono o dai più memoria al server.`,
    memoryLowOpen: "Apri i componenti",
    diskFree: (free: string, total: string) => `${free} di spazio su disco liberi su ${total}`,
    diskLowTitle: "Il server non ha quasi più spazio su disco",
    diskLowText: (free: string, total: string) =>
      `Sono liberi ${free} su ${total}. Se finiscono, palaia non può più salvare note né installare aggiornamenti. Elimina dal server i file che non ti servono o dagli un disco più grande.`,
    agentsFailingOpen: "Apri gli agenti",

    addonUpdatesTitle: (n: number) =>
      n === 1 ? "È pronto un aggiornamento per un componente aggiuntivo" : `Sono pronti aggiornamenti per ${n} componenti aggiuntivi`,
    addonUpdatesText: (names: string) => `Nuova versione disponibile: ${names}. Aggiorna in Componenti aggiuntivi.`,
    addonUpdatesOpen: "Apri componenti aggiuntivi",
    tidyTitle: "palaia non riordina ancora la tua memoria",
    tidyText:
      "Archiviare le note nuove, unire i doppioni e segnare ciò che è superato richiede un modello di AI. Il meglio è uno strumento di AI che paghi già: Claude, ChatGPT (Codex), Google (Antigravity) o Grok, con l'accesso sul tuo server palaia. Va bene anche una chiave API.",
    tidySetUp: "Configura",
    tidyDecline: "Non riordinare",
    whenTitle: "Scegli quando palaia riordina",
    whenText: (names: string) =>
      `Nessuno ha ancora scelto se e quando palaia riordina ${names}. Fino ad allora lì resta tutto com'è.`,
    whenOpen: "Scegli",
    brokenTitle: "palaia non può riordinare adesso",
    brokenSignedOut: (tool: string) => `${tool} è disconnesso sul server di palaia, quindi le nuove note restano nella posta in arrivo.`,
    brokenMissing: (tool: string) => `${tool} non è più installato sul server di palaia, quindi le nuove note restano nella posta in arrivo.`,
    brokenUnusable: (tool: string) => `palaia non può eseguire ${tool} in modo sicuro su questo server, quindi le nuove note restano nella posta in arrivo.`,
    brokenLimit: "La chiave API ha raggiunto il limite mensile, quindi le nuove note restano nella posta in arrivo fino al mese prossimo o finché non lo alzi.",
    brokenFix: "Correggi",
    movedTitle: "Accedi di nuovo ai tuoi strumenti di AI",
    movedOpen: "Apri gli strumenti di AI",
    dismiss: "Chiudi",
    dismissFailed: "Non è stato possibile nascondere l'avviso. Riprova.",
    movedText: (fromUser: string, tools: string) =>
      `Da quando questo server è stato messo in sicurezza, palaia esegue gli strumenti di AI con un utente proprio, non più come ${fromUser}. I loro accessi sono rimasti a ${fromUser}. Controlla ${tools} in Impostazioni › Strumenti di AI, poi installali o accedi di nuovo dove richiesto.`,

    celebrationTitle: (duration: string) =>
      `Prima nota salvata — la configurazione ha richiesto ${duration}.`,
    celebrationText:
      "Misurato dall'installazione alla prima nota salvata da un'app di AI. Il tempo resta su questo server.",

    cardMemories: "Memorie",
    openMemories: "Apri le memorie",
    cardApps: "App di AI",
    connectedWord: "Collegata",
    nConnected: (n: number) => `${n} ${n === 1 ? "collegata" : "collegate"}`,
    noAppConnected: "Nessuna app di AI collegata finora.",
    appsFailed: "Impossibile caricare le tue app di AI",
    appsThatSignIn: "App con accesso",
    withAccount: "Collegata con il tuo account palaia",
    lastRequest: (ago: string) => `Ultima richiesta ${ago}`,
    waitingFirstUse: "In attesa del primo utilizzo",
    openApps: "Apri le app di AI",
    cardBackup: "Backup",
    backedUp: "Salvato",
    failed: "Non riuscito",
    needsSignIn: "Serve l'accesso",

    activity: "Attività",
    live: "Live",
    liveTitle: "Le note nuove e modificate compaiono qui appena accadono",
    noActivity: "Nessuna attività finora. Le note nuove e modificate compaiono qui.",
    recentActivity: "Attività recente",
  },
});
