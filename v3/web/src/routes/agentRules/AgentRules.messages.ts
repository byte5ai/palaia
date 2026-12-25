/**
 * Agent rules (SPEC-710): the page, its tabs, and what every tab shares —
 * app names, levels, the version history, the agent text editor, and "How
 * each app gets the rules". See `lib/i18n.ts`.
 */
import type { AgentRulesChange } from "../../lib/api/client";
import { defineMessages } from "../../lib/i18n";

const APPS_EN: Record<string, string> = {
  "claude-code-cli": "Claude Code CLI",
  codex: "Codex",
  "gemini-cli": "Gemini CLI",
  antigravity: "Antigravity",
  "claude-desktop": "Claude Desktop",
  "claude-ai": "Claude (web and mobile)",
  chatgpt: "ChatGPT",
  grok: "Grok",
  "lm-studio": "LM Studio",
  generic: "Other apps",
};
const APPS_DE: Record<string, string> = {
  ...APPS_EN,
  "claude-ai": "Claude (Web und Mobil)",
  generic: "Andere Apps",
};
const APPS_ES: Record<string, string> = {
  ...APPS_EN,
  "claude-ai": "Claude (web y móvil)",
  generic: "Otras apps",
};
const APPS_FR: Record<string, string> = {
  ...APPS_EN,
  "claude-ai": "Claude (web et mobile)",
  generic: "Autres apps",
};
const APPS_IT: Record<string, string> = {
  ...APPS_EN,
  "claude-ai": "Claude (web e mobile)",
  generic: "Altre app",
};

export const agentRulesMessages = defineMessages("agentRules", {
  en: {
    title: "Agent rules",
    description: "Rules every AI app follows, kept in one place and handed to each session at its start.",
    tabsLabel: "Agent rules",
    tabRules: "Rules",
    tabProjects: "Projects",
    tabFiles: "Agent files",
    tabHooks: "Hooks",
    tabComputers: "Computers",
    tabApps: "How each app gets the rules",
    loading: "Loading agent rules…",
    off: "Agent rules are turned off on this palaia.",
    errorTitle: "Couldn't load the agent rules",
    errorBody: "palaia didn't answer. Check that it is running, then try again.",
    staleTitle: "These rules may be out of date",
    staleBody:
      "palaia couldn't load the current state again. So that nothing newer is overwritten, changes are off until it loads.",
    staleReload: "Load again",
    needsSignInTitle: "Changing agent rules needs dashboard sign-in",
    needsSignInReason:
      "Rules are instructions to every AI app, and hooks run on your computers, so only the owner, signed in to this dashboard, can change them.",
    appName: (id: string, fallback: string) => APPS_EN[id] ?? fallback,
    everyApp: "Every app",
    levelTitles: ["Every app", "Some apps", "Project", "Project + some apps"],
    levelHints: [
      "Every session of every app gets these.",
      "Only the apps you chose get these.",
      "Every app gets these, but only in that project.",
      "Only the apps you chose get these, and only in that project.",
    ],
    cancel: "Cancel",
    close: "Close",
    save: "Save",
    saving: "Saving…",
    edit: "Edit",
    saved: "Saved.",
    apps: "Apps",
    project: "Project",
    noProjectOption: "No project (everywhere)",
    // The version history.
    history: "History",
    historyTitle: "Earlier versions",
    historyIntro: "Newest first. Restoring a version saves it again as a new version, so nothing is lost.",
    historyLoading: "Loading the earlier versions…",
    historyError: "Couldn't load the earlier versions.",
    historyEmpty: "No earlier version yet.",
    versionLine: (version: number) => `Version ${version}`,
    change: (change: AgentRulesChange, from: number | null) =>
      change === "created"
        ? "Created"
        : change === "edited"
          ? "Changed"
          : change === "removed"
            ? "Removed"
            : `Restored from version ${from ?? "?"}`,
    authorOwner: "Owner",
    authorAdminTool: (connection: string) => `AI app (${connection})`,
    authorImport: (who: string) => `Imported (${who})`,
    current: "Current",
    restore: "Restore",
    restoreLabel: (version: number) => `Restore version ${version}`,
    restored: (version: number) => `Version ${version} restored.`,
    snapshotText: "Text of this version",
    snapshotEmpty: "(empty)",
    // The agent text editor.
    agentTextLabel: "Text",
    agentTextHint: "Markdown, at most 8,000 characters.",
    agentTextSave: "Save text",
    agentTextSaved: "Text saved.",
    agentTextUnsaved: "Not saved yet.",
    agentTextVersion: (version: number, when: string) => `Version ${version}, saved ${when}.`,
    agentTextNever: "Nothing written yet.",
    // How each app gets the rules.
    appsIntro:
      "Where an app reads files on your computer, palaia's hook hands it the rules when a session starts. Other apps get only what palaia can tell them over their connection.",
    appsCaption: "How each app gets the rules",
    colApp: "App",
    colRules: "How the rules reach it",
    colText: "Agent text",
    channelHook:
      "At session start, by palaia's hook (set up with palaia agents setup on each computer).",
    channelInstructions: (digest: boolean): string =>
      digest
        ? "Only through what palaia tells it when it connects (the rules for every app) and the rules_briefing tool. This app reads no files on your computer."
        : "Only through the rules_briefing tool, when the app calls it. Sending the rules when it connects is turned off under Settings on the Rules tab. This app reads no files on your computer.",
    textInFile: "In its instruction file on each computer",
    textNone: "Not delivered: this app reads no file on your computer",
    appsFileNote:
      "On a computer where someone chooses the file instead of the hook, the rules go into palaia's block in that app's instruction file. Each session gets every rule once.",
    // The preview pickers.
    previewApp: "App",
    previewProject: "Project",
    previewError: "Couldn't build the preview.",
  },
  de: {
    title: "Agent-Regeln",
    description: "Regeln, die jede KI-App befolgt, an einem Ort gepflegt und jeder Sitzung zum Start übergeben.",
    tabsLabel: "Agent-Regeln",
    tabRules: "Regeln",
    tabProjects: "Projekte",
    tabFiles: "Agent-Dateien",
    tabHooks: "Hooks",
    tabComputers: "Computer",
    tabApps: "So bekommt jede App die Regeln",
    loading: "Agent-Regeln werden geladen …",
    off: "Agent-Regeln sind in diesem palaia ausgeschaltet.",
    errorTitle: "Die Agent-Regeln konnten nicht geladen werden",
    errorBody: "palaia hat nicht geantwortet. Prüfe, ob es läuft, und versuch es dann noch einmal.",
    staleTitle: "Diese Regeln sind vielleicht nicht mehr aktuell",
    staleBody:
      "palaia konnte den aktuellen Stand nicht neu laden. Damit nichts Neueres überschrieben wird, sind Änderungen aus, bis er geladen ist.",
    staleReload: "Neu laden",
    needsSignInTitle: "Agent-Regeln ändern braucht die Dashboard-Anmeldung",
    needsSignInReason:
      "Regeln sind Anweisungen an jede KI-App, und Hooks laufen auf deinen Computern. Deshalb kann sie nur der Inhaber ändern, angemeldet in diesem Dashboard.",
    appName: (id: string, fallback: string) => APPS_DE[id] ?? fallback,
    everyApp: "Jede App",
    levelTitles: ["Jede App", "Einige Apps", "Projekt", "Projekt + einige Apps"],
    levelHints: [
      "Jede Sitzung jeder App bekommt diese.",
      "Nur die gewählten Apps bekommen diese.",
      "Jede App bekommt diese, aber nur in diesem Projekt.",
      "Nur die gewählten Apps bekommen diese, und nur in diesem Projekt.",
    ],
    cancel: "Abbrechen",
    close: "Schließen",
    save: "Speichern",
    saving: "Wird gespeichert …",
    edit: "Bearbeiten",
    saved: "Gespeichert.",
    apps: "Apps",
    project: "Projekt",
    noProjectOption: "Kein Projekt (überall)",
    history: "Verlauf",
    historyTitle: "Frühere Versionen",
    historyIntro:
      "Neueste zuerst. Wenn du eine Version wiederherstellst, wird sie als neue Version gespeichert, es geht also nichts verloren.",
    historyLoading: "Frühere Versionen werden geladen …",
    historyError: "Die früheren Versionen konnten nicht geladen werden.",
    historyEmpty: "Noch keine frühere Version.",
    versionLine: (version: number) => `Version ${version}`,
    change: (change: AgentRulesChange, from: number | null) =>
      change === "created"
        ? "Angelegt"
        : change === "edited"
          ? "Geändert"
          : change === "removed"
            ? "Entfernt"
            : `Aus Version ${from ?? "?"} wiederhergestellt`,
    authorOwner: "Inhaber",
    authorAdminTool: (connection: string) => `KI-App (${connection})`,
    authorImport: (who: string) => `Importiert (${who})`,
    current: "Aktuell",
    restore: "Wiederherstellen",
    restoreLabel: (version: number) => `Version ${version} wiederherstellen`,
    restored: (version: number) => `Version ${version} wiederhergestellt.`,
    snapshotText: "Text dieser Version",
    snapshotEmpty: "(leer)",
    agentTextLabel: "Text",
    agentTextHint: "Markdown, höchstens 8.000 Zeichen.",
    agentTextSave: "Text speichern",
    agentTextSaved: "Text gespeichert.",
    agentTextUnsaved: "Noch nicht gespeichert.",
    agentTextVersion: (version: number, when: string) => `Version ${version}, gespeichert ${when}.`,
    agentTextNever: "Noch nichts geschrieben.",
    appsIntro:
      "Wo eine App Dateien auf deinem Computer liest, übergibt ihr palaias Hook die Regeln beim Start einer Sitzung. Andere Apps bekommen nur, was palaia ihnen über ihre Verbindung sagen kann.",
    appsCaption: "So bekommt jede App die Regeln",
    colApp: "App",
    colRules: "So erreichen sie die Regeln",
    colText: "Agent-Text",
    channelHook:
      "Beim Sitzungsstart, durch palaias Hook (eingerichtet mit palaia agents setup auf jedem Computer).",
    channelInstructions: (digest: boolean): string =>
      digest
        ? "Nur über das, was palaia ihr beim Verbinden sagt (die Regeln für jede App), und über das Tool rules_briefing. Diese App liest keine Dateien auf deinem Computer."
        : "Nur über das Tool rules_briefing, wenn die App es aufruft. Das Senden der Regeln beim Verbinden ist unter Einstellungen im Tab Regeln ausgeschaltet. Diese App liest keine Dateien auf deinem Computer.",
    textInFile: "In ihrer Anweisungsdatei auf jedem Computer",
    textNone: "Wird nicht geliefert: Diese App liest keine Datei auf deinem Computer",
    appsFileNote:
      "Auf einem Computer, auf dem jemand die Datei statt des Hooks wählt, landen die Regeln in palaias Block in der Anweisungsdatei dieser App. Jede Sitzung bekommt jede Regel genau einmal.",
    previewApp: "App",
    previewProject: "Projekt",
    previewError: "Die Vorschau konnte nicht erstellt werden.",
  },
  es: {
    title: "Reglas de agentes",
    description: "Reglas que sigue cada app de IA, guardadas en un solo sitio y entregadas a cada sesión al empezar.",
    tabsLabel: "Reglas de agentes",
    tabRules: "Reglas",
    tabProjects: "Proyectos",
    tabFiles: "Archivos de agentes",
    tabHooks: "Hooks",
    tabComputers: "Ordenadores",
    tabApps: "Cómo recibe cada app las reglas",
    loading: "Cargando las reglas de agentes…",
    off: "Las reglas de agentes están desactivadas en este palaia.",
    errorTitle: "No se pudieron cargar las reglas de agentes",
    errorBody: "palaia no respondió. Comprueba que está en marcha y vuelve a intentarlo.",
    staleTitle: "Puede que estas reglas no estén al día",
    staleBody:
      "palaia no pudo volver a cargar el estado actual. Para no sobrescribir nada más reciente, los cambios están desactivados hasta que se cargue.",
    staleReload: "Volver a cargar",
    needsSignInTitle: "Cambiar las reglas de agentes requiere iniciar sesión en el panel",
    needsSignInReason:
      "Las reglas son instrucciones para todas las apps de IA y los hooks se ejecutan en tus ordenadores, así que solo el propietario, con sesión iniciada en este panel, puede cambiarlas.",
    appName: (id: string, fallback: string) => APPS_ES[id] ?? fallback,
    everyApp: "Todas las apps",
    levelTitles: ["Todas las apps", "Algunas apps", "Proyecto", "Proyecto + algunas apps"],
    levelHints: [
      "Todas las sesiones de todas las apps las reciben.",
      "Solo las apps que elegiste las reciben.",
      "Todas las apps las reciben, pero solo en ese proyecto.",
      "Solo las apps que elegiste las reciben, y solo en ese proyecto.",
    ],
    cancel: "Cancelar",
    close: "Cerrar",
    save: "Guardar",
    saving: "Guardando…",
    edit: "Editar",
    saved: "Guardado.",
    apps: "Apps",
    project: "Proyecto",
    noProjectOption: "Ningún proyecto (en todas partes)",
    history: "Historial",
    historyTitle: "Versiones anteriores",
    historyIntro:
      "La más reciente primero. Al restaurar una versión se guarda de nuevo como versión nueva, así que no se pierde nada.",
    historyLoading: "Cargando las versiones anteriores…",
    historyError: "No se pudieron cargar las versiones anteriores.",
    historyEmpty: "Todavía no hay versiones anteriores.",
    versionLine: (version: number) => `Versión ${version}`,
    change: (change: AgentRulesChange, from: number | null) =>
      change === "created"
        ? "Creada"
        : change === "edited"
          ? "Cambiada"
          : change === "removed"
            ? "Quitada"
            : `Restaurada desde la versión ${from ?? "?"}`,
    authorOwner: "Propietario",
    authorAdminTool: (connection: string) => `App de IA (${connection})`,
    authorImport: (who: string) => `Importada (${who})`,
    current: "Actual",
    restore: "Restaurar",
    restoreLabel: (version: number) => `Restaurar la versión ${version}`,
    restored: (version: number) => `Versión ${version} restaurada.`,
    snapshotText: "Texto de esta versión",
    snapshotEmpty: "(vacío)",
    agentTextLabel: "Texto",
    agentTextHint: "Markdown, como máximo 8.000 caracteres.",
    agentTextSave: "Guardar texto",
    agentTextSaved: "Texto guardado.",
    agentTextUnsaved: "Todavía sin guardar.",
    agentTextVersion: (version: number, when: string) => `Versión ${version}, guardada ${when}.`,
    agentTextNever: "Todavía no hay nada escrito.",
    appsIntro:
      "Cuando una app lee archivos en tu ordenador, el hook de palaia le entrega las reglas al empezar una sesión. Las demás apps solo reciben lo que palaia puede decirles a través de su conexión.",
    appsCaption: "Cómo recibe cada app las reglas",
    colApp: "App",
    colRules: "Cómo le llegan las reglas",
    colText: "Texto para agentes",
    channelHook:
      "Al empezar la sesión, mediante el hook de palaia (se configura con palaia agents setup en cada ordenador).",
    channelInstructions: (digest: boolean): string =>
      digest
        ? "Solo a través de lo que palaia le dice al conectarse (las reglas para todas las apps) y de la herramienta rules_briefing. Esta app no lee archivos en tu ordenador."
        : "Solo a través de la herramienta rules_briefing, cuando la app la llama. El envío de las reglas al conectarse está desactivado en Ajustes, en la pestaña Reglas. Esta app no lee archivos en tu ordenador.",
    textInFile: "En su archivo de instrucciones en cada ordenador",
    textNone: "No se entrega: esta app no lee ningún archivo en tu ordenador",
    appsFileNote:
      "En un ordenador donde alguien elige el archivo en lugar del hook, las reglas van al bloque de palaia en el archivo de instrucciones de esa app. Cada sesión recibe cada regla una sola vez.",
    previewApp: "App",
    previewProject: "Proyecto",
    previewError: "No se pudo crear la vista previa.",
  },
  fr: {
    title: "Règles des agents",
    description: "Les règles que suit chaque app d'IA, gérées à un seul endroit et remises à chaque session dès son début.",
    tabsLabel: "Règles des agents",
    tabRules: "Règles",
    tabProjects: "Projets",
    tabFiles: "Fichiers des agents",
    tabHooks: "Hooks",
    tabComputers: "Ordinateurs",
    tabApps: "Comment chaque app reçoit les règles",
    loading: "Chargement des règles des agents…",
    off: "Les règles des agents sont désactivées sur ce palaia.",
    errorTitle: "Impossible de charger les règles des agents",
    errorBody: "palaia n'a pas répondu. Vérifie qu'il tourne, puis réessaie.",
    staleTitle: "Ces règles ne sont peut-être plus à jour",
    staleBody:
      "palaia n'a pas pu recharger l'état actuel. Pour ne rien écraser de plus récent, les modifications sont désactivées jusqu'à ce qu'il soit chargé.",
    staleReload: "Recharger",
    needsSignInTitle: "Modifier les règles des agents demande la connexion au tableau de bord",
    needsSignInReason:
      "Les règles sont des instructions pour chaque app d'IA, et les hooks s'exécutent sur tes ordinateurs : seul le propriétaire, connecté à ce tableau de bord, peut les modifier.",
    appName: (id: string, fallback: string) => APPS_FR[id] ?? fallback,
    everyApp: "Toutes les apps",
    levelTitles: ["Toutes les apps", "Certaines apps", "Projet", "Projet + certaines apps"],
    levelHints: [
      "Chaque session de chaque app les reçoit.",
      "Seules les apps que tu as choisies les reçoivent.",
      "Chaque app les reçoit, mais seulement dans ce projet.",
      "Seules les apps choisies les reçoivent, et seulement dans ce projet.",
    ],
    cancel: "Annuler",
    close: "Fermer",
    save: "Enregistrer",
    saving: "Enregistrement…",
    edit: "Modifier",
    saved: "Enregistré.",
    apps: "Apps",
    project: "Projet",
    noProjectOption: "Aucun projet (partout)",
    history: "Historique",
    historyTitle: "Versions précédentes",
    historyIntro:
      "La plus récente d'abord. Restaurer une version l'enregistre à nouveau comme nouvelle version : rien n'est perdu.",
    historyLoading: "Chargement des versions précédentes…",
    historyError: "Impossible de charger les versions précédentes.",
    historyEmpty: "Pas encore de version précédente.",
    versionLine: (version: number) => `Version ${version}`,
    change: (change: AgentRulesChange, from: number | null) =>
      change === "created"
        ? "Créée"
        : change === "edited"
          ? "Modifiée"
          : change === "removed"
            ? "Retirée"
            : `Restaurée depuis la version ${from ?? "?"}`,
    authorOwner: "Propriétaire",
    authorAdminTool: (connection: string) => `App d'IA (${connection})`,
    authorImport: (who: string) => `Importée (${who})`,
    current: "Actuelle",
    restore: "Restaurer",
    restoreLabel: (version: number) => `Restaurer la version ${version}`,
    restored: (version: number) => `Version ${version} restaurée.`,
    snapshotText: "Texte de cette version",
    snapshotEmpty: "(vide)",
    agentTextLabel: "Texte",
    agentTextHint: "Markdown, 8 000 caractères au plus.",
    agentTextSave: "Enregistrer le texte",
    agentTextSaved: "Texte enregistré.",
    agentTextUnsaved: "Pas encore enregistré.",
    agentTextVersion: (version: number, when: string) => `Version ${version}, enregistrée ${when}.`,
    agentTextNever: "Rien d'écrit pour l'instant.",
    appsIntro:
      "Quand une app lit des fichiers sur ton ordinateur, le hook de palaia lui remet les règles au début d'une session. Les autres apps ne reçoivent que ce que palaia peut leur dire par leur connexion.",
    appsCaption: "Comment chaque app reçoit les règles",
    colApp: "App",
    colRules: "Comment les règles lui parviennent",
    colText: "Texte pour les agents",
    channelHook:
      "Au début de la session, par le hook de palaia (mis en place avec palaia agents setup sur chaque ordinateur).",
    channelInstructions: (digest: boolean): string =>
      digest
        ? "Seulement par ce que palaia lui dit à la connexion (les règles pour toutes les apps) et par l'outil rules_briefing. Cette app ne lit aucun fichier sur ton ordinateur."
        : "Seulement par l'outil rules_briefing, quand l'app l'appelle. L'envoi des règles à la connexion est désactivé dans Réglages, onglet Règles. Cette app ne lit aucun fichier sur ton ordinateur.",
    textInFile: "Dans son fichier d'instructions sur chaque ordinateur",
    textNone: "Non remis : cette app ne lit aucun fichier sur ton ordinateur",
    appsFileNote:
      "Sur un ordinateur où quelqu'un choisit le fichier plutôt que le hook, les règles vont dans le bloc de palaia du fichier d'instructions de cette app. Chaque session reçoit chaque règle une seule fois.",
    previewApp: "App",
    previewProject: "Projet",
    previewError: "Impossible de créer l'aperçu.",
  },
  it: {
    title: "Regole degli agenti",
    description: "Le regole che ogni app di AI segue, gestite in un solo posto e consegnate a ogni sessione all'avvio.",
    tabsLabel: "Regole degli agenti",
    tabRules: "Regole",
    tabProjects: "Progetti",
    tabFiles: "File degli agenti",
    tabHooks: "Hook",
    tabComputers: "Computer",
    tabApps: "Come ogni app riceve le regole",
    loading: "Caricamento delle regole degli agenti…",
    off: "Le regole degli agenti sono disattivate su questo palaia.",
    errorTitle: "Impossibile caricare le regole degli agenti",
    errorBody: "palaia non ha risposto. Controlla che sia in funzione, poi riprova.",
    staleTitle: "Queste regole potrebbero non essere aggiornate",
    staleBody:
      "palaia non è riuscito a ricaricare lo stato attuale. Per non sovrascrivere nulla di più recente, le modifiche sono disattivate finché non viene caricato.",
    staleReload: "Ricarica",
    needsSignInTitle: "Per cambiare le regole degli agenti serve l'accesso alla dashboard",
    needsSignInReason:
      "Le regole sono istruzioni per ogni app di AI e gli hook vengono eseguiti sui tuoi computer, quindi solo il proprietario, con l'accesso alla dashboard, può cambiarle.",
    appName: (id: string, fallback: string) => APPS_IT[id] ?? fallback,
    everyApp: "Tutte le app",
    levelTitles: ["Tutte le app", "Alcune app", "Progetto", "Progetto + alcune app"],
    levelHints: [
      "Ogni sessione di ogni app le riceve.",
      "Solo le app che hai scelto le ricevono.",
      "Ogni app le riceve, ma solo in quel progetto.",
      "Solo le app che hai scelto le ricevono, e solo in quel progetto.",
    ],
    cancel: "Annulla",
    close: "Chiudi",
    save: "Salva",
    saving: "Salvataggio…",
    edit: "Modifica",
    saved: "Salvato.",
    apps: "App",
    project: "Progetto",
    noProjectOption: "Nessun progetto (ovunque)",
    history: "Cronologia",
    historyTitle: "Versioni precedenti",
    historyIntro:
      "Dalla più recente. Ripristinare una versione la salva di nuovo come versione nuova, quindi non si perde nulla.",
    historyLoading: "Caricamento delle versioni precedenti…",
    historyError: "Impossibile caricare le versioni precedenti.",
    historyEmpty: "Ancora nessuna versione precedente.",
    versionLine: (version: number) => `Versione ${version}`,
    change: (change: AgentRulesChange, from: number | null) =>
      change === "created"
        ? "Creata"
        : change === "edited"
          ? "Modificata"
          : change === "removed"
            ? "Rimossa"
            : `Ripristinata dalla versione ${from ?? "?"}`,
    authorOwner: "Proprietario",
    authorAdminTool: (connection: string) => `App di AI (${connection})`,
    authorImport: (who: string) => `Importata (${who})`,
    current: "Attuale",
    restore: "Ripristina",
    restoreLabel: (version: number) => `Ripristina la versione ${version}`,
    restored: (version: number) => `Versione ${version} ripristinata.`,
    snapshotText: "Testo di questa versione",
    snapshotEmpty: "(vuoto)",
    agentTextLabel: "Testo",
    agentTextHint: "Markdown, al massimo 8.000 caratteri.",
    agentTextSave: "Salva il testo",
    agentTextSaved: "Testo salvato.",
    agentTextUnsaved: "Non ancora salvato.",
    agentTextVersion: (version: number, when: string) => `Versione ${version}, salvata ${when}.`,
    agentTextNever: "Ancora niente di scritto.",
    appsIntro:
      "Quando un'app legge file sul tuo computer, l'hook di palaia le consegna le regole all'avvio di una sessione. Le altre app ricevono solo ciò che palaia può dire loro tramite la connessione.",
    appsCaption: "Come ogni app riceve le regole",
    colApp: "App",
    colRules: "Come le arrivano le regole",
    colText: "Testo per gli agenti",
    channelHook:
      "All'avvio della sessione, tramite l'hook di palaia (configurato con palaia agents setup su ogni computer).",
    channelInstructions: (digest: boolean): string =>
      digest
        ? "Solo tramite ciò che palaia le dice quando si collega (le regole per tutte le app) e lo strumento rules_briefing. Questa app non legge file sul tuo computer."
        : "Solo tramite lo strumento rules_briefing, quando l'app lo chiama. L'invio delle regole al collegamento è disattivato in Impostazioni, nella scheda Regole. Questa app non legge file sul tuo computer.",
    textInFile: "Nel suo file di istruzioni su ogni computer",
    textNone: "Non consegnato: questa app non legge file sul tuo computer",
    appsFileNote:
      "Su un computer dove qualcuno sceglie il file invece dell'hook, le regole finiscono nel blocco di palaia del file di istruzioni di quell'app. Ogni sessione riceve ogni regola una sola volta.",
    previewApp: "App",
    previewProject: "Progetto",
    previewError: "Impossibile creare l'anteprima.",
  },
});
