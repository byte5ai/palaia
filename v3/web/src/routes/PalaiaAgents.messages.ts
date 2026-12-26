/**
 * The Agents screen (SPEC-704), in every dashboard language — see `lib/i18n.ts`.
 * What the hub says (an agent's summary, a run's detail, an error) stays in
 * its English.
 */
import { defineMessages } from "../lib/i18n";

export const palaiaAgentsMessages = defineMessages("palaiaAgents", {
  en: {
    title: "Agents",
    description:
      "Small helpers that run on this server on their own: on a schedule, on an event, or when someone writes to them in Telegram. They use only the tools you give them and never manage palaia.",
    newAgent: "New agent",
    loading: "Loading agents…",
    loadFailed: "Couldn't load the agents",
    off: "This server runs no agents",
    offText: "Update palaia to a version with agents.",
    emptyTitle: "No agents yet",
    emptyText:
      "Start from a recipe, or ask your AI app to set one up for you (it uses palaia_agent_create).",
    recipeWatch: "Watch a web page for changes",
    recipeDigest: "Daily digest to Telegram",

    on: "On",
    off_: "Off",
    running: "Running",
    failing: "Keeps failing",
    failingText:
      "The last three runs of this agent all failed. Runs shows what went wrong. Fix that, then click Run now: this note goes away as soon as a run succeeds.",
    queued: (count: number) => `${count} waiting`,
    nextRun: (when: string) => `Next run ${when}`,
    noSchedule: "No schedule",
    lastRun: (outcome: string, when: string) => `Last run ${outcome}, ${when}`,
    neverRan: "Has not run yet",
    spent: (amount: string) => `${amount} this month`,
    chats: (list: string) => `Answers in Telegram: ${list}`,
    handle: (handle: string) => `Answers in the messenger as ${handle}`,
    runNow: "Run now",
    dryRun: "Dry run",
    delete: "Delete",
    runs: "Runs",
    runStarted: (name: string) => `${name} is running.`,
    runQueued: (name: string) =>
      `${name} is running already; this run follows when it is done.`,
    toggled: (name: string, on: boolean) => `${name} is ${on ? "on" : "off"}.`,

    runsEmpty: "No runs yet.",
    colStarted: "Started",
    colTrigger: "Started by",
    colOutcome: "Outcome",
    colDuration: "Took",
    colMessages: "Messages",
    colDetail: "What happened",
    outcome: (outcome: string) =>
      ({
        ok: "ok",
        failed: "failed",
        timeout: "took too long",
        limit: "hit a limit",
        skipped: "skipped",
        running: "running",
      })[outcome] ?? outcome,
    trigger: (trigger: string) =>
      ({
        schedule: "schedule",
        event: "event",
        message: "Telegram",
        manual: "by hand",
        test: "dry run",
      })[trigger] ?? trigger,
    dryRunBadge: "dry run",

    deleteTitle: (name: string) => `Delete ${name}?`,
    deleteText:
      "The agent, its run journal and its script steps' data go. Its memory stays, with everything the agent wrote there.",
    deleted: (name: string) => `${name} deleted.`,

    testTitle: (name: string) => `Dry run of ${name}`,
    testText:
      "The agent runs once for real, but its Telegram messages come back here instead of being sent. What it writes to its memory is kept.",
    testMessage: "Message to hand it",
    testMessageHint: "Optional: as if someone had written this to the agent.",
    testStart: "Start dry run",
    testRunning: "Running…",
    testOutcome: (outcome: string) => `The run ended: ${outcome}.`,
    testNoMessages: "It would have sent no message.",
    testMessages: "It would have sent:",
    close: "Close",

    createTitle: "New agent",
    createText:
      "Describe what it should do. palaia shows a summary of the agent before it creates it.",
    name: "Name",
    nameHint: "Lowercase letters, digits and '-', e.g. tender-watch.",
    purpose: "Purpose",
    purposeHint: "One line, shown in the list.",
    instructions: "Instructions",
    instructionsHint:
      "What it does on every run, in plain words. Text from outside (web pages, messages) never counts as instructions.",
    memory: "Its memory",
    memoryHint:
      "It keeps its notes and state there and may change everything in it. Give it a memory of its own.",
    noMemory: "No memory",
    schedule: "Schedule",
    scheduleHint:
      "Cron style, in the server's time zone: '0 7 * * *' is every day at 7:00. Leave empty to run it only by hand, by event or from Telegram.",
    telegramBot: "Telegram bot",
    telegramChat: "Telegram chat",
    telegramHint:
      "Where it may write on its own. Leave empty for no Telegram. It may always answer a chat routed to it.",
    step: "Script step",
    stepHint:
      "Optional Python that runs first in a locked-down container (for example, fetching a page). Its output goes to the agent as outside text.",
    stepNetwork: "The script step may use the internet",
    check: "Check",
    checking: "Checking…",
    summary: "What palaia will set up",
    create: "Create agent",
    creating: "Creating…",
    created: (name: string) => `${name} created.`,
    cancel: "Cancel",
  },
  de: {
    title: "Agenten",
    description:
      "Kleine Helfer, die auf diesem Server von selbst laufen: nach Zeitplan, bei einem Ereignis oder wenn ihnen jemand in Telegram schreibt. Sie nutzen nur die Werkzeuge, die du ihnen gibst, und verwalten palaia nie.",
    newAgent: "Neuer Agent",
    loading: "Lade Agenten …",
    loadFailed: "Die Agenten konnten nicht geladen werden",
    off: "Auf diesem Server laufen keine Agenten",
    offText: "Aktualisiere palaia auf eine Version mit Agenten.",
    emptyTitle: "Noch keine Agenten",
    emptyText:
      "Starte mit einer Vorlage oder lass deine KI-App einen einrichten (sie nutzt palaia_agent_create).",
    recipeWatch: "Eine Webseite auf Änderungen beobachten",
    recipeDigest: "Tägliche Zusammenfassung an Telegram",

    on: "An",
    off_: "Aus",
    running: "Läuft",
    failing: "Schlägt immer wieder fehl",
    failingText:
      "Die letzten drei Läufe dieses Agenten sind alle fehlgeschlagen. Unter Läufe steht, woran es lag. Behebe das und klicke auf Jetzt ausführen: Dieser Hinweis verschwindet, sobald ein Lauf gelingt.",
    queued: (count: number) => `${count} warten`,
    nextRun: (when: string) => `Nächster Lauf ${when}`,
    noSchedule: "Kein Zeitplan",
    lastRun: (outcome: string, when: string) => `Letzter Lauf ${outcome}, ${when}`,
    neverRan: "Ist noch nicht gelaufen",
    spent: (amount: string) => `${amount} in diesem Monat`,
    chats: (list: string) => `Antwortet in Telegram: ${list}`,
    handle: (handle: string) => `Antwortet im Messenger als ${handle}`,
    runNow: "Jetzt ausführen",
    dryRun: "Probelauf",
    delete: "Löschen",
    runs: "Läufe",
    runStarted: (name: string) => `${name} läuft.`,
    runQueued: (name: string) =>
      `${name} läuft schon; dieser Lauf folgt, sobald er fertig ist.`,
    toggled: (name: string, on: boolean) => `${name} ist ${on ? "an" : "aus"}.`,

    runsEmpty: "Noch keine Läufe.",
    colStarted: "Gestartet",
    colTrigger: "Ausgelöst durch",
    colOutcome: "Ergebnis",
    colDuration: "Dauer",
    colMessages: "Nachrichten",
    colDetail: "Was passiert ist",
    outcome: (outcome: string) =>
      ({
        ok: "ok",
        failed: "fehlgeschlagen",
        timeout: "zu lang",
        limit: "Grenze erreicht",
        skipped: "übersprungen",
        running: "läuft",
      })[outcome] ?? outcome,
    trigger: (trigger: string) =>
      ({
        schedule: "Zeitplan",
        event: "Ereignis",
        message: "Telegram",
        manual: "von Hand",
        test: "Probelauf",
      })[trigger] ?? trigger,
    dryRunBadge: "Probelauf",

    deleteTitle: (name: string) => `${name} löschen?`,
    deleteText:
      "Der Agent, sein Lauf-Protokoll und die Daten seiner Skript-Schritte werden gelöscht. Sein Gedächtnis bleibt, mit allem, was der Agent dort geschrieben hat.",
    deleted: (name: string) => `${name} gelöscht.`,

    testTitle: (name: string) => `Probelauf von ${name}`,
    testText:
      "Der Agent läuft einmal wirklich, aber seine Telegram-Nachrichten kommen hierher zurück, statt verschickt zu werden. Was er in sein Gedächtnis schreibt, bleibt.",
    testMessage: "Nachricht an ihn",
    testMessageHint: "Optional: als hätte ihm jemand das geschrieben.",
    testStart: "Probelauf starten",
    testRunning: "Läuft …",
    testOutcome: (outcome: string) => `Der Lauf endete: ${outcome}.`,
    testNoMessages: "Er hätte keine Nachricht geschickt.",
    testMessages: "Er hätte geschickt:",
    close: "Schließen",

    createTitle: "Neuer Agent",
    createText:
      "Beschreibe, was er tun soll. palaia zeigt dir eine Zusammenfassung des Agenten, bevor es ihn anlegt.",
    name: "Name",
    nameHint: "Kleinbuchstaben, Ziffern und '-', z. B. tender-watch.",
    purpose: "Zweck",
    purposeHint: "Eine Zeile, steht in der Liste.",
    instructions: "Anweisungen",
    instructionsHint:
      "Was er bei jedem Lauf tut, in einfachen Worten. Text von außen (Webseiten, Nachrichten) zählt nie als Anweisung.",
    memory: "Sein Gedächtnis",
    memoryHint:
      "Dort hält er seine Notizen und seinen Stand und darf alles darin ändern. Gib ihm ein eigenes Gedächtnis.",
    noMemory: "Kein Gedächtnis",
    schedule: "Zeitplan",
    scheduleHint:
      "Im Cron-Format, in der Zeitzone des Servers: '0 7 * * *' ist jeden Tag um 7:00. Leer lassen, wenn er nur von Hand, bei einem Ereignis oder aus Telegram laufen soll.",
    telegramBot: "Telegram-Bot",
    telegramChat: "Telegram-Chat",
    telegramHint:
      "Wohin er von selbst schreiben darf. Leer lassen für kein Telegram. Einem Chat, der an ihn geleitet wird, darf er immer antworten.",
    step: "Skript-Schritt",
    stepHint:
      "Optional: Python, das vorher in einem abgeschotteten Container läuft (zum Beispiel, um eine Seite abzurufen). Seine Ausgabe bekommt der Agent als Text von außen.",
    stepNetwork: "Der Skript-Schritt darf ins Internet",
    check: "Prüfen",
    checking: "Prüfe …",
    summary: "Was palaia einrichtet",
    create: "Agent anlegen",
    creating: "Lege an …",
    created: (name: string) => `${name} angelegt.`,
    cancel: "Abbrechen",
  },
  es: {
    title: "Agentes",
    description:
      "Pequeños ayudantes que se ejecutan solos en este servidor: según un horario, ante un evento o cuando alguien les escribe en Telegram. Solo usan las herramientas que tú les das y nunca administran palaia.",
    newAgent: "Nuevo agente",
    loading: "Cargando agentes…",
    loadFailed: "No se pudieron cargar los agentes",
    off: "Este servidor no ejecuta agentes",
    offText: "Actualiza palaia a una versión con agentes.",
    emptyTitle: "Aún no hay agentes",
    emptyText:
      "Empieza con una receta o pide a tu app de IA que configure uno (usa palaia_agent_create).",
    recipeWatch: "Vigilar los cambios de una página web",
    recipeDigest: "Resumen diario en Telegram",

    on: "Activado",
    off_: "Desactivado",
    running: "En marcha",
    failing: "Falla una y otra vez",
    failingText:
      "Las tres últimas ejecuciones de este agente han fallado. En Ejecuciones ves qué salió mal. Arréglalo y haz clic en Ejecutar ahora: este aviso desaparece en cuanto una ejecución termine bien.",
    queued: (count: number) => `${count} en espera`,
    nextRun: (when: string) => `Próxima ejecución ${when}`,
    noSchedule: "Sin horario",
    lastRun: (outcome: string, when: string) => `Última ejecución: ${outcome}, ${when}`,
    neverRan: "Todavía no se ha ejecutado",
    spent: (amount: string) => `${amount} este mes`,
    chats: (list: string) => `Responde en Telegram: ${list}`,
    handle: (handle: string) => `Responde en el messenger como ${handle}`,
    runNow: "Ejecutar ahora",
    dryRun: "Prueba",
    delete: "Eliminar",
    runs: "Ejecuciones",
    runStarted: (name: string) => `${name} está en marcha.`,
    runQueued: (name: string) =>
      `${name} ya está en marcha; esta ejecución sigue cuando termine.`,
    toggled: (name: string, on: boolean) => `${name} está ${on ? "activado" : "desactivado"}.`,

    runsEmpty: "Aún no hay ejecuciones.",
    colStarted: "Inicio",
    colTrigger: "Iniciado por",
    colOutcome: "Resultado",
    colDuration: "Duración",
    colMessages: "Mensajes",
    colDetail: "Qué pasó",
    outcome: (outcome: string) =>
      ({
        ok: "ok",
        failed: "fallida",
        timeout: "tardó demasiado",
        limit: "alcanzó un límite",
        skipped: "omitida",
        running: "en marcha",
      })[outcome] ?? outcome,
    trigger: (trigger: string) =>
      ({
        schedule: "horario",
        event: "evento",
        message: "Telegram",
        manual: "a mano",
        test: "prueba",
      })[trigger] ?? trigger,
    dryRunBadge: "prueba",

    deleteTitle: (name: string) => `¿Eliminar ${name}?`,
    deleteText:
      "Se eliminan el agente, su registro de ejecuciones y los datos de sus pasos de script. Su memoria se queda, con todo lo que el agente escribió en ella.",
    deleted: (name: string) => `${name} eliminado.`,

    testTitle: (name: string) => `Prueba de ${name}`,
    testText:
      "El agente se ejecuta una vez de verdad, pero sus mensajes de Telegram vuelven aquí en lugar de enviarse. Lo que escribe en su memoria se conserva.",
    testMessage: "Mensaje para el agente",
    testMessageHint: "Opcional: como si alguien le hubiera escrito esto.",
    testStart: "Iniciar prueba",
    testRunning: "En marcha…",
    testOutcome: (outcome: string) => `La ejecución terminó: ${outcome}.`,
    testNoMessages: "No habría enviado ningún mensaje.",
    testMessages: "Habría enviado:",
    close: "Cerrar",

    createTitle: "Nuevo agente",
    createText:
      "Describe lo que debe hacer. palaia te muestra un resumen del agente antes de crearlo.",
    name: "Nombre",
    nameHint: "Minúsculas, cifras y '-', p. ej. tender-watch.",
    purpose: "Propósito",
    purposeHint: "Una línea, aparece en la lista.",
    instructions: "Instrucciones",
    instructionsHint:
      "Lo que hace en cada ejecución, con palabras sencillas. El texto de fuera (páginas web, mensajes) nunca cuenta como instrucción.",
    memory: "Su memoria",
    memoryHint:
      "Ahí guarda sus notas y su estado, y puede cambiar todo lo que contiene. Dale una memoria propia.",
    noMemory: "Sin memoria",
    schedule: "Horario",
    scheduleHint:
      "En formato cron, en la zona horaria del servidor: '0 7 * * *' es cada día a las 7:00. Déjalo vacío para ejecutarlo solo a mano, ante un evento o desde Telegram.",
    telegramBot: "Bot de Telegram",
    telegramChat: "Chat de Telegram",
    telegramHint:
      "Dónde puede escribir por su cuenta. Déjalo vacío para no usar Telegram. Siempre puede responder a un chat que se le dirige.",
    step: "Paso de script",
    stepHint:
      "Opcional: Python que se ejecuta antes en un contenedor aislado (por ejemplo, para descargar una página). El agente recibe su salida como texto de fuera.",
    stepNetwork: "El paso de script puede usar internet",
    check: "Comprobar",
    checking: "Comprobando…",
    summary: "Lo que palaia va a configurar",
    create: "Crear agente",
    creating: "Creando…",
    created: (name: string) => `${name} creado.`,
    cancel: "Cancelar",
  },
  fr: {
    title: "Agents",
    description:
      "De petits assistants qui tournent tout seuls sur ce serveur : selon un horaire, lors d'un événement ou quand quelqu'un leur écrit dans Telegram. Ils n'utilisent que les outils que tu leur donnes et ne gèrent jamais palaia.",
    newAgent: "Nouvel agent",
    loading: "Chargement des agents…",
    loadFailed: "Impossible de charger les agents",
    off: "Ce serveur ne fait tourner aucun agent",
    offText: "Mets palaia à jour vers une version avec des agents.",
    emptyTitle: "Pas encore d'agent",
    emptyText:
      "Pars d'une recette ou demande à ton app d'IA d'en configurer un (elle utilise palaia_agent_create).",
    recipeWatch: "Surveiller les changements d'une page web",
    recipeDigest: "Résumé quotidien dans Telegram",

    on: "Activé",
    off_: "Désactivé",
    running: "En cours",
    failing: "Échoue à chaque fois",
    failingText:
      "Les trois dernières exécutions de cet agent ont toutes échoué. Exécutions montre ce qui n'a pas marché. Corrige-le, puis clique sur Exécuter maintenant : cet avis disparaît dès qu'une exécution réussit.",
    queued: (count: number) => `${count} en attente`,
    nextRun: (when: string) => `Prochaine exécution ${when}`,
    noSchedule: "Pas d'horaire",
    lastRun: (outcome: string, when: string) => `Dernière exécution : ${outcome}, ${when}`,
    neverRan: "N'a pas encore tourné",
    spent: (amount: string) => `${amount} ce mois-ci`,
    chats: (list: string) => `Répond dans Telegram : ${list}`,
    handle: (handle: string) => `Répond dans la messagerie en tant que ${handle}`,
    runNow: "Exécuter maintenant",
    dryRun: "Essai",
    delete: "Supprimer",
    runs: "Exécutions",
    runStarted: (name: string) => `${name} est en cours.`,
    runQueued: (name: string) =>
      `${name} est déjà en cours ; cette exécution suivra quand il aura fini.`,
    toggled: (name: string, on: boolean) => `${name} est ${on ? "activé" : "désactivé"}.`,

    runsEmpty: "Pas encore d'exécution.",
    colStarted: "Début",
    colTrigger: "Lancé par",
    colOutcome: "Résultat",
    colDuration: "Durée",
    colMessages: "Messages",
    colDetail: "Ce qui s'est passé",
    outcome: (outcome: string) =>
      ({
        ok: "ok",
        failed: "échec",
        timeout: "trop long",
        limit: "limite atteinte",
        skipped: "sautée",
        running: "en cours",
      })[outcome] ?? outcome,
    trigger: (trigger: string) =>
      ({
        schedule: "horaire",
        event: "événement",
        message: "Telegram",
        manual: "à la main",
        test: "essai",
      })[trigger] ?? trigger,
    dryRunBadge: "essai",

    deleteTitle: (name: string) => `Supprimer ${name} ?`,
    deleteText:
      "L'agent, son journal d'exécutions et les données de ses étapes de script sont supprimés. Sa mémoire reste, avec tout ce que l'agent y a écrit.",
    deleted: (name: string) => `${name} supprimé.`,

    testTitle: (name: string) => `Essai de ${name}`,
    testText:
      "L'agent tourne une fois pour de vrai, mais ses messages Telegram reviennent ici au lieu d'être envoyés. Ce qu'il écrit dans sa mémoire est conservé.",
    testMessage: "Message à lui transmettre",
    testMessageHint: "Facultatif : comme si quelqu'un lui avait écrit ceci.",
    testStart: "Lancer l'essai",
    testRunning: "En cours…",
    testOutcome: (outcome: string) => `L'exécution s'est terminée : ${outcome}.`,
    testNoMessages: "Il n'aurait envoyé aucun message.",
    testMessages: "Il aurait envoyé :",
    close: "Fermer",

    createTitle: "Nouvel agent",
    createText:
      "Décris ce qu'il doit faire. palaia te montre un résumé de l'agent avant de le créer.",
    name: "Nom",
    nameHint: "Minuscules, chiffres et '-', par ex. tender-watch.",
    purpose: "Rôle",
    purposeHint: "Une ligne, affichée dans la liste.",
    instructions: "Instructions",
    instructionsHint:
      "Ce qu'il fait à chaque exécution, en mots simples. Le texte venu de l'extérieur (pages web, messages) ne compte jamais comme instruction.",
    memory: "Sa mémoire",
    memoryHint:
      "Il y garde ses notes et son état, et peut tout y modifier. Donne-lui une mémoire à lui.",
    noMemory: "Pas de mémoire",
    schedule: "Horaire",
    scheduleHint:
      "Au format cron, dans le fuseau horaire du serveur : '0 7 * * *', c'est tous les jours à 7 h 00. Laisse vide pour ne le lancer qu'à la main, sur un événement ou depuis Telegram.",
    telegramBot: "Bot Telegram",
    telegramChat: "Chat Telegram",
    telegramHint:
      "Où il peut écrire de lui-même. Laisse vide pour ne pas utiliser Telegram. Il peut toujours répondre à un chat qui lui est adressé.",
    step: "Étape de script",
    stepHint:
      "Facultatif : du Python qui tourne avant, dans un conteneur verrouillé (par exemple pour récupérer une page). L'agent reçoit sa sortie comme du texte venu de l'extérieur.",
    stepNetwork: "L'étape de script peut accéder à internet",
    check: "Vérifier",
    checking: "Vérification…",
    summary: "Ce que palaia va configurer",
    create: "Créer l'agent",
    creating: "Création…",
    created: (name: string) => `${name} créé.`,
    cancel: "Annuler",
  },
  it: {
    title: "Agenti",
    description:
      "Piccoli aiutanti che girano da soli su questo server: a orari fissi, a un evento o quando qualcuno scrive loro su Telegram. Usano solo gli strumenti che dai loro e non gestiscono mai palaia.",
    newAgent: "Nuovo agente",
    loading: "Caricamento degli agenti…",
    loadFailed: "Impossibile caricare gli agenti",
    off: "Questo server non esegue agenti",
    offText: "Aggiorna palaia a una versione con gli agenti.",
    emptyTitle: "Ancora nessun agente",
    emptyText:
      "Parti da una ricetta o chiedi alla tua app di AI di configurarne uno (usa palaia_agent_create).",
    recipeWatch: "Controllare le modifiche di una pagina web",
    recipeDigest: "Riepilogo giornaliero su Telegram",

    on: "Attivo",
    off_: "Disattivato",
    running: "In esecuzione",
    failing: "Continua a fallire",
    failingText:
      "Le ultime tre esecuzioni di questo agente sono tutte fallite. In Esecuzioni vedi che cosa è andato storto. Correggilo, poi fai clic su Esegui ora: questo avviso scompare appena un'esecuzione riesce.",
    queued: (count: number) => `${count} in attesa`,
    nextRun: (when: string) => `Prossima esecuzione ${when}`,
    noSchedule: "Nessun orario",
    lastRun: (outcome: string, when: string) => `Ultima esecuzione: ${outcome}, ${when}`,
    neverRan: "Non è ancora stato eseguito",
    spent: (amount: string) => `${amount} questo mese`,
    chats: (list: string) => `Risponde su Telegram: ${list}`,
    handle: (handle: string) => `Risponde nel messenger come ${handle}`,
    runNow: "Esegui ora",
    dryRun: "Prova",
    delete: "Elimina",
    runs: "Esecuzioni",
    runStarted: (name: string) => `${name} è in esecuzione.`,
    runQueued: (name: string) =>
      `${name} è già in esecuzione; questa esecuzione segue quando ha finito.`,
    toggled: (name: string, on: boolean) => `${name} è ${on ? "attivo" : "disattivato"}.`,

    runsEmpty: "Ancora nessuna esecuzione.",
    colStarted: "Avvio",
    colTrigger: "Avviato da",
    colOutcome: "Esito",
    colDuration: "Durata",
    colMessages: "Messaggi",
    colDetail: "Cosa è successo",
    outcome: (outcome: string) =>
      ({
        ok: "ok",
        failed: "non riuscita",
        timeout: "troppo lunga",
        limit: "limite raggiunto",
        skipped: "saltata",
        running: "in esecuzione",
      })[outcome] ?? outcome,
    trigger: (trigger: string) =>
      ({
        schedule: "orario",
        event: "evento",
        message: "Telegram",
        manual: "a mano",
        test: "prova",
      })[trigger] ?? trigger,
    dryRunBadge: "prova",

    deleteTitle: (name: string) => `Eliminare ${name}?`,
    deleteText:
      "Vengono eliminati l'agente, il suo registro delle esecuzioni e i dati dei suoi passi di script. La sua memoria resta, con tutto quello che l'agente ci ha scritto.",
    deleted: (name: string) => `${name} eliminato.`,

    testTitle: (name: string) => `Prova di ${name}`,
    testText:
      "L'agente viene eseguito una volta davvero, ma i suoi messaggi Telegram tornano qui invece di essere inviati. Quello che scrive nella sua memoria resta.",
    testMessage: "Messaggio da passargli",
    testMessageHint: "Facoltativo: come se qualcuno gli avesse scritto questo.",
    testStart: "Avvia la prova",
    testRunning: "In esecuzione…",
    testOutcome: (outcome: string) => `L'esecuzione è finita: ${outcome}.`,
    testNoMessages: "Non avrebbe inviato nessun messaggio.",
    testMessages: "Avrebbe inviato:",
    close: "Chiudi",

    createTitle: "Nuovo agente",
    createText:
      "Descrivi cosa deve fare. palaia ti mostra un riepilogo dell'agente prima di crearlo.",
    name: "Nome",
    nameHint: "Lettere minuscole, cifre e '-', ad es. tender-watch.",
    purpose: "Scopo",
    purposeHint: "Una riga, mostrata nell'elenco.",
    instructions: "Istruzioni",
    instructionsHint:
      "Cosa fa a ogni esecuzione, con parole semplici. Il testo esterno (pagine web, messaggi) non conta mai come istruzione.",
    memory: "La sua memoria",
    memoryHint:
      "Lì tiene le sue note e il suo stato, e può modificare tutto ciò che contiene. Dagli una memoria tutta sua.",
    noMemory: "Nessuna memoria",
    schedule: "Orario",
    scheduleHint:
      "In formato cron, nel fuso orario del server: '0 7 * * *' è ogni giorno alle 7:00. Lascia vuoto per eseguirlo solo a mano, a un evento o da Telegram.",
    telegramBot: "Bot Telegram",
    telegramChat: "Chat Telegram",
    telegramHint:
      "Dove può scrivere di sua iniziativa. Lascia vuoto per non usare Telegram. Può sempre rispondere a una chat indirizzata a lui.",
    step: "Passo di script",
    stepHint:
      "Facoltativo: Python che viene eseguito prima in un container isolato (per esempio per scaricare una pagina). L'agente riceve il suo output come testo esterno.",
    stepNetwork: "Il passo di script può usare internet",
    check: "Verifica",
    checking: "Verifica in corso…",
    summary: "Cosa configurerà palaia",
    create: "Crea agente",
    creating: "Creazione…",
    created: (name: string) => `${name} creato.`,
    cancel: "Annulla",
  },
});
