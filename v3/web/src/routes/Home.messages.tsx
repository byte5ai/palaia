/**
 * Overview (`Home.tsx`) in every language — see `lib/i18n.ts`. What the hub
 * sends (an error's detail, a start-up problem, a component's status word)
 * stays as it comes.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../lib/i18n";

/** What happened to a note, as the activity feed names it. */
export type FeedKind = "created" | "updated" | "deleted" | "moved" | "saved";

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
      `Your ${notes} ${notes === 1 ? "note" : "notes"} can be found by their words now. The search index adds finding them by meaning; it is still being built.`,
    indexPill: (percent: number) => `Search works · search index ${percent}% built`,
    details: "Details",
    notesCount: (n: number) => `${n} ${n === 1 ? "note" : "notes"}`,

    startUpProblem: "palaia found this while starting",

    movedTitle: "Sign in to your AI tools again",
    movedOpen: "Open AI tools",
    dismiss: "Dismiss",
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
    feedLine: (kind: FeedKind, actor: string | null, title: ReactNode): ReactNode => {
      const table = {
        created: "created",
        updated: "updated",
        deleted: "deleted",
        moved: "moved",
        saved: "saved",
      };
      const done = table[kind] ?? table.saved;
      const lead = actor ? `${actor} ${done}` : done.charAt(0).toUpperCase() + done.slice(1);
      return (
        <>
          {lead} <strong>{title}</strong>
        </>
      );
    },
    you: "You",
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
    backupLast: (ago: string) => `Letztes Backup: ${ago}.`,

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
        ? "Deine Notiz ist jetzt über ihre Wörter auffindbar. Der Suchindex macht sie zusätzlich über ihre Bedeutung auffindbar; er wird noch aufgebaut."
        : `Deine ${notes} Notizen sind jetzt über ihre Wörter auffindbar. Der Suchindex macht sie zusätzlich über ihre Bedeutung auffindbar; er wird noch aufgebaut.`,
    indexPill: (percent: number) => `Suche funktioniert · Suchindex zu ${percent} % aufgebaut`,
    details: "Details",
    notesCount: (n: number) => `${n} ${n === 1 ? "Notiz" : "Notizen"}`,

    startUpProblem: "palaia hat beim Start Folgendes gefunden",

    movedTitle: "Melde dich erneut bei deinen KI-Tools an",
    movedOpen: "KI-Tools öffnen",
    dismiss: "Ausblenden",
    movedText: (fromUser: string, tools: string) =>
      `Seit dieser Server abgesichert ist, startet palaia die KI-Tools als eigenen Benutzer, nicht mehr als ${fromUser}. Ihre Anmeldungen sind bei ${fromUser} geblieben. Prüfe ${tools} unter Einstellungen › KI-Tools und installiere sie oder melde dich erneut an, wo es verlangt wird.`,

    celebrationTitle: (duration: string) =>
      `Erste Notiz gespeichert — die Einrichtung dauerte ${duration}.`,
    celebrationText:
      "Gemessen von der Installation bis zur ersten gespeicherten Notiz einer KI-App. Die Zeit bleibt auf diesem Server.",

    cardMemories: "Gedächtnisse",
    openMemories: "Gedächtnisse öffnen",
    cardApps: "KI-Apps",
    connectedWord: "Verbunden",
    nConnected: (n: number) => `${n} verbunden`,
    noAppConnected: "Noch keine KI-App verbunden.",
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
    feedLine: (kind: FeedKind, actor: string | null, title: ReactNode): ReactNode => {
      const table = {
        created: "erstellt",
        updated: "aktualisiert",
        deleted: "gelöscht",
        moved: "verschoben",
        saved: "gespeichert",
      };
      const done = table[kind] ?? table.saved;
      return actor ? (
        <>
          {actor} hat <strong>{title}</strong> {done}
        </>
      ) : (
        <>
          <strong>{title}</strong> {done}
        </>
      );
    },
    you: "Du",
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
        ? "Tu nota ya se puede encontrar por sus palabras. El índice de búsqueda añade encontrarla por su significado; todavía se está construyendo."
        : `Tus ${notes} notas ya se pueden encontrar por sus palabras. El índice de búsqueda añade encontrarlas por su significado; todavía se está construyendo.`,
    indexPill: (percent: number) => `La búsqueda funciona · índice de búsqueda al ${percent} %`,
    details: "Detalles",
    notesCount: (n: number) => `${n} ${n === 1 ? "nota" : "notas"}`,

    startUpProblem: "palaia encontró esto al arrancar",

    movedTitle: "Vuelve a iniciar sesión en tus herramientas de IA",
    movedOpen: "Abrir herramientas de IA",
    dismiss: "Descartar",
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
    feedLine: (kind: FeedKind, actor: string | null, title: ReactNode): ReactNode => {
      const table = {
        created: ["creó", "se creó"],
        updated: ["actualizó", "se actualizó"],
        deleted: ["eliminó", "se eliminó"],
        moved: ["movió", "se movió"],
        saved: ["guardó", "se guardó"],
      };
      const done = table[kind] ?? table.saved;
      return actor ? (
        <>
          {actor} {done[0]} <strong>{title}</strong>
        </>
      ) : (
        <>
          <strong>{title}</strong> {done[1]}
        </>
      );
    },
    you: "Tú",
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
        ? "Ta note peut déjà être retrouvée par ses mots. L'index de recherche ajoute la recherche par le sens ; il est encore en cours de construction."
        : `Tes ${notes} notes peuvent déjà être retrouvées par leurs mots. L'index de recherche ajoute la recherche par le sens ; il est encore en cours de construction.`,
    indexPill: (percent: number) => `La recherche fonctionne · index de recherche construit à ${percent} %`,
    details: "Détails",
    notesCount: (n: number) => `${n} ${n <= 1 ? "note" : "notes"}`,

    startUpProblem: "palaia a trouvé ceci au démarrage",

    movedTitle: "Reconnecte-toi à tes outils d'IA",
    movedOpen: "Ouvrir les outils d'IA",
    dismiss: "Ignorer",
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
    feedLine: (kind: FeedKind, actor: string | null, title: ReactNode): ReactNode => {
      const table = {
        created: ["a créé", "créée"],
        updated: ["a mis à jour", "mise à jour"],
        deleted: ["a supprimé", "supprimée"],
        moved: ["a déplacé", "déplacée"],
        saved: ["a enregistré", "enregistrée"],
      };
      const done = table[kind] ?? table.saved;
      return actor ? (
        <>
          {actor} {done[0]} <strong>{title}</strong>
        </>
      ) : (
        <>
          <strong>{title}</strong> {done[1]}
        </>
      );
    },
    you: "Toi",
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
        ? "La tua nota si può già trovare con le sue parole. L'indice di ricerca aggiunge la ricerca per significato; è ancora in costruzione."
        : `Le tue ${notes} note si possono già trovare con le loro parole. L'indice di ricerca aggiunge la ricerca per significato; è ancora in costruzione.`,
    indexPill: (percent: number) => `La ricerca funziona · indice di ricerca al ${percent}%`,
    details: "Dettagli",
    notesCount: (n: number) => `${n} ${n === 1 ? "nota" : "note"}`,

    startUpProblem: "palaia ha trovato questo all'avvio",

    movedTitle: "Accedi di nuovo ai tuoi strumenti di AI",
    movedOpen: "Apri gli strumenti di AI",
    dismiss: "Chiudi",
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
    feedLine: (kind: FeedKind, actor: string | null, title: ReactNode): ReactNode => {
      const table = {
        created: ["ha creato", "creata"],
        updated: ["ha aggiornato", "aggiornata"],
        deleted: ["ha eliminato", "eliminata"],
        moved: ["ha spostato", "spostata"],
        saved: ["ha salvato", "salvata"],
      };
      const done = table[kind] ?? table.saved;
      return actor ? (
        <>
          {actor} {done[0]} <strong>{title}</strong>
        </>
      ) : (
        <>
          <strong>{title}</strong> {done[1]}
        </>
      );
    },
    you: "Tu",
  },
});
