/** Agent rules › Computers (SPEC-710 "On a computer"). See `lib/i18n.ts`. */
import type { AgentFileState } from "../../lib/api/client";
import { defineMessages } from "../../lib/i18n";

export const computersTabMessages = defineMessages("agentRulesComputers", {
  en: {
    intro: "The computers signed in with the palaia program, and what palaia keeps in sync there.",
    loading: "Loading the computers…",
    errorTitle: "Couldn't load the computers",
    errorBody: "palaia didn't answer. The page tries again every few seconds.",
    emptyTitle: "No computer is set up yet",
    emptyBody: "Two steps on each computer whose AI apps should get the rules.",
    stepInstall: "1. Install the palaia program there and sign it in, under Settings › Devices.",
    toDevices: "Open Settings › Devices",
    stepSetup: "2. Then run this on that computer:",
    setupLabel: "On that computer, run:",
    stateStopped: "Stopped",
    stateNotSetUp: "Not set up",
    stateAttention: "Needs attention",
    stateWaiting: "Waiting for approval",
    stateInSync: "In sync",
    lastReport: (ago: string) => `Last report ${ago}`,
    notSetUpBody: "palaia agents setup has not run on this computer yet.",
    stoppedBody:
      "palaia takes out its blocks and hooks there at the next sync and sends nothing more until you resume.",
    resumeNote:
      "After resuming, run palaia agents sync on that computer once: its hooks were taken out while it was stopped. Your own hooks need a new approval there: palaia agents approve.",
    appsTitle: "Apps",
    appMode: (app: string, mode: string, files: boolean) =>
      mode === "file"
        ? `${app}: rules in its file${files ? ", with the agent text" : ""}`
        : `${app}: rules by hook${files ? ", agent text in its file" : ""}`,
    filesCaption: "Files palaia keeps on this computer",
    colFile: "File",
    colApps: "Read by",
    colState: "State",
    level: (level: string): string => (level === "project" ? "In a project" : "On the computer"),
    fileState: (state: AgentFileState) =>
      ({
        in_sync: "In sync",
        changed: "Changed here",
        removed: "Removed here",
        paused: "Paused",
        damaged: "Damaged",
        declined: "Declined",
        error: "Error",
      })[state] ?? state,
    noFiles: "This computer has reported no file yet.",
    changedNote:
      "Someone changed or removed palaia's block in a file on this computer. palaia leaves it as it is until a person there decides: palaia agents resolve takes palaia's version or keeps theirs.",
    waitingTitle: "Hooks waiting for approval",
    waitingLine: (hook: string, app: string) => `${hook} in ${app}`,
    stop: "Stop on this computer",
    stopTitle: (name: string) => `Stop agent rules on ${name}?`,
    stopBody:
      "At its next sync, palaia takes out everything it put there: its blocks in instruction files and its hooks, with your approvals of them. Nothing else on that computer changes.",
    stopConfirm: "Stop on this computer",
    stopped: (name: string) => `palaia stops on ${name} at its next sync.`,
    resume: "Resume",
    resumed: (name: string) => `palaia resumes on ${name} at its next sync.`,
  },
  de: {
    intro: "Die mit dem palaia-Programm angemeldeten Computer und was palaia dort abgleicht.",
    loading: "Computer werden geladen …",
    errorTitle: "Die Computer konnten nicht geladen werden",
    errorBody: "palaia hat nicht geantwortet. Die Seite versucht es alle paar Sekunden erneut.",
    emptyTitle: "Noch kein Computer eingerichtet",
    emptyBody: "Zwei Schritte auf jedem Computer, dessen KI-Apps die Regeln bekommen sollen.",
    stepInstall:
      "1. Installiere dort das palaia-Programm und melde es an, unter Einstellungen › Geräte.",
    toDevices: "Einstellungen › Geräte öffnen",
    stepSetup: "2. Führe dann auf diesem Computer aus:",
    setupLabel: "Auf diesem Computer ausführen:",
    stateStopped: "Gestoppt",
    stateNotSetUp: "Nicht eingerichtet",
    stateAttention: "Braucht Aufmerksamkeit",
    stateWaiting: "Wartet auf Freigabe",
    stateInSync: "Abgeglichen",
    lastReport: (ago: string) => `Letzte Meldung ${ago}`,
    notSetUpBody: "palaia agents setup wurde auf diesem Computer noch nicht ausgeführt.",
    stoppedBody:
      "palaia nimmt dort beim nächsten Abgleich seine Blöcke und Hooks heraus und schickt nichts mehr, bis du fortsetzt.",
    resumeNote:
      "Führe nach dem Fortsetzen einmal palaia agents sync auf diesem Computer aus: Seine Hooks wurden entfernt, solange er gestoppt war. Deine eigenen Hooks musst du dort neu freigeben: palaia agents approve.",
    appsTitle: "Apps",
    appMode: (app: string, mode: string, files: boolean) =>
      mode === "file"
        ? `${app}: Regeln in ihrer Datei${files ? ", mit dem Agent-Text" : ""}`
        : `${app}: Regeln per Hook${files ? ", Agent-Text in ihrer Datei" : ""}`,
    filesCaption: "Dateien, die palaia auf diesem Computer pflegt",
    colFile: "Datei",
    colApps: "Gelesen von",
    colState: "Zustand",
    level: (level: string): string => (level === "project" ? "In einem Projekt" : "Auf dem Computer"),
    fileState: (state: AgentFileState) =>
      ({
        in_sync: "Abgeglichen",
        changed: "Hier geändert",
        removed: "Hier entfernt",
        paused: "Pausiert",
        damaged: "Beschädigt",
        declined: "Abgelehnt",
        error: "Fehler",
      })[state] ?? state,
    noFiles: "Dieser Computer hat noch keine Datei gemeldet.",
    changedNote:
      "Jemand hat palaias Block in einer Datei auf diesem Computer geändert oder entfernt. palaia lässt ihn so, bis jemand dort entscheidet: palaia agents resolve übernimmt palaias Version oder behält die eigene.",
    waitingTitle: "Hooks, die auf Freigabe warten",
    waitingLine: (hook: string, app: string) => `${hook} in ${app}`,
    stop: "Auf diesem Computer stoppen",
    stopTitle: (name: string) => `Agent-Regeln auf ${name} stoppen?`,
    stopBody:
      "Beim nächsten Abgleich nimmt palaia alles heraus, was es dort eingetragen hat: seine Blöcke in Anweisungsdateien und seine Hooks samt deinen Freigaben dafür. Sonst ändert sich auf diesem Computer nichts.",
    stopConfirm: "Auf diesem Computer stoppen",
    stopped: (name: string) => `palaia stoppt auf ${name} beim nächsten Abgleich.`,
    resume: "Fortsetzen",
    resumed: (name: string) => `palaia macht auf ${name} beim nächsten Abgleich weiter.`,
  },
  es: {
    intro: "Los ordenadores con sesión iniciada en el programa palaia y lo que palaia mantiene sincronizado en ellos.",
    loading: "Cargando los ordenadores…",
    errorTitle: "No se pudieron cargar los ordenadores",
    errorBody: "palaia no respondió. La página lo vuelve a intentar cada pocos segundos.",
    emptyTitle: "Todavía no hay ningún ordenador configurado",
    emptyBody: "Dos pasos en cada ordenador cuyas apps de IA deban recibir las reglas.",
    stepInstall:
      "1. Instala allí el programa palaia e inicia sesión con él, en Ajustes › Dispositivos.",
    toDevices: "Abrir Ajustes › Dispositivos",
    stepSetup: "2. Después ejecuta esto en ese ordenador:",
    setupLabel: "En ese ordenador, ejecuta:",
    stateStopped: "Detenido",
    stateNotSetUp: "Sin configurar",
    stateAttention: "Requiere atención",
    stateWaiting: "Esperando aprobación",
    stateInSync: "Sincronizado",
    lastReport: (ago: string) => `Último informe ${ago}`,
    notSetUpBody: "palaia agents setup aún no se ha ejecutado en este ordenador.",
    stoppedBody:
      "palaia quita allí sus bloques y hooks en la próxima sincronización y no envía nada más hasta que lo reanudes.",
    resumeNote:
      "Después de reanudar, ejecuta palaia agents sync una vez en ese ordenador: sus hooks se quitaron mientras estaba detenido. Tus propios hooks necesitan allí una nueva aprobación: palaia agents approve.",
    appsTitle: "Apps",
    appMode: (app: string, mode: string, files: boolean) =>
      mode === "file"
        ? `${app}: reglas en su archivo${files ? ", con el texto para agentes" : ""}`
        : `${app}: reglas por hook${files ? ", texto para agentes en su archivo" : ""}`,
    filesCaption: "Archivos que palaia mantiene en este ordenador",
    colFile: "Archivo",
    colApps: "Lo leen",
    colState: "Estado",
    level: (level: string): string => (level === "project" ? "En un proyecto" : "En el ordenador"),
    fileState: (state: AgentFileState) =>
      ({
        in_sync: "Sincronizado",
        changed: "Cambiado aquí",
        removed: "Quitado aquí",
        paused: "En pausa",
        damaged: "Dañado",
        declined: "Rechazado",
        error: "Error",
      })[state] ?? state,
    noFiles: "Este ordenador aún no ha informado de ningún archivo.",
    changedNote:
      "Alguien cambió o quitó el bloque de palaia en un archivo de este ordenador. palaia lo deja así hasta que alguien allí decida: palaia agents resolve toma la versión de palaia o conserva la suya.",
    waitingTitle: "Hooks esperando aprobación",
    waitingLine: (hook: string, app: string) => `${hook} en ${app}`,
    stop: "Detener en este ordenador",
    stopTitle: (name: string) => `¿Detener las reglas de agentes en ${name}?`,
    stopBody:
      "En su próxima sincronización, palaia quita todo lo que puso allí: sus bloques en los archivos de instrucciones y sus hooks, con tus aprobaciones. Nada más cambia en ese ordenador.",
    stopConfirm: "Detener en este ordenador",
    stopped: (name: string) => `palaia se detiene en ${name} en su próxima sincronización.`,
    resume: "Reanudar",
    resumed: (name: string) => `palaia continúa en ${name} en su próxima sincronización.`,
  },
  fr: {
    intro: "Les ordinateurs connectés avec le programme palaia, et ce que palaia y garde synchronisé.",
    loading: "Chargement des ordinateurs…",
    errorTitle: "Impossible de charger les ordinateurs",
    errorBody: "palaia n'a pas répondu. La page réessaie toutes les quelques secondes.",
    emptyTitle: "Aucun ordinateur n'est encore configuré",
    emptyBody: "Deux étapes sur chaque ordinateur dont les apps d'IA doivent recevoir les règles.",
    stepInstall:
      "1. Installe le programme palaia sur cet ordinateur et connecte-le, dans Réglages › Appareils.",
    toDevices: "Ouvrir Réglages › Appareils",
    stepSetup: "2. Puis lance ceci sur cet ordinateur :",
    setupLabel: "Sur cet ordinateur, lance :",
    stateStopped: "Arrêté",
    stateNotSetUp: "Pas configuré",
    stateAttention: "Demande ton attention",
    stateWaiting: "En attente d'approbation",
    stateInSync: "Synchronisé",
    lastReport: (ago: string) => `Dernier rapport ${ago}`,
    notSetUpBody: "palaia agents setup n'a pas encore été lancé sur cet ordinateur.",
    stoppedBody:
      "palaia y retire ses blocs et ses hooks à la prochaine synchronisation et n'envoie plus rien jusqu'à ce que tu reprennes.",
    resumeNote:
      "Après la reprise, lance une fois palaia agents sync sur cet ordinateur : ses hooks ont été retirés pendant l'arrêt. Tes propres hooks doivent y être approuvés de nouveau : palaia agents approve.",
    appsTitle: "Apps",
    appMode: (app: string, mode: string, files: boolean) =>
      mode === "file"
        ? `${app} : règles dans son fichier${files ? ", avec le texte pour les agents" : ""}`
        : `${app} : règles par hook${files ? ", texte pour les agents dans son fichier" : ""}`,
    filesCaption: "Fichiers que palaia tient à jour sur cet ordinateur",
    colFile: "Fichier",
    colApps: "Lu par",
    colState: "État",
    level: (level: string): string => (level === "project" ? "Dans un projet" : "Sur l'ordinateur"),
    fileState: (state: AgentFileState) =>
      ({
        in_sync: "Synchronisé",
        changed: "Modifié ici",
        removed: "Retiré ici",
        paused: "En pause",
        damaged: "Abîmé",
        declined: "Refusé",
        error: "Erreur",
      })[state] ?? state,
    noFiles: "Cet ordinateur n'a encore signalé aucun fichier.",
    changedNote:
      "Quelqu'un a modifié ou retiré le bloc de palaia dans un fichier de cet ordinateur. palaia le laisse tel quel jusqu'à ce qu'une personne sur place décide : palaia agents resolve reprend la version de palaia ou garde la sienne.",
    waitingTitle: "Hooks en attente d'approbation",
    waitingLine: (hook: string, app: string) => `${hook} dans ${app}`,
    stop: "Arrêter sur cet ordinateur",
    stopTitle: (name: string) => `Arrêter les règles des agents sur ${name} ?`,
    stopBody:
      "À sa prochaine synchronisation, palaia retire tout ce qu'il y a mis : ses blocs dans les fichiers d'instructions et ses hooks, avec tes approbations. Rien d'autre ne change sur cet ordinateur.",
    stopConfirm: "Arrêter sur cet ordinateur",
    stopped: (name: string) => `palaia s'arrête sur ${name} à sa prochaine synchronisation.`,
    resume: "Reprendre",
    resumed: (name: string) => `palaia reprend sur ${name} à sa prochaine synchronisation.`,
  },
  it: {
    intro: "I computer collegati con il programma palaia e ciò che palaia vi tiene sincronizzato.",
    loading: "Caricamento dei computer…",
    errorTitle: "Impossibile caricare i computer",
    errorBody: "palaia non ha risposto. La pagina riprova ogni pochi secondi.",
    emptyTitle: "Ancora nessun computer configurato",
    emptyBody: "Due passi su ogni computer le cui app di AI devono ricevere le regole.",
    stepInstall:
      "1. Installa lì il programma palaia e collegalo, in Impostazioni › Dispositivi.",
    toDevices: "Apri Impostazioni › Dispositivi",
    stepSetup: "2. Poi esegui questo su quel computer:",
    setupLabel: "Su quel computer, esegui:",
    stateStopped: "Fermato",
    stateNotSetUp: "Non configurato",
    stateAttention: "Richiede attenzione",
    stateWaiting: "In attesa di approvazione",
    stateInSync: "Sincronizzato",
    lastReport: (ago: string) => `Ultimo rapporto ${ago}`,
    notSetUpBody: "palaia agents setup non è ancora stato eseguito su questo computer.",
    stoppedBody:
      "palaia toglie lì i suoi blocchi e i suoi hook alla prossima sincronizzazione e non invia altro finché non riprendi.",
    resumeNote:
      "Dopo la ripresa, esegui una volta palaia agents sync su quel computer: i suoi hook sono stati tolti mentre era interrotto. I tuoi hook vanno approvati di nuovo lì: palaia agents approve.",
    appsTitle: "App",
    appMode: (app: string, mode: string, files: boolean) =>
      mode === "file"
        ? `${app}: regole nel suo file${files ? ", con il testo per gli agenti" : ""}`
        : `${app}: regole tramite hook${files ? ", testo per gli agenti nel suo file" : ""}`,
    filesCaption: "File che palaia gestisce su questo computer",
    colFile: "File",
    colApps: "Letto da",
    colState: "Stato",
    level: (level: string): string => (level === "project" ? "In un progetto" : "Sul computer"),
    fileState: (state: AgentFileState) =>
      ({
        in_sync: "Sincronizzato",
        changed: "Modificato qui",
        removed: "Rimosso qui",
        paused: "In pausa",
        damaged: "Danneggiato",
        declined: "Rifiutato",
        error: "Errore",
      })[state] ?? state,
    noFiles: "Questo computer non ha ancora segnalato nessun file.",
    changedNote:
      "Qualcuno ha modificato o rimosso il blocco di palaia in un file di questo computer. palaia lo lascia così finché una persona lì decide: palaia agents resolve prende la versione di palaia o tiene la propria.",
    waitingTitle: "Hook in attesa di approvazione",
    waitingLine: (hook: string, app: string) => `${hook} in ${app}`,
    stop: "Ferma su questo computer",
    stopTitle: (name: string) => `Fermare le regole degli agenti su ${name}?`,
    stopBody:
      "Alla prossima sincronizzazione, palaia toglie tutto ciò che ha messo lì: i suoi blocchi nei file di istruzioni e i suoi hook, con le tue approvazioni. Nient'altro cambia su quel computer.",
    stopConfirm: "Ferma su questo computer",
    stopped: (name: string) => `palaia si ferma su ${name} alla prossima sincronizzazione.`,
    resume: "Riprendi",
    resumed: (name: string) => `palaia riprende su ${name} alla prossima sincronizzazione.`,
  },
});
