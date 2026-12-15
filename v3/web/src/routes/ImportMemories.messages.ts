/**
 * Memories › Import (issue 739), in English and German — see `lib/i18n.ts`.
 * Reasons and errors the hub sends stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const importMessages = defineMessages("importMemories", {
  en: {
    title: "Import memory",
    description:
      "Bring in what another tool remembers: choose its export, check what palaia would do, then import. palaia imports on its own: you can close this page.",
    back: "Memories",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load the import options",
    loadErrorText: "palaia didn't answer with its memories and import sources.",
    noMemoryTitle: "No memory to import into",
    noMemoryText: "Create a memory first, then come back here.",
    memoryLabel: "Memory",
    memoryHint: "Where the imported notes go. Nothing that is already in it changes.",
    sourceLabel: "Comes from",
    sourceAuto: "Detect automatically",
    sourceHint: "palaia recognises the export by its files. Choose the tool if it can't.",
    fileLabel: "Export file",
    fileHint: (max: string) =>
      `A .zip of the exported folder, or one export file (such as an Evernote .enex), up to ${max}.`,
    tooBig: (size: string, max: string) =>
      `This file is ${size}, over the limit of ${max}. Split the export into several files and ` +
      `import them one after another: files imported before are skipped.`,
    uploading: (sent: string, total: string) => `Uploading… ${sent} of ${total}`,
    uploadCutTitle: "An upload was cut off",
    uploadCutText: (name: string, sent: string, total: string) =>
      `${sent} of ${total} of “${name}” arrived. Choose the same file again and check: the upload continues where it stopped.`,
    runningTitle: (memory: string) => `Importing into “${memory}”`,
    runningText:
      "palaia imports on its own: you can close this page, and you get a notification when it is done.",
    failedTitle: "The import stopped",
    failedText: (reason: string) =>
      `${reason} What was imported stays. Continue picks up where it stopped.`,
    continueButton: "Continue",
    reportTitle: "What the import did",
    moreRows: (n: number) => (n === 1 ? "… and 1 more." : `… and ${n} more.`),
    check: "Check",
    checking: "Checking…",
    ambiguousTitle: "Which tool does this come from?",
    ambiguousText: (names: string) =>
      `These files could come from more than one tool: ${names}. Choose the right one under “Comes from” and check again.`,
    errorTitle: "That didn't work",
    pollProblemTitle: "No answer from palaia just now",
    pollProblemText: (reason: string) =>
      `${reason} The import goes on on the palaia server; this page asks again every second.`,
    previewTitle: "What an import would do",
    summary: (memory: string, source: string) => `Into “${memory}”, read as ${source}.`,
    recognised: " (recognised by its files)",
    newNotes: "New notes",
    newCaptures: "Inbox items to review",
    alreadyImported: "Imported before",
    notImported: "Can't be imported",
    capturesHint:
      "Inbox items are things nobody has checked yet. The curator files them or asks you.",
    skippedTitle: "Not imported",
    fileColumn: "File",
    reasonColumn: "Reason",
    createdList: "What gets created",
    importButton: (n: number) => (n === 1 ? "Import 1 item" : `Import ${n} items`),
    tidyQuestion: "After this import, should palaia tidy up?",
    tidyStanding: "This answer also becomes this memory's standing setting. You can change it any time.",
    tidyRequired: "Answer the question above to import.",
    nothingNew: "Nothing new to import: every file was imported before or can't be imported.",
    importing: "Importing…",
    importingProgress: (done: number, total: number) => `Importing… ${done} of ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1 ? `1 item imported into “${memory}”` : `${n} items imported into “${memory}”`,
    doneText:
      "Notes are in the folder imported/, inbox items wait for the curator. Importing the same export again adds nothing.",
    openMemory: "Open the memory",
    importMore: "Import more",
    cancelImport: "Cancel this import",
    otherOpenTitle: "Another import is open here",
    otherOpenText: (name: string) =>
      `“${name}” was started from another window or app. Checking another file leaves it as it is; cancel it here if nobody needs it any more.`,
  },
  de: {
    title: "Gedächtnis importieren",
    description:
      "Hol dir, was ein anderes Tool gespeichert hat: Export wählen, prüfen, was palaia damit macht, dann importieren. palaia importiert selbstständig: Du kannst die Seite schließen.",
    back: "Gedächtnisse",
    loading: "Wird geladen …",
    loadErrorTitle: "Die Importoptionen konnten nicht geladen werden",
    loadErrorText: "palaia hat seine Gedächtnisse und Importquellen nicht geliefert.",
    noMemoryTitle: "Kein Gedächtnis zum Importieren",
    noMemoryText: "Leg zuerst ein Gedächtnis an und komm dann hierher zurück.",
    memoryLabel: "Gedächtnis",
    memoryHint: "Hierhin kommen die importierten Notizen. Was schon drin ist, bleibt unverändert.",
    sourceLabel: "Stammt aus",
    sourceAuto: "Automatisch erkennen",
    sourceHint: "palaia erkennt den Export an seinen Dateien. Wähl das Tool, wenn das nicht klappt.",
    fileLabel: "Exportdatei",
    fileHint: (max: string) =>
      `Eine .zip des exportierten Ordners oder eine Exportdatei (etwa eine Evernote-.enex), bis ${max}.`,
    tooBig: (size: string, max: string) =>
      `Diese Datei ist ${size} groß, über der Grenze von ${max}. Teil den Export in mehrere ` +
      `Dateien und importier sie nacheinander: Schon importierte Dateien werden übersprungen.`,
    uploading: (sent: string, total: string) => `Wird hochgeladen … ${sent} von ${total}`,
    uploadCutTitle: "Ein Upload ist abgebrochen",
    uploadCutText: (name: string, sent: string, total: string) =>
      `${sent} von ${total} von „${name}“ sind angekommen. Wähl dieselbe Datei noch einmal und prüf: Der Upload macht dort weiter, wo er aufgehört hat.`,
    runningTitle: (memory: string) => `Import in „${memory}“ läuft`,
    runningText:
      "palaia importiert selbstständig: Du kannst die Seite schließen und bekommst eine Benachrichtigung, wenn er fertig ist.",
    failedTitle: "Der Import ist stehen geblieben",
    failedText: (reason: string) =>
      `${reason} Was schon importiert ist, bleibt. „Fortsetzen“ macht dort weiter, wo er aufgehört hat.`,
    continueButton: "Fortsetzen",
    reportTitle: "Was der Import bewirkt hat",
    moreRows: (n: number) => (n === 1 ? "… und 1 weiterer." : `… und ${n} weitere.`),
    check: "Prüfen",
    checking: "Wird geprüft …",
    ambiguousTitle: "Aus welchem Tool stammt das?",
    ambiguousText: (names: string) =>
      `Diese Dateien können aus mehr als einem Tool stammen: ${names}. Wähl unter „Stammt aus“ das richtige und prüf noch einmal.`,
    errorTitle: "Das hat nicht geklappt",
    pollProblemTitle: "palaia hat gerade nicht geantwortet",
    pollProblemText: (reason: string) =>
      `${reason} Der Import läuft auf dem palaia-Server weiter; diese Seite fragt jede Sekunde neu nach.`,
    previewTitle: "Was ein Import bewirken würde",
    summary: (memory: string, source: string) => `In „${memory}“, gelesen als ${source}.`,
    recognised: " (an den Dateien erkannt)",
    newNotes: "Neue Notizen",
    newCaptures: "Einträge zur Prüfung im Eingang",
    alreadyImported: "Schon importiert",
    notImported: "Nicht importierbar",
    capturesHint:
      "Einträge im Eingang hat noch niemand geprüft. Der Kurator legt sie ab oder fragt dich.",
    skippedTitle: "Nicht importiert",
    fileColumn: "Datei",
    reasonColumn: "Grund",
    createdList: "Was angelegt wird",
    importButton: (n: number) => (n === 1 ? "1 Eintrag importieren" : `${n} Einträge importieren`),
    tidyQuestion: "Soll palaia nach diesem Import aufräumen?",
    tidyStanding:
      "Deine Antwort gilt auch als Einstellung dieses Gedächtnisses. Du kannst sie jederzeit ändern.",
    tidyRequired: "Beantworte oben die Frage, um zu importieren.",
    nothingNew:
      "Nichts Neues zu importieren: Jede Datei ist schon importiert oder nicht importierbar.",
    importing: "Wird importiert …",
    importingProgress: (done: number, total: number) => `Wird importiert … ${done} von ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1 ? `1 Eintrag in „${memory}“ importiert` : `${n} Einträge in „${memory}“ importiert`,
    doneText:
      "Notizen liegen im Ordner imported/, Einträge im Eingang warten auf den Kurator. Denselben Export noch einmal zu importieren, fügt nichts hinzu.",
    openMemory: "Gedächtnis öffnen",
    importMore: "Mehr importieren",
    cancelImport: "Diesen Import abbrechen",
    otherOpenTitle: "Hier ist noch ein anderer Import offen",
    otherOpenText: (name: string) =>
      `„${name}“ wurde aus einem anderen Fenster oder einer anderen App begonnen. Prüfst du eine andere Datei, bleibt er, wie er ist; brich ihn hier ab, wenn ihn niemand mehr braucht.`,
  },
});
