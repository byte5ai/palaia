/**
 * The Agents screen (SPEC-704), in English and German — see `lib/i18n.ts`.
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
    queued: (count: number) => `${count} waiting`,
    nextRun: (when: string) => `Next run ${when}`,
    noSchedule: "No schedule",
    lastRun: (outcome: string, when: string) => `Last run ${outcome}, ${when}`,
    neverRan: "Has not run yet",
    spent: (amount: string) => `${amount} this month`,
    chats: (list: string) => `Answers in Telegram: ${list}`,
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
    queued: (count: number) => `${count} warten`,
    nextRun: (when: string) => `Nächster Lauf ${when}`,
    noSchedule: "Kein Zeitplan",
    lastRun: (outcome: string, when: string) => `Letzter Lauf ${outcome}, ${when}`,
    neverRan: "Ist noch nicht gelaufen",
    spent: (amount: string) => `${amount} in diesem Monat`,
    chats: (list: string) => `Antwortet in Telegram: ${list}`,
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
});
