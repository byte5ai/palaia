/**
 * Settings › Updates and the dashboard's update banner (SPEC-501 amendment
 * 2026-12-09, issue 822), in English, German, Spanish, French and Italian — see `lib/i18n.ts`.
 * Reasons and messages the hub or its updater send stay in their English.
 */
import { defineMessages } from "../../lib/i18n";

export const updatesMessages = defineMessages("updates", {
  en: {
    title: "Updates",
    back: "Settings",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load the update settings",
    loadErrorText: "palaia didn't answer. It may be restarting.",
    retry: "Try again",

    versionTitle: "Version",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "This install came from a release.",
    imageBeta: "This install came from a test version.",
    imageEdge: "This install is a development build. It is not checked for updates.",

    channelTitle: "Which updates",
    channelLabel: "Which updates to offer",
    channelStable: "Releases only",
    channelBeta: "Test versions too",
    channelStableHint: "You get finished releases. Recommended.",
    channelBetaHint:
      "You also get test versions, which come earlier and may still have rough edges. palaia offers whichever is newer: the newest release or the newest test version.",
    channelSaveFailed: "Couldn't change which updates to offer.",

    checkTitle: "Update",
    checkNow: "Check now",
    checking: "Checking…",
    upToDate: "Up to date",
    updateAvailable: "Update available",
    couldNotCheck: "Couldn't check",
    upToDateText: (version: string) => `palaia ${version} is the newest version for this choice.`,
    noReleaseYet:
      "No release has been published yet. Choose “Test versions too” to get the test versions.",
    nothingPublished: "Nothing has been published yet.",
    couldNotCheckText: (reason: string) => `palaia couldn't ask for updates: ${reason}.`,
    noAnswer: "palaia didn't answer",
    unknownReason: "no reason given",
    availableText: (version: string, isTest: boolean) =>
      isTest ? `Version ${version} is available (a test version).` : `Version ${version} is available.`,
    updateNow: "Update now",
    updateNowHint:
      "palaia downloads the new version and restarts with it. This takes a few minutes; your memories, settings and connections stay.",
    requesting: "Starting the update…",
    instructionsTitle: "How to update",
    copy: "Copy",
    copyTitle: "Copy the command",
    windowsTitle: "On Windows, in PowerShell:",
    copyWindowsTitle: "Copy the command for Windows",
    copyStepTitle: (step: number) => `Copy step ${step}`,
    copied: "Command copied.",
    copyFailed: "Couldn't copy. Select the command and copy it.",
    guideOpen: "Open the update guide",
    guideMore: "More in the update guide",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (a test version)" : ""}.`,
    // Issue 1202: the button says what Settings › Updates shows.
    showProgress: "Show progress",
    showDetails: "Details",
    dismiss: "Dismiss",

    progressTitle: "Updating",
    waitingForUpdater: (version: string) =>
      `Update to ${version} requested. Waiting for the updater to start…`,
    updating: (version: string) => `Updating to ${version}…`,
    restarting: "palaia is restarting with the new version. This page reconnects by itself.",
    phaseRequested: "Requested",
    phaseInstalling: "Installing the new version",
    phaseRestarting: "Restarting",
    phaseOf: (step: number, total: number, name: string) =>
      `Step ${step} of ${total}: ${name}`,
    lastRunTitle: "Last update",
    done: (version: string) => `Updated to ${version}.`,
    failed: (version: string) => `The update to ${version} didn't work.`,
    rejected: (version: string) => `The update to ${version} was refused.`,
    stillRunning: (version: string) => `palaia ${version} is still running.`,
    runningNow: (version: string) => `palaia ${version} is running now.`,
    showLog: "Show the last log lines",
    reloadTitle: "A new version is running",
    reloadText: "Reload this page to use the dashboard of the new version.",
    reload: "Reload",

    refusedNoUpdater:
      "The update button doesn't work on this server, so palaia can't update itself here. Use the command shown instead.",
    refusedVersion: "That version is no longer on offer, so palaia checked again.",
    refusedRunning: "An update is already under way.",
    refusedOther: "The update couldn't be started.",
  },
  de: {
    title: "Updates",
    back: "Einstellungen",
    loading: "Wird geladen …",
    loadErrorTitle: "Die Update-Einstellungen ließen sich nicht laden",
    loadErrorText: "palaia hat nicht geantwortet. Vielleicht startet es gerade neu.",
    retry: "Noch mal versuchen",

    versionTitle: "Version",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "Diese Installation stammt aus einem Release.",
    imageBeta: "Diese Installation stammt aus einer Testversion.",
    imageEdge:
      "Diese Installation ist ein Entwicklungsstand. Sie wird nicht auf Updates geprüft.",

    channelTitle: "Welche Updates",
    channelLabel: "Welche Updates angeboten werden",
    channelStable: "Nur Releases",
    channelBeta: "Auch Testversionen",
    channelStableHint: "Du bekommst fertige Releases. Empfohlen.",
    channelBetaHint:
      "Du bekommst auch Testversionen, die früher kommen und noch Ecken haben können. palaia bietet an, was neuer ist: das neueste Release oder die neueste Testversion.",
    channelSaveFailed: "Die Auswahl der Updates ließ sich nicht ändern.",

    checkTitle: "Update",
    checkNow: "Jetzt prüfen",
    checking: "Wird geprüft …",
    upToDate: "Aktuell",
    updateAvailable: "Update verfügbar",
    couldNotCheck: "Prüfen nicht möglich",
    upToDateText: (version: string) =>
      `palaia ${version} ist die neueste Version für diese Auswahl.`,
    noReleaseYet:
      "Es gibt noch kein Release. Wähle „Auch Testversionen“, um die Testversionen zu bekommen.",
    nothingPublished: "Es ist noch nichts veröffentlicht.",
    couldNotCheckText: (reason: string) =>
      `palaia konnte nicht nach Updates fragen: ${reason}.`,
    noAnswer: "palaia hat nicht geantwortet",
    unknownReason: "ohne Angabe eines Grunds",
    availableText: (version: string, isTest: boolean) =>
      isTest
        ? `Version ${version} ist verfügbar (eine Testversion).`
        : `Version ${version} ist verfügbar.`,
    updateNow: "Jetzt aktualisieren",
    updateNowHint:
      "palaia lädt die neue Version und startet damit neu. Das dauert ein paar Minuten; deine Gedächtnisse, Einstellungen und Verbindungen bleiben.",
    requesting: "Update wird gestartet …",
    instructionsTitle: "So aktualisierst du",
    copy: "Kopieren",
    copyTitle: "Den Befehl kopieren",
    windowsTitle: "Unter Windows, in PowerShell:",
    copyWindowsTitle: "Den Befehl für Windows kopieren",
    copyStepTitle: (step: number) => `Schritt ${step} kopieren`,
    copied: "Befehl kopiert.",
    copyFailed: "Kopieren ging nicht. Markiere den Befehl und kopiere ihn.",
    guideOpen: "Anleitung zum Aktualisieren öffnen",
    guideMore: "Mehr in der Anleitung zum Aktualisieren",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (eine Testversion)" : ""}.`,
    showProgress: "Fortschritt ansehen",
    showDetails: "Details",
    dismiss: "Ausblenden",

    progressTitle: "Update läuft",
    waitingForUpdater: (version: string) =>
      `Update auf ${version} angefordert. Warte, bis der Updater startet …`,
    updating: (version: string) => `Aktualisiere auf ${version} …`,
    restarting:
      "palaia startet mit der neuen Version neu. Diese Seite verbindet sich von selbst wieder.",
    phaseRequested: "Angefordert",
    phaseInstalling: "Neue Version wird installiert",
    phaseRestarting: "Neustart",
    phaseOf: (step: number, total: number, name: string) =>
      `Schritt ${step} von ${total}: ${name}`,
    lastRunTitle: "Letztes Update",
    done: (version: string) => `Auf ${version} aktualisiert.`,
    failed: (version: string) => `Das Update auf ${version} hat nicht geklappt.`,
    rejected: (version: string) => `Das Update auf ${version} wurde abgelehnt.`,
    stillRunning: (version: string) => `palaia ${version} läuft weiter.`,
    runningNow: (version: string) => `Jetzt läuft palaia ${version}.`,
    showLog: "Die letzten Protokollzeilen zeigen",
    reloadTitle: "Eine neue Version läuft",
    reloadText: "Lade diese Seite neu, um das Dashboard der neuen Version zu nutzen.",
    reload: "Neu laden",

    refusedNoUpdater:
      "Der Update-Knopf funktioniert auf diesem Server nicht, palaia kann sich hier also nicht selbst aktualisieren. Nutze stattdessen den angezeigten Befehl.",
    refusedVersion: "Diese Version wird nicht mehr angeboten, darum hat palaia noch einmal geprüft.",
    refusedRunning: "Es läuft schon ein Update.",
    refusedOther: "Das Update ließ sich nicht starten.",
  },
  es: {
    title: "Actualizaciones",
    back: "Ajustes",
    loading: "Cargando…",
    loadErrorTitle: "No se pudieron cargar los ajustes de actualización",
    loadErrorText: "palaia no respondió. Puede que se esté reiniciando.",
    retry: "Volver a intentarlo",

    versionTitle: "Versión",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "Esta instalación procede de una versión publicada.",
    imageBeta: "Esta instalación procede de una versión de prueba.",
    imageEdge: "Esta instalación es una compilación de desarrollo. No se comprueban actualizaciones para ella.",

    channelTitle: "Qué actualizaciones",
    channelLabel: "Qué actualizaciones ofrecer",
    channelStable: "Solo versiones publicadas",
    channelBeta: "También versiones de prueba",
    channelStableHint: "Recibes versiones terminadas. Recomendado.",
    channelBetaHint:
      "También recibes versiones de prueba, que llegan antes y pueden tener aristas por pulir. palaia ofrece la más nueva: la última versión publicada o la última versión de prueba.",
    channelSaveFailed: "No se pudo cambiar qué actualizaciones ofrecer.",

    checkTitle: "Actualización",
    checkNow: "Comprobar ahora",
    checking: "Comprobando…",
    upToDate: "Al día",
    updateAvailable: "Actualización disponible",
    couldNotCheck: "No se pudo comprobar",
    upToDateText: (version: string) => `palaia ${version} es la versión más reciente para esta opción.`,
    noReleaseYet:
      "Todavía no se ha publicado ninguna versión. Elige «También versiones de prueba» para recibir las versiones de prueba.",
    nothingPublished: "Todavía no se ha publicado nada.",
    couldNotCheckText: (reason: string) => `palaia no pudo consultar las actualizaciones: ${reason}.`,
    noAnswer: "palaia no respondió",
    unknownReason: "sin motivo indicado",
    availableText: (version: string, isTest: boolean) =>
      isTest ? `La versión ${version} está disponible (una versión de prueba).` : `La versión ${version} está disponible.`,
    updateNow: "Actualizar ahora",
    updateNowHint:
      "palaia descarga la nueva versión y se reinicia con ella. Tarda unos minutos; tus memorias, ajustes y conexiones se conservan.",
    requesting: "Iniciando la actualización…",
    instructionsTitle: "Cómo actualizar",
    copy: "Copiar",
    copyTitle: "Copiar el comando",
    windowsTitle: "En Windows, en PowerShell:",
    copyWindowsTitle: "Copiar el comando para Windows",
    copyStepTitle: (step: number) => `Copiar el paso ${step}`,
    copied: "Comando copiado.",
    copyFailed: "No se pudo copiar. Selecciona el comando y cópialo.",
    guideOpen: "Abrir la guía de actualización",
    guideMore: "Más en la guía de actualización",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (una versión de prueba)" : ""}.`,
    showProgress: "Ver progreso",
    showDetails: "Detalles",
    dismiss: "Descartar",

    progressTitle: "Actualizando",
    waitingForUpdater: (version: string) =>
      `Actualización a ${version} solicitada. Esperando a que arranque el actualizador…`,
    updating: (version: string) => `Actualizando a ${version}…`,
    restarting: "palaia se está reiniciando con la nueva versión. Esta página se reconecta sola.",
    phaseRequested: "Solicitada",
    phaseInstalling: "Instalando la nueva versión",
    phaseRestarting: "Reiniciando",
    phaseOf: (step: number, total: number, name: string) =>
      `Paso ${step} de ${total}: ${name}`,
    lastRunTitle: "Última actualización",
    done: (version: string) => `Actualizado a ${version}.`,
    failed: (version: string) => `La actualización a ${version} no funcionó.`,
    rejected: (version: string) => `La actualización a ${version} fue rechazada.`,
    stillRunning: (version: string) => `palaia ${version} sigue en marcha.`,
    runningNow: (version: string) => `Ahora está en marcha palaia ${version}.`,
    showLog: "Mostrar las últimas líneas del registro",
    reloadTitle: "Hay una nueva versión en marcha",
    reloadText: "Recarga esta página para usar el panel de la nueva versión.",
    reload: "Recargar",

    refusedNoUpdater:
      "El botón de actualizar no funciona en este servidor, así que palaia no puede actualizarse aquí. Usa el comando que se muestra.",
    refusedVersion: "Esa versión ya no se ofrece, así que palaia volvió a comprobar.",
    refusedRunning: "Ya hay una actualización en curso.",
    refusedOther: "No se pudo iniciar la actualización.",
  },
  fr: {
    title: "Mises à jour",
    back: "Réglages",
    loading: "Chargement…",
    loadErrorTitle: "Impossible de charger les réglages de mise à jour",
    loadErrorText: "palaia n'a pas répondu. Il redémarre peut-être.",
    retry: "Réessayer",

    versionTitle: "Version",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "Cette installation provient d'une version publiée.",
    imageBeta: "Cette installation provient d'une version de test.",
    imageEdge: "Cette installation est une version de développement. Elle n'est pas vérifiée pour les mises à jour.",

    channelTitle: "Quelles mises à jour",
    channelLabel: "Quelles mises à jour proposer",
    channelStable: "Versions publiées uniquement",
    channelBeta: "Versions de test aussi",
    channelStableHint: "Tu reçois des versions abouties. Recommandé.",
    channelBetaHint:
      "Tu reçois aussi des versions de test, qui arrivent plus tôt et peuvent avoir encore des aspérités. palaia propose la plus récente : la dernière version publiée ou la dernière version de test.",
    channelSaveFailed: "Impossible de changer les mises à jour proposées.",

    checkTitle: "Mise à jour",
    checkNow: "Vérifier maintenant",
    checking: "Vérification…",
    upToDate: "À jour",
    updateAvailable: "Mise à jour disponible",
    couldNotCheck: "Vérification impossible",
    upToDateText: (version: string) => `palaia ${version} est la version la plus récente pour ce choix.`,
    noReleaseYet:
      "Aucune version n'a encore été publiée. Choisis « Versions de test aussi » pour recevoir les versions de test.",
    nothingPublished: "Rien n'a encore été publié.",
    couldNotCheckText: (reason: string) => `palaia n'a pas pu chercher de mises à jour : ${reason}.`,
    noAnswer: "palaia n'a pas répondu",
    unknownReason: "aucune raison indiquée",
    availableText: (version: string, isTest: boolean) =>
      isTest ? `La version ${version} est disponible (une version de test).` : `La version ${version} est disponible.`,
    updateNow: "Mettre à jour maintenant",
    updateNowHint:
      "palaia télécharge la nouvelle version et redémarre avec elle. Cela prend quelques minutes ; tes mémoires, réglages et connexions restent.",
    requesting: "Démarrage de la mise à jour…",
    instructionsTitle: "Comment mettre à jour",
    copy: "Copier",
    copyTitle: "Copier la commande",
    windowsTitle: "Sous Windows, dans PowerShell :",
    copyWindowsTitle: "Copier la commande pour Windows",
    copyStepTitle: (step: number) => `Copier l'étape ${step}`,
    copied: "Commande copiée.",
    copyFailed: "Impossible de copier. Sélectionne la commande et copie-la.",
    guideOpen: "Ouvrir le guide de mise à jour",
    guideMore: "Plus dans le guide de mise à jour",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (une version de test)" : ""}.`,
    showProgress: "Voir la progression",
    showDetails: "Détails",
    dismiss: "Ignorer",

    progressTitle: "Mise à jour en cours",
    waitingForUpdater: (version: string) =>
      `Mise à jour vers ${version} demandée. En attente du démarrage de l'outil de mise à jour…`,
    updating: (version: string) => `Mise à jour vers ${version}…`,
    restarting: "palaia redémarre avec la nouvelle version. Cette page se reconnecte toute seule.",
    phaseRequested: "Demandée",
    phaseInstalling: "Installation de la nouvelle version",
    phaseRestarting: "Redémarrage",
    phaseOf: (step: number, total: number, name: string) =>
      `Étape ${step} sur ${total} : ${name}`,
    lastRunTitle: "Dernière mise à jour",
    done: (version: string) => `Mis à jour vers ${version}.`,
    failed: (version: string) => `La mise à jour vers ${version} n'a pas marché.`,
    rejected: (version: string) => `La mise à jour vers ${version} a été refusée.`,
    stillRunning: (version: string) => `palaia ${version} tourne toujours.`,
    runningNow: (version: string) => `palaia ${version} tourne maintenant.`,
    showLog: "Afficher les dernières lignes du journal",
    reloadTitle: "Une nouvelle version tourne",
    reloadText: "Recharge cette page pour utiliser le tableau de bord de la nouvelle version.",
    reload: "Recharger",

    refusedNoUpdater:
      "Le bouton de mise à jour ne fonctionne pas sur ce serveur, donc palaia ne peut pas s'y mettre à jour elle-même. Utilise plutôt la commande affichée.",
    refusedVersion: "Cette version n'est plus proposée, donc palaia a vérifié à nouveau.",
    refusedRunning: "Une mise à jour est déjà en cours.",
    refusedOther: "La mise à jour n'a pas pu être démarrée.",
  },
  it: {
    title: "Aggiornamenti",
    back: "Impostazioni",
    loading: "Caricamento…",
    loadErrorTitle: "Impossibile caricare le impostazioni di aggiornamento",
    loadErrorText: "palaia non ha risposto. Forse si sta riavviando.",
    retry: "Riprova",

    versionTitle: "Versione",
    running: (version: string) => `palaia ${version}`,
    imageRelease: "Questa installazione proviene da una versione rilasciata.",
    imageBeta: "Questa installazione proviene da una versione di prova.",
    imageEdge: "Questa installazione è una build di sviluppo. Per lei non vengono controllati gli aggiornamenti.",

    channelTitle: "Quali aggiornamenti",
    channelLabel: "Quali aggiornamenti proporre",
    channelStable: "Solo versioni rilasciate",
    channelBeta: "Anche versioni di prova",
    channelStableHint: "Ricevi versioni complete. Consigliato.",
    channelBetaHint:
      "Ricevi anche versioni di prova, che arrivano prima e possono avere ancora qualche spigolo. palaia propone la più recente: l'ultima versione rilasciata o l'ultima versione di prova.",
    channelSaveFailed: "Impossibile cambiare quali aggiornamenti proporre.",

    checkTitle: "Aggiornamento",
    checkNow: "Controlla ora",
    checking: "Controllo…",
    upToDate: "Aggiornato",
    updateAvailable: "Aggiornamento disponibile",
    couldNotCheck: "Controllo non riuscito",
    upToDateText: (version: string) => `palaia ${version} è la versione più recente per questa scelta.`,
    noReleaseYet:
      "Non è ancora stata rilasciata nessuna versione. Scegli «Anche versioni di prova» per ricevere le versioni di prova.",
    nothingPublished: "Non è ancora stato pubblicato nulla.",
    couldNotCheckText: (reason: string) => `palaia non è riuscita a cercare aggiornamenti: ${reason}.`,
    noAnswer: "palaia non ha risposto",
    unknownReason: "nessun motivo indicato",
    availableText: (version: string, isTest: boolean) =>
      isTest ? `La versione ${version} è disponibile (una versione di prova).` : `La versione ${version} è disponibile.`,
    updateNow: "Aggiorna ora",
    updateNowHint:
      "palaia scarica la nuova versione e si riavvia con essa. Ci vogliono alcuni minuti; le tue memorie, impostazioni e connessioni restano.",
    requesting: "Avvio dell'aggiornamento…",
    instructionsTitle: "Come aggiornare",
    copy: "Copia",
    copyTitle: "Copia il comando",
    windowsTitle: "Su Windows, in PowerShell:",
    copyWindowsTitle: "Copia il comando per Windows",
    copyStepTitle: (step: number) => `Copia il passaggio ${step}`,
    copied: "Comando copiato.",
    copyFailed: "Impossibile copiare. Seleziona il comando e copialo.",
    guideOpen: "Apri la guida all'aggiornamento",
    guideMore: "Altro nella guida all'aggiornamento",

    bannerOffer: (current: string, latest: string, isTest: boolean) =>
      `palaia ${current} → ${latest}${isTest ? " (una versione di prova)" : ""}.`,
    showProgress: "Vedi avanzamento",
    showDetails: "Dettagli",
    dismiss: "Nascondi",

    progressTitle: "Aggiornamento in corso",
    waitingForUpdater: (version: string) =>
      `Aggiornamento a ${version} richiesto. In attesa che parta l'updater…`,
    updating: (version: string) => `Aggiornamento a ${version}…`,
    restarting: "palaia si sta riavviando con la nuova versione. Questa pagina si riconnette da sola.",
    phaseRequested: "Richiesto",
    phaseInstalling: "Installazione della nuova versione",
    phaseRestarting: "Riavvio",
    phaseOf: (step: number, total: number, name: string) =>
      `Passo ${step} di ${total}: ${name}`,
    lastRunTitle: "Ultimo aggiornamento",
    done: (version: string) => `Aggiornato a ${version}.`,
    failed: (version: string) => `L'aggiornamento a ${version} non è riuscito.`,
    rejected: (version: string) => `L'aggiornamento a ${version} è stato rifiutato.`,
    stillRunning: (version: string) => `palaia ${version} è ancora in esecuzione.`,
    runningNow: (version: string) => `Ora è in esecuzione palaia ${version}.`,
    showLog: "Mostra le ultime righe del log",
    reloadTitle: "È in esecuzione una nuova versione",
    reloadText: "Ricarica questa pagina per usare la dashboard della nuova versione.",
    reload: "Ricarica",

    refusedNoUpdater:
      "Il pulsante di aggiornamento non funziona su questo server, quindi palaia non può aggiornarsi da sola qui. Usa invece il comando mostrato.",
    refusedVersion: "Quella versione non è più proposta, quindi palaia ha controllato di nuovo.",
    refusedRunning: "Un aggiornamento è già in corso.",
    refusedOther: "Non è stato possibile avviare l'aggiornamento.",
  },
});
