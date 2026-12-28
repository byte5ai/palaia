/**
 * Memories › Import (issue 739), in English, German, Spanish, French and Italian — see `lib/i18n.ts`.
 * Reasons and errors the hub sends stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const importMessages = defineMessages("importMemories", {
  en: {
    serviceHostedHint: "Change it only if you run the service yourself.",
    serviceAddressHint: (example: string) =>
      `For example ${example}. palaia's server must be able to reach it.`,
    serviceKeyHint: (tool: string) =>
      `Create one in ${tool}'s settings, one that can only read if it offers that. palaia keeps it encrypted while it reads and then removes it.`,
    serviceReadOnly: (tool: string) => `palaia only reads: nothing in ${tool} changes.`,
    wayLabel: "How",
    wayLive: "Connect directly",
    wayFile: "Upload an export file",
    liveServerLabel: "Server",
    liveServerHint: "Servers palaia is already connected to.",
    liveSignInNeeded: (name: string) => `${name} (sign-in needed)`,
    liveOther: "Another address…",
    liveAddressLabel: (tool: string) => `Address of ${tool}`,
    liveAddressHint: (example: string) =>
      `The same address you gave your AI app for it, for example ${example}. palaia's server must be able to reach it: if it only runs on your own computer, upload an export file or ask your AI app to bring it over.`,
    liveKeySummary: "I have an access key",
    liveKeyLabel: "Access key",
    liveKeyHint:
      "Only if the tool gave you one. Without it, palaia opens the tool's sign-in when it needs one.",
    liveReadOnly: (tool: string) =>
      `palaia only reads: nothing in ${tool} changes, and your AI apps don't get its tools.`,
    liveConnecting: "Connecting…",
    liveNoAnswer: (reason: string) =>
      `palaia could not connect: ${reason}. Check the address and that the tool is running.`,
    liveKeyRefused: "The tool refused this access key. Check it, then try again.",
    liveOtherTool: (tool: string) =>
      `This server answers, but does not offer what palaia needs to read ${tool}. Check that the address belongs to ${tool} and that ${tool} is up to date.`,
    liveNoSignIn: (reason: string) =>
      `The tool lets nobody in without a sign-in, and palaia could not open one. If the tool gave you an access key, enter it here; otherwise check the address. Reason: ${reason}`,
    fetchingTitle: (server: string) => `Reading ${server}`,
    fetchingList: "palaia is finding out what is there…",
    fetchingProgress: (done: number, total: number) =>
      `${done} of ${total} items read. Nothing is written yet.`,
    unreadTitle: (server: string) => `${server} was not read completely`,
    unreadText: "Reading was interrupted. Nothing was imported.",
    readAgain: "Read again",
    title: "Import memory",
    description:
      "Bring in what another tool remembers: connect to it or choose its export, check what palaia would do, then import. palaia imports on its own: you can close this page.",
    back: "Memories",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load the import options",
    loadErrorText: "palaia didn't answer with its memories and import sources.",
    noMemoryTitle: "No memory to import into",
    noMemoryText: "Create a memory first, then come back here.",
    memoryLabel: "Memory",
    memoryHint:
      "Where the imported notes go. Nothing that is already in it changes.",
    sourceLabel: "Comes from",
    sourceAuto: "Detect automatically",
    sourceHint:
      "Choose the tool to connect to it directly, where that is possible. palaia recognises an export file by itself.",
    fileLabel: "Export file",
    fileHint: (max: string) =>
      `A .zip of the exported folder, or one export file (such as an Evernote .enex), up to ${max}.`,
    tooBig: (size: string, max: string) =>
      `This file is ${size}, over the limit of ${max}. Split the export into several files and ` +
      `import them one after another: files imported before are skipped.`,
    uploading: (sent: string, total: string) =>
      `Uploading… ${sent} of ${total}`,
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
    summary: (memory: string, source: string) =>
      `Into “${memory}”, read as ${source}.`,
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
    importButton: (n: number) =>
      n === 1 ? "Import 1 item" : `Import ${n} items`,
    tidyQuestion: "After this import, should palaia tidy up?",
    tidyStanding:
      "This answer also becomes this memory's standing setting. You can change it any time.",
    tidyRequired: "Answer the question above to import.",
    nothingNew:
      "Nothing new to import: every file was imported before or can't be imported.",
    importing: "Importing…",
    importingProgress: (done: number, total: number) =>
      `Importing… ${done} of ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1
        ? `1 item imported into “${memory}”`
        : `${n} items imported into “${memory}”`,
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
    serviceHostedHint: "Ändere sie nur, wenn du den Dienst selbst betreibst.",
    serviceAddressHint: (example: string) =>
      `Zum Beispiel ${example}. Der palaia-Server muss sie erreichen.`,
    serviceKeyHint: (tool: string) =>
      `Erstell einen in den Einstellungen von ${tool}, wenn möglich nur mit Leserecht. palaia bewahrt ihn verschlüsselt auf, solange es liest, und löscht ihn dann.`,
    serviceReadOnly: (tool: string) => `palaia liest nur: In ${tool} ändert sich nichts.`,
    wayLabel: "Weg",
    wayLive: "Direkt verbinden",
    wayFile: "Exportdatei hochladen",
    liveServerLabel: "Server",
    liveServerHint: "Server, mit denen palaia schon verbunden ist.",
    liveSignInNeeded: (name: string) => `${name} (Anmeldung nötig)`,
    liveOther: "Andere Adresse …",
    liveAddressLabel: (tool: string) => `Adresse von ${tool}`,
    liveAddressHint: (example: string) =>
      `Dieselbe Adresse, die du deiner KI-App dafür gegeben hast, zum Beispiel ${example}. Der palaia-Server muss sie erreichen: Läuft das Tool nur auf deinem Rechner, lade eine Exportdatei hoch oder bitte deine KI-App, es herüberzuholen.`,
    liveKeySummary: "Ich habe einen Zugangsschlüssel",
    liveKeyLabel: "Zugangsschlüssel",
    liveKeyHint:
      "Nur wenn dir das Tool einen gegeben hat. Ohne Schlüssel öffnet palaia bei Bedarf die Anmeldung des Tools.",
    liveReadOnly: (tool: string) =>
      `palaia liest nur: In ${tool} ändert sich nichts, und deine KI-Apps bekommen seine Tools nicht.`,
    liveConnecting: "Wird verbunden …",
    liveNoAnswer: (reason: string) =>
      `palaia konnte sich nicht verbinden: ${reason}. Prüf die Adresse und ob das Tool läuft.`,
    liveKeyRefused:
      "Das Tool hat diesen Zugangsschlüssel abgelehnt. Prüf ihn und versuch es noch einmal.",
    liveOtherTool: (tool: string) =>
      `Dieser Server antwortet, bietet aber nicht an, was palaia zum Lesen von ${tool} braucht. Prüf, ob die Adresse zu ${tool} gehört und ob ${tool} aktuell ist.`,
    liveNoSignIn: (reason: string) =>
      `Das Tool lässt niemanden ohne Anmeldung hinein, und palaia konnte keine öffnen. Hast du vom Tool einen Zugangsschlüssel bekommen, gib ihn hier ein; sonst prüf die Adresse. Grund: ${reason}`,
    fetchingTitle: (server: string) => `${server} wird gelesen`,
    fetchingList: "palaia stellt fest, was da ist …",
    fetchingProgress: (done: number, total: number) =>
      `${done} von ${total} Einträgen gelesen. Geschrieben wird noch nichts.`,
    unreadTitle: (server: string) => `${server} wurde nicht vollständig gelesen`,
    unreadText: "Das Lesen wurde unterbrochen. Es wurde nichts importiert.",
    readAgain: "Noch einmal lesen",
    title: "Gedächtnis importieren",
    description:
      "Hol dir, was ein anderes Tool gespeichert hat: verbinden oder Export wählen, prüfen, was palaia damit macht, dann importieren. palaia importiert selbstständig: Du kannst die Seite schließen.",
    back: "Gedächtnisse",
    loading: "Wird geladen …",
    loadErrorTitle: "Die Importoptionen konnten nicht geladen werden",
    loadErrorText:
      "palaia hat seine Gedächtnisse und Importquellen nicht geliefert.",
    noMemoryTitle: "Kein Gedächtnis zum Importieren",
    noMemoryText: "Leg zuerst ein Gedächtnis an und komm dann hierher zurück.",
    memoryLabel: "Gedächtnis",
    memoryHint:
      "Hierhin kommen die importierten Notizen. Was schon drin ist, bleibt unverändert.",
    sourceLabel: "Stammt aus",
    sourceAuto: "Automatisch erkennen",
    sourceHint:
      "Wähl das Tool, um dich direkt damit zu verbinden, wo das geht. Eine Exportdatei erkennt palaia auch von selbst.",
    fileLabel: "Exportdatei",
    fileHint: (max: string) =>
      `Eine .zip des exportierten Ordners oder eine Exportdatei (etwa eine Evernote-.enex), bis ${max}.`,
    tooBig: (size: string, max: string) =>
      `Diese Datei ist ${size} groß, über der Grenze von ${max}. Teil den Export in mehrere ` +
      `Dateien und importier sie nacheinander: Schon importierte Dateien werden übersprungen.`,
    uploading: (sent: string, total: string) =>
      `Wird hochgeladen … ${sent} von ${total}`,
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
    moreRows: (n: number) =>
      n === 1 ? "… und 1 weiterer." : `… und ${n} weitere.`,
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
    summary: (memory: string, source: string) =>
      `In „${memory}“, gelesen als ${source}.`,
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
    importButton: (n: number) =>
      n === 1 ? "1 Eintrag importieren" : `${n} Einträge importieren`,
    tidyQuestion: "Soll palaia nach diesem Import aufräumen?",
    tidyStanding:
      "Deine Antwort gilt auch als Einstellung dieses Gedächtnisses. Du kannst sie jederzeit ändern.",
    tidyRequired: "Beantworte oben die Frage, um zu importieren.",
    nothingNew:
      "Nichts Neues zu importieren: Jede Datei ist schon importiert oder nicht importierbar.",
    importing: "Wird importiert …",
    importingProgress: (done: number, total: number) =>
      `Wird importiert … ${done} von ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1
        ? `1 Eintrag in „${memory}“ importiert`
        : `${n} Einträge in „${memory}“ importiert`,
    doneText:
      "Notizen liegen im Ordner imported/, Einträge im Eingang warten auf den Kurator. Denselben Export noch einmal zu importieren, fügt nichts hinzu.",
    openMemory: "Gedächtnis öffnen",
    importMore: "Mehr importieren",
    cancelImport: "Diesen Import abbrechen",
    otherOpenTitle: "Hier ist noch ein anderer Import offen",
    otherOpenText: (name: string) =>
      `„${name}“ wurde aus einem anderen Fenster oder einer anderen App begonnen. Prüfst du eine andere Datei, bleibt er, wie er ist; brich ihn hier ab, wenn ihn niemand mehr braucht.`,
  },
  es: {
    serviceHostedHint: "Cámbiala solo si alojas el servicio tú.",
    serviceAddressHint: (example: string) =>
      `Por ejemplo ${example}. El servidor de palaia debe poder alcanzarla.`,
    serviceKeyHint: (tool: string) =>
      `Crea una en los ajustes de ${tool}, a ser posible solo de lectura. palaia la guarda cifrada mientras lee y después la borra.`,
    serviceReadOnly: (tool: string) => `palaia solo lee: nada cambia en ${tool}.`,
    wayLabel: "Cómo",
    wayLive: "Conectar directamente",
    wayFile: "Subir un archivo de exportación",
    liveServerLabel: "Servidor",
    liveServerHint: "Servidores a los que palaia ya está conectado.",
    liveSignInNeeded: (name: string) => `${name} (hay que iniciar sesión)`,
    liveOther: "Otra dirección…",
    liveAddressLabel: (tool: string) => `Dirección de ${tool}`,
    liveAddressHint: (example: string) =>
      `La misma dirección que le diste a tu app de IA, por ejemplo ${example}. El servidor de palaia debe poder alcanzarla: si solo funciona en tu ordenador, sube un archivo de exportación o pide a tu app de IA que lo traiga.`,
    liveKeySummary: "Tengo una clave de acceso",
    liveKeyLabel: "Clave de acceso",
    liveKeyHint:
      "Solo si la herramienta te dio una. Sin ella, palaia abre el inicio de sesión de la herramienta cuando hace falta.",
    liveReadOnly: (tool: string) =>
      `palaia solo lee: nada cambia en ${tool}, y tus apps de IA no reciben sus herramientas.`,
    liveConnecting: "Conectando…",
    liveNoAnswer: (reason: string) =>
      `palaia no pudo conectarse: ${reason}. Comprueba la dirección y que la herramienta esté en marcha.`,
    liveKeyRefused: "La herramienta rechazó esta clave de acceso. Compruébala e inténtalo de nuevo.",
    liveOtherTool: (tool: string) =>
      `Este servidor responde, pero no ofrece lo que palaia necesita para leer ${tool}. Comprueba que la dirección sea de ${tool} y que ${tool} esté actualizado.`,
    liveNoSignIn: (reason: string) =>
      `La herramienta no deja entrar a nadie sin iniciar sesión, y palaia no pudo abrir un inicio de sesión. Si la herramienta te dio una clave de acceso, introdúcela aquí; si no, comprueba la dirección. Motivo: ${reason}`,
    fetchingTitle: (server: string) => `Leyendo ${server}`,
    fetchingList: "palaia está averiguando qué hay…",
    fetchingProgress: (done: number, total: number) =>
      `${done} de ${total} elementos leídos. Todavía no se escribe nada.`,
    unreadTitle: (server: string) => `${server} no se leyó por completo`,
    unreadText: "La lectura se interrumpió. No se importó nada.",
    readAgain: "Leer de nuevo",
    title: "Importar memoria",
    description:
      "Trae lo que recuerda otra herramienta: conéctate a ella o elige su exportación, comprueba qué haría palaia y luego importa. palaia importa por su cuenta: puedes cerrar esta página.",
    back: "Memorias",
    loading: "Cargando…",
    loadErrorTitle: "No se pudieron cargar las opciones de importación",
    loadErrorText:
      "palaia no devolvió sus memorias ni sus fuentes de importación.",
    noMemoryTitle: "No hay ninguna memoria donde importar",
    noMemoryText: "Crea primero una memoria y vuelve aquí.",
    memoryLabel: "Memoria",
    memoryHint: "Aquí van las notas importadas. Lo que ya contiene no cambia.",
    sourceLabel: "Procede de",
    sourceAuto: "Detectar automáticamente",
    sourceHint:
      "Elige la herramienta para conectarte a ella directamente, cuando sea posible. Un archivo de exportación también lo reconoce palaia por sí solo.",
    fileLabel: "Archivo de exportación",
    fileHint: (max: string) =>
      `Un .zip de la carpeta exportada, o un archivo de exportación (por ejemplo un .enex de Evernote), de hasta ${max}.`,
    tooBig: (size: string, max: string) =>
      `Este archivo pesa ${size} y supera el límite de ${max}. Divide la exportación en varios archivos ` +
      `e impórtalos uno tras otro: los archivos ya importados se omiten.`,
    uploading: (sent: string, total: string) => `Subiendo… ${sent} de ${total}`,
    uploadCutTitle: "Se interrumpió una subida",
    uploadCutText: (name: string, sent: string, total: string) =>
      `Llegaron ${sent} de ${total} de «${name}». Elige de nuevo el mismo archivo y comprueba: la subida continúa donde se quedó.`,
    runningTitle: (memory: string) => `Importando en «${memory}»`,
    runningText:
      "palaia importa por su cuenta: puedes cerrar esta página y recibirás una notificación cuando termine.",
    failedTitle: "La importación se detuvo",
    failedText: (reason: string) =>
      `${reason} Lo ya importado se conserva. «Continuar» sigue donde se quedó.`,
    continueButton: "Continuar",
    reportTitle: "Lo que hizo la importación",
    moreRows: (n: number) => (n === 1 ? "… y 1 más." : `… y ${n} más.`),
    check: "Comprobar",
    checking: "Comprobando…",
    ambiguousTitle: "¿De qué herramienta procede?",
    ambiguousText: (names: string) =>
      `Estos archivos podrían proceder de más de una herramienta: ${names}. Elige la correcta en «Procede de» y comprueba de nuevo.`,
    errorTitle: "No ha funcionado",
    pollProblemTitle: "palaia no ha respondido ahora mismo",
    pollProblemText: (reason: string) =>
      `${reason} La importación sigue en el servidor de palaia; esta página vuelve a preguntar cada segundo.`,
    previewTitle: "Lo que haría una importación",
    summary: (memory: string, source: string) =>
      `En «${memory}», leído como ${source}.`,
    recognised: " (reconocido por sus archivos)",
    newNotes: "Notas nuevas",
    newCaptures: "Elementos de la bandeja por revisar",
    alreadyImported: "Importado antes",
    notImported: "No se puede importar",
    capturesHint:
      "Los elementos de la bandeja son cosas que nadie ha revisado aún. El curador las archiva o te pregunta.",
    skippedTitle: "No importado",
    fileColumn: "Archivo",
    reasonColumn: "Motivo",
    createdList: "Lo que se crea",
    importButton: (n: number) =>
      n === 1 ? "Importar 1 elemento" : `Importar ${n} elementos`,
    tidyQuestion: "¿Debe palaia ordenar después de esta importación?",
    tidyStanding:
      "Esta respuesta pasa a ser también el ajuste fijo de esta memoria. Puedes cambiarlo cuando quieras.",
    tidyRequired: "Responde arriba a la pregunta para importar.",
    nothingNew:
      "No hay nada nuevo que importar: todos los archivos se importaron antes o no se pueden importar.",
    importing: "Importando…",
    importingProgress: (done: number, total: number) =>
      `Importando… ${done} de ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1
        ? `1 elemento importado en «${memory}»`
        : `${n} elementos importados en «${memory}»`,
    doneText:
      "Las notas están en la carpeta imported/, los elementos de la bandeja esperan al curador. Importar de nuevo la misma exportación no añade nada.",
    openMemory: "Abrir la memoria",
    importMore: "Importar más",
    cancelImport: "Cancelar esta importación",
    otherOpenTitle: "Aquí hay otra importación abierta",
    otherOpenText: (name: string) =>
      `“${name}” se empezó desde otra ventana o app. Si revisas otro archivo, esa sigue como está; cancélala aquí si ya nadie la necesita.`,
  },
  fr: {
    serviceHostedHint: "Ne la change que si tu héberges le service toi-même.",
    serviceAddressHint: (example: string) =>
      `Par exemple ${example}. Le serveur palaia doit pouvoir l'atteindre.`,
    serviceKeyHint: (tool: string) =>
      `Crées-en une dans les réglages de ${tool}, en lecture seule si possible. palaia la garde chiffrée pendant la lecture, puis la supprime.`,
    serviceReadOnly: (tool: string) => `palaia ne fait que lire : rien ne change dans ${tool}.`,
    wayLabel: "Comment",
    wayLive: "Se connecter directement",
    wayFile: "Téléverser un fichier d'export",
    liveServerLabel: "Serveur",
    liveServerHint: "Les serveurs auxquels palaia est déjà connecté.",
    liveSignInNeeded: (name: string) => `${name} (connexion nécessaire)`,
    liveOther: "Une autre adresse…",
    liveAddressLabel: (tool: string) => `Adresse de ${tool}`,
    liveAddressHint: (example: string) =>
      `La même adresse que tu as donnée à ton app d'IA, par exemple ${example}. Le serveur palaia doit pouvoir l'atteindre : si l'outil ne tourne que sur ton ordinateur, téléverse un fichier d'export ou demande à ton app d'IA de le rapatrier.`,
    liveKeySummary: "J'ai une clé d'accès",
    liveKeyLabel: "Clé d'accès",
    liveKeyHint:
      "Seulement si l'outil t'en a donné une. Sans elle, palaia ouvre la connexion de l'outil quand il le faut.",
    liveReadOnly: (tool: string) =>
      `palaia ne fait que lire : rien ne change dans ${tool}, et tes apps d'IA ne reçoivent pas ses outils.`,
    liveConnecting: "Connexion…",
    liveNoAnswer: (reason: string) =>
      `palaia n'a pas pu se connecter : ${reason}. Vérifie l'adresse et que l'outil est en marche.`,
    liveKeyRefused: "L'outil a refusé cette clé d'accès. Vérifie-la, puis réessaie.",
    liveOtherTool: (tool: string) =>
      `Ce serveur répond, mais n'offre pas ce dont palaia a besoin pour lire ${tool}. Vérifie que l'adresse est bien celle de ${tool} et que ${tool} est à jour.`,
    liveNoSignIn: (reason: string) =>
      `L'outil ne laisse entrer personne sans connexion, et palaia n'a pas pu en ouvrir une. Si l'outil t'a donné une clé d'accès, saisis-la ici ; sinon, vérifie l'adresse. Raison : ${reason}`,
    fetchingTitle: (server: string) => `Lecture de ${server}`,
    fetchingList: "palaia regarde ce qui s'y trouve…",
    fetchingProgress: (done: number, total: number) =>
      `${done} éléments lus sur ${total}. Rien n'est encore écrit.`,
    unreadTitle: (server: string) => `${server} n'a pas été lu entièrement`,
    unreadText: "La lecture a été interrompue. Rien n'a été importé.",
    readAgain: "Relire",
    title: "Importer une mémoire",
    description:
      "Récupère ce qu'un autre outil a gardé en mémoire : connecte-toi à lui ou choisis son export, vérifie ce que palaia ferait, puis importe. palaia importe tout seul : tu peux fermer cette page.",
    back: "Mémoires",
    loading: "Chargement…",
    loadErrorTitle: "Impossible de charger les options d'import",
    loadErrorText:
      "palaia n'a pas renvoyé ses mémoires ni ses sources d'import.",
    noMemoryTitle: "Aucune mémoire où importer",
    noMemoryText: "Crée d'abord une mémoire, puis reviens ici.",
    memoryLabel: "Mémoire",
    memoryHint:
      "C'est ici que vont les notes importées. Ce qu'elle contient déjà ne change pas.",
    sourceLabel: "Provient de",
    sourceAuto: "Détecter automatiquement",
    sourceHint:
      "Choisis l'outil pour t'y connecter directement, quand c'est possible. palaia reconnaît aussi tout seul un fichier d'export.",
    fileLabel: "Fichier d'export",
    fileHint: (max: string) =>
      `Un .zip du dossier exporté, ou un fichier d'export (par exemple un .enex d'Evernote), jusqu'à ${max}.`,
    tooBig: (size: string, max: string) =>
      `Ce fichier fait ${size}, au-delà de la limite de ${max}. Découpe l'export en plusieurs fichiers ` +
      `et importe-les l'un après l'autre : les fichiers déjà importés sont ignorés.`,
    uploading: (sent: string, total: string) =>
      `Envoi en cours… ${sent} sur ${total}`,
    uploadCutTitle: "Un envoi a été interrompu",
    uploadCutText: (name: string, sent: string, total: string) =>
      `${sent} sur ${total} de « ${name} » sont arrivés. Choisis à nouveau le même fichier et vérifie : l'envoi reprend là où il s'est arrêté.`,
    runningTitle: (memory: string) => `Import dans « ${memory} »`,
    runningText:
      "palaia importe tout seul : tu peux fermer cette page et tu recevras une notification quand c'est terminé.",
    failedTitle: "L'import s'est arrêté",
    failedText: (reason: string) =>
      `${reason} Ce qui a déjà été importé reste. « Continuer » reprend là où il s'est arrêté.`,
    continueButton: "Continuer",
    reportTitle: "Ce que l'import a fait",
    moreRows: (n: number) =>
      n <= 1 ? "… et 1 de plus." : `… et ${n} de plus.`,
    check: "Vérifier",
    checking: "Vérification…",
    ambiguousTitle: "De quel outil cela provient-il ?",
    ambiguousText: (names: string) =>
      `Ces fichiers peuvent provenir de plusieurs outils : ${names}. Choisis le bon sous « Provient de » et vérifie à nouveau.`,
    errorTitle: "Ça n'a pas marché",
    pollProblemTitle: "palaia n'a pas répondu à l'instant",
    pollProblemText: (reason: string) =>
      `${reason} L'import continue sur le serveur palaia ; cette page redemande chaque seconde.`,
    previewTitle: "Ce qu'un import ferait",
    summary: (memory: string, source: string) =>
      `Dans « ${memory} », lu comme ${source}.`,
    recognised: " (reconnu à ses fichiers)",
    newNotes: "Nouvelles notes",
    newCaptures: "Éléments de la boîte de réception à vérifier",
    alreadyImported: "Déjà importé",
    notImported: "Impossible à importer",
    capturesHint:
      "Les éléments de la boîte de réception sont des choses que personne n'a encore vérifiées. Le curateur les classe ou te demande.",
    skippedTitle: "Non importé",
    fileColumn: "Fichier",
    reasonColumn: "Raison",
    createdList: "Ce qui sera créé",
    importButton: (n: number) =>
      n <= 1 ? `Importer ${n} élément` : `Importer ${n} éléments`,
    tidyQuestion: "Après cet import, palaia doit-elle ranger ?",
    tidyStanding:
      "Cette réponse devient aussi le réglage permanent de cette mémoire. Tu peux le changer à tout moment.",
    tidyRequired: "Réponds à la question ci-dessus pour importer.",
    nothingNew:
      "Rien de nouveau à importer : chaque fichier a déjà été importé ou ne peut pas l'être.",
    importing: "Import en cours…",
    importingProgress: (done: number, total: number) =>
      `Import en cours… ${done} sur ${total}`,
    doneTitle: (n: number, memory: string) =>
      n <= 1
        ? `${n} élément importé dans « ${memory} »`
        : `${n} éléments importés dans « ${memory} »`,
    doneText:
      "Les notes sont dans le dossier imported/, les éléments de la boîte de réception attendent le curateur. Réimporter le même export n'ajoute rien.",
    openMemory: "Ouvrir la mémoire",
    importMore: "Importer d'autres éléments",
    cancelImport: "Annuler cette importation",
    otherOpenTitle: "Une autre importation est ouverte ici",
    otherOpenText: (name: string) =>
      `« ${name} » a été lancée depuis une autre fenêtre ou app. Si tu vérifies un autre fichier, elle reste telle quelle ; annule-la ici si plus personne n'en a besoin.`,
  },
  it: {
    serviceHostedHint: "Cambialo solo se gestisci tu il servizio.",
    serviceAddressHint: (example: string) =>
      `Per esempio ${example}. Il server palaia deve poterlo raggiungere.`,
    serviceKeyHint: (tool: string) =>
      `Creane una nelle impostazioni di ${tool}, se possibile di sola lettura. palaia la conserva cifrata mentre legge, poi la elimina.`,
    serviceReadOnly: (tool: string) => `palaia legge soltanto: in ${tool} non cambia nulla.`,
    wayLabel: "Come",
    wayLive: "Collega direttamente",
    wayFile: "Carica un file di esportazione",
    liveServerLabel: "Server",
    liveServerHint: "I server a cui palaia è già collegato.",
    liveSignInNeeded: (name: string) => `${name} (accesso necessario)`,
    liveOther: "Un altro indirizzo…",
    liveAddressLabel: (tool: string) => `Indirizzo di ${tool}`,
    liveAddressHint: (example: string) =>
      `Lo stesso indirizzo che hai dato alla tua app di AI, per esempio ${example}. Il server palaia deve poterlo raggiungere: se lo strumento gira solo sul tuo computer, carica un file di esportazione o chiedi alla tua app di AI di portarlo qui.`,
    liveKeySummary: "Ho una chiave di accesso",
    liveKeyLabel: "Chiave di accesso",
    liveKeyHint:
      "Solo se lo strumento te ne ha data una. Senza, palaia apre l'accesso dello strumento quando serve.",
    liveReadOnly: (tool: string) =>
      `palaia legge soltanto: in ${tool} non cambia nulla e le tue app di AI non ricevono i suoi strumenti.`,
    liveConnecting: "Collegamento…",
    liveNoAnswer: (reason: string) =>
      `palaia non è riuscito a collegarsi: ${reason}. Controlla l'indirizzo e che lo strumento sia in funzione.`,
    liveKeyRefused: "Lo strumento ha rifiutato questa chiave di accesso. Controllala e riprova.",
    liveOtherTool: (tool: string) =>
      `Questo server risponde, ma non offre ciò che serve a palaia per leggere ${tool}. Controlla che l'indirizzo sia di ${tool} e che ${tool} sia aggiornato.`,
    liveNoSignIn: (reason: string) =>
      `Lo strumento non fa entrare nessuno senza accesso, e palaia non è riuscito ad aprirne uno. Se lo strumento ti ha dato una chiave di accesso, inseriscila qui; altrimenti controlla l'indirizzo. Motivo: ${reason}`,
    fetchingTitle: (server: string) => `Lettura di ${server}`,
    fetchingList: "palaia sta verificando che cosa c'è…",
    fetchingProgress: (done: number, total: number) =>
      `${done} elementi letti su ${total}. Non viene ancora scritto nulla.`,
    unreadTitle: (server: string) => `${server} non è stato letto per intero`,
    unreadText: "La lettura è stata interrotta. Non è stato importato nulla.",
    readAgain: "Leggi di nuovo",
    title: "Importa memoria",
    description:
      "Porta qui ciò che un altro strumento ricorda: collegalo o scegli la sua esportazione, controlla cosa farebbe palaia, poi importa. palaia importa da sola: puoi chiudere questa pagina.",
    back: "Memorie",
    loading: "Caricamento…",
    loadErrorTitle: "Impossibile caricare le opzioni di importazione",
    loadErrorText:
      "palaia non ha restituito le sue memorie e le fonti di importazione.",
    noMemoryTitle: "Nessuna memoria in cui importare",
    noMemoryText: "Crea prima una memoria, poi torna qui.",
    memoryLabel: "Memoria",
    memoryHint:
      "Qui finiscono le note importate. Ciò che contiene già non cambia.",
    sourceLabel: "Proviene da",
    sourceAuto: "Rileva automaticamente",
    sourceHint:
      "Scegli lo strumento per collegarti direttamente, dove è possibile. Un file di esportazione palaia lo riconosce anche da sola.",
    fileLabel: "File di esportazione",
    fileHint: (max: string) =>
      `Uno .zip della cartella esportata, oppure un file di esportazione (ad esempio un .enex di Evernote), fino a ${max}.`,
    tooBig: (size: string, max: string) =>
      `Questo file è di ${size}, oltre il limite di ${max}. Dividi l'esportazione in più file ` +
      `e importali uno dopo l'altro: i file già importati vengono saltati.`,
    uploading: (sent: string, total: string) =>
      `Caricamento… ${sent} di ${total}`,
    uploadCutTitle: "Un caricamento è stato interrotto",
    uploadCutText: (name: string, sent: string, total: string) =>
      `Sono arrivati ${sent} di ${total} di «${name}». Scegli di nuovo lo stesso file e controlla: il caricamento riprende da dove si era fermato.`,
    runningTitle: (memory: string) => `Importazione in «${memory}»`,
    runningText:
      "palaia importa da sola: puoi chiudere questa pagina e riceverai una notifica quando ha finito.",
    failedTitle: "L'importazione si è fermata",
    failedText: (reason: string) =>
      `${reason} Ciò che è già stato importato resta. «Continua» riprende da dove si era fermata.`,
    continueButton: "Continua",
    reportTitle: "Cosa ha fatto l'importazione",
    moreRows: (n: number) => (n === 1 ? "… e 1 altro." : `… e altri ${n}.`),
    check: "Controlla",
    checking: "Controllo…",
    ambiguousTitle: "Da quale strumento proviene?",
    ambiguousText: (names: string) =>
      `Questi file potrebbero provenire da più di uno strumento: ${names}. Scegli quello giusto sotto «Proviene da» e controlla di nuovo.`,
    errorTitle: "Non ha funzionato",
    pollProblemTitle: "palaia non ha risposto proprio ora",
    pollProblemText: (reason: string) =>
      `${reason} L'importazione continua sul server palaia; questa pagina richiede lo stato ogni secondo.`,
    previewTitle: "Cosa farebbe un'importazione",
    summary: (memory: string, source: string) =>
      `In «${memory}», letto come ${source}.`,
    recognised: " (riconosciuto dai suoi file)",
    newNotes: "Note nuove",
    newCaptures: "Elementi della posta in arrivo da controllare",
    alreadyImported: "Già importato",
    notImported: "Non importabile",
    capturesHint:
      "Gli elementi della posta in arrivo sono cose che nessuno ha ancora controllato. Il curatore le archivia o ti chiede.",
    skippedTitle: "Non importato",
    fileColumn: "File",
    reasonColumn: "Motivo",
    createdList: "Cosa viene creato",
    importButton: (n: number) =>
      n === 1 ? "Importa 1 elemento" : `Importa ${n} elementi`,
    tidyQuestion: "Dopo questa importazione, palaia deve riordinare?",
    tidyStanding:
      "Questa risposta diventa anche l'impostazione fissa di questa memoria. Puoi cambiarla quando vuoi.",
    tidyRequired: "Rispondi alla domanda qui sopra per importare.",
    nothingNew:
      "Niente di nuovo da importare: ogni file è già stato importato oppure non è importabile.",
    importing: "Importazione…",
    importingProgress: (done: number, total: number) =>
      `Importazione… ${done} di ${total}`,
    doneTitle: (n: number, memory: string) =>
      n === 1
        ? `1 elemento importato in «${memory}»`
        : `${n} elementi importati in «${memory}»`,
    doneText:
      "Le note sono nella cartella imported/, gli elementi della posta in arrivo aspettano il curatore. Importare di nuovo la stessa esportazione non aggiunge nulla.",
    openMemory: "Apri la memoria",
    importMore: "Importa altro",
    cancelImport: "Annulla questa importazione",
    otherOpenTitle: "Qui c'è un'altra importazione aperta",
    otherOpenText: (name: string) =>
      `“${name}” è stata avviata da un'altra finestra o app. Se controlli un altro file, resta com'è; annullala qui se non serve più a nessuno.`,
  },
});
