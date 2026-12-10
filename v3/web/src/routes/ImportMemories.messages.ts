/**
 * Memories › Import (issue 739), in English and German — see `lib/i18n.ts`.
 * Reasons and errors the hub sends stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const importMessages = defineMessages("importMemories", {
  en: {
    title: "Import memory",
    description:
      "Bring in what another tool remembers: export it as a zip, check what palaia would do, then import.",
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
    fileLabel: "Export as a zip",
    fileHint: (max: string) => `A .zip of the exported folder, up to ${max}.`,
    tooBig: (size: string, max: string) =>
      `This zip is ${size}, over the limit of ${max}. Zip only what you want to import, or ` +
      `split it into several zips: files imported before are skipped.`,
    check: "Check",
    checking: "Checking…",
    ambiguousTitle: "Which tool does this come from?",
    ambiguousText: (names: string) =>
      `These files could come from more than one tool: ${names}. Choose the right one under “Comes from” and check again.`,
    errorTitle: "That didn't work",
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
    nothingNew: "Nothing new to import: every file was imported before or can't be imported.",
    importing: "Importing…",
    importingProgress: (done: number, total: number) => `Importing… ${done} of ${total}`,
    stoppedHalfWay: (reason: string) =>
      `The import stopped half-way (${reason}). What was imported stays; check again to see what is left.`,
    connectionLost:
      "The connection ended before the import finished. palaia may still be importing: check again in a moment to see what was imported.",
    doneTitle: (n: number, memory: string) =>
      n === 1 ? `1 item imported into “${memory}”` : `${n} items imported into “${memory}”`,
    doneText:
      "Notes are in the folder imported/, inbox items wait for the curator. Importing the same zip again adds nothing.",
    openMemory: "Open the memory",
    importMore: "Import more",
  },
  de: {
    title: "Gedächtnis importieren",
    description:
      "Hol dir, was ein anderes Tool gespeichert hat: als Zip exportieren, prüfen, was palaia damit macht, dann importieren.",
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
    fileLabel: "Export als Zip",
    fileHint: (max: string) => `Eine .zip des exportierten Ordners, bis ${max}.`,
    tooBig: (size: string, max: string) =>
      `Diese Zip ist ${size} groß, über der Grenze von ${max}. Pack nur ein, was du importieren ` +
      `willst, oder teil sie in mehrere Zips auf: Schon importierte Dateien werden übersprungen.`,
    check: "Prüfen",
    checking: "Wird geprüft …",
    ambiguousTitle: "Aus welchem Tool stammt das?",
    ambiguousText: (names: string) =>
      `Diese Dateien können aus mehr als einem Tool stammen: ${names}. Wähl unter „Stammt aus“ das richtige und prüf noch einmal.`,
    errorTitle: "Das hat nicht geklappt",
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
    nothingNew:
      "Nichts Neues zu importieren: Jede Datei ist schon importiert oder nicht importierbar.",
    importing: "Wird importiert …",
    importingProgress: (done: number, total: number) => `Wird importiert … ${done} von ${total}`,
    stoppedHalfWay: (reason: string) =>
      `Der Import ist mittendrin abgebrochen (${reason}). Was schon importiert ist, bleibt; prüf noch einmal, um zu sehen, was fehlt.`,
    connectionLost:
      "Die Verbindung ist vor dem Ende des Imports abgerissen. palaia importiert vielleicht noch: Prüf gleich noch einmal, um zu sehen, was importiert ist.",
    doneTitle: (n: number, memory: string) =>
      n === 1 ? `1 Eintrag in „${memory}“ importiert` : `${n} Einträge in „${memory}“ importiert`,
    doneText:
      "Notizen liegen im Ordner imported/, Einträge im Eingang warten auf den Kurator. Dieselbe Zip noch einmal zu importieren, fügt nichts hinzu.",
    openMemory: "Gedächtnis öffnen",
    importMore: "Mehr importieren",
  },
});
