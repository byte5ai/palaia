/**
 * Settings › Backups (SPEC-604), in English, German, Spanish, French and
 * Italian — see `lib/i18n.ts`. What the hub sends (a failed run's reason, an
 * API error) stays as it comes; so do commands, file names and the config
 * example.
 */
import type { ReactNode } from "react";

import { fullStop } from "../lib/format";
import { defineMessages } from "../lib/i18n";

export const backupsMessages = defineMessages("backups", {
  en: {
    title: "Backups",
    description: "Keep a copy of your memories and settings somewhere safe.",
    settings: "Settings",
    loadFailedTitle: "Couldn't load your backups",
    loadFailedText: "palaia answered with an error.",
    loading: "Loading your backups…",
    saving: "Saving…",
    cancel: "Cancel",
    copy: "Copy",
    commandCopied: "Command copied.",
    copyFailed: "Couldn't copy. Select the text and copy it yourself.",
    blockedFootnote:
      "Automatic backups and copies to Git are set up here too, once dashboard sign-in is on.",
    ranBackup: (name: string, artifact: string) => `Backed up into ${name}: ${artifact}`,

    // Relative times (the page's own words; `formatRelative` is English only).

    // Sizes and intervals
    bytes: (n: number) => `${n} bytes`,
    kb: (n: string) => `${n} KB`,
    mb: (n: string) => `${n} MB`,
    gb: (n: string) => `${n} GB`,
    everyDay: "Every day",
    everyDays: (n: number) => `Every ${n} days`,
    everyHour: "Every hour",
    everyHours: (n: number) => `Every ${n} h`,
    keepsAll: "keeps every backup",
    keepsNewest: (n: number) => `keeps the newest ${n}`,
    kindFolder: "Folder",
    whoSchedule: "on schedule",
    whoRequest: "on request",

    whatsIncluded:
      "Every memory in palaia's data folder with its history, palaia's settings, your owner " +
      "account, every AI app's access key, keys saved for add-ons and connected tools, and your " +
      "automations and webhooks. Not included: a memory you created in another folder, and what an " +
      "add-on saved for itself, for example a watchlist. On a new server that add-on starts " +
      "without it. The search index is left out. palaia rebuilds it from your notes after a " +
      "restore.",

    // Server-side help
    storeHelp: (store: string) =>
      `${store} runs palaia in its own container. Open a terminal for the palaia app there and run this. It writes the file into the folder you are in:`,
    installerHelp: "Installed with the palaia installer or Docker Compose, run this on the server:",
    plainHelp: "Installed without Docker, run this instead:",
    eitherWay: "Either way you get one file in the folder you ran it in. Store it like a password.",

    // Blocked: dashboard sign-in is off
    signInOnRestart:
      "Dashboard sign-in is turned on. After the restart, sign in and download your backup here.",
    needsSignInTitle: "Backups need dashboard sign-in",
    createOwner: "Create the owner account",
    turningOn: "Turning on…",
    turnOn: "Turn on dashboard sign-in",
    needsSignInText: "Backups contain your access keys, so palaia only offers them after you sign in.",
    needsOwnerFirst: "Sign-in needs an owner account first.",
    restartsOnce: "palaia restarts once to apply it.",
    backUpFromServer: "Back up from the server instead",

    // Memories kept outside the data folder
    outsideTitleOne: (key: string) => `“${key}” is not in the backup`,
    outsideTitleMany: (n: number) => `${n} memories are not in the backup`,
    outsideTextOne:
      "It is kept in a folder outside palaia’s data folder. Back up that folder yourself:",
    outsideTextMany:
      "They are kept in a folder outside palaia’s data folder. Back up these folders yourself:",

    // The backup card
    backupTitle: "Backup",
    backupDescription: "Download a copy of your memories and settings.",
    backedUpAgo: (when: string) => `Backed up ${when}`,
    lastFailed: "Last backup failed",
    preparing: "Preparing the file…",
    download: "Download backup",
    encryptedStrong: "Encrypted with your backup password.",
    encryptedText: "The file holds private data and access keys. Only that password opens it.",
    plainStrong: "Includes private data and access keys.",
    plainText: "Anyone with the file can use them, so store it like a password.",
    whatsIncludedTitle: "What's included?",
    howToRestore: "How to restore a backup",

    // The backup password
    passwordTitle: "Backup password",
    passwordDescription: "Encrypts every backup, so a copied file is useless without it.",
    passwordSet: "Set",
    passwordNotSet: "Not set",
    currentPassword: "Current backup password",
    newPassword: "New backup password",
    passwordHint: (n: number) => `At least ${n} characters.`,
    passwordTooShort: (n: number) => `Use at least ${n} characters.`,
    typeAgain: "Type it again",
    passwordMismatch: "The two passwords are not the same.",
    changePassword: "Change password",
    setNewPassword: "Set new password",
    setPassword: "Set backup password",
    passwordChanged: "Backup password changed.",
    newPasswordSet: "New backup password set.",
    passwordSetToast: "Backup password set. Every backup from now on is encrypted.",
    losePasswordTitle: "If you lose this password, its backups are lost",
    losePasswordText:
      "Nobody can open a backup without the password it was written with, palaia included. Write it down somewhere safe, for example in your password manager.",
    onceSet:
      "Once it is set, every backup is encrypted: the download here, the automatic ones into folders and the ones made on the server. palaia needs it before it can keep keys for other services.",
    everyEncrypted:
      "Every backup is encrypted. To restore one you need the file and the password it was written with.",
    forgotIt: "I forgot it",
    changeNote: "Backups made before the change still need the old password.",
    forgotTitle: "Backups made so far still need the old password",
    forgotText:
      "palaia makes a new key for the new password. It protects new backups only. It cannot open the ones made before.",

    // Automatic backups
    autoTitle: "Automatic backups",
    autoDescription:
      "palaia can save a backup into a folder by itself, for example an external drive.",
    off: "Off",
    noFolders: "No backup folders yet.",
    onlyWhenAsked: "palaia backs up into these folders only when you ask.",
    howToAddFolder: "How to add a folder",
    changeFolders: "Change folders or schedule",
    configHelp: (config: ReactNode) => (
      <>
        Folders and the schedule are set in {config} on the server palaia runs on. For example, a
        folder that keeps a week of daily backups:
      </>
    ),
    thenRestart: "Then restart palaia.",
    moreAboutFolders: "More about backup folders",
    noRunYet: "No backup written here yet.",
    backedUp: "Backed up",
    failed: "Failed",
    backingUpNow: "Backing up now.",
    nextRun: (next: string, lastStarted: string | null) =>
      `Next: ${next}${lastStarted !== null ? ` · last started ${lastStarted}` : ""}.`,
    backUpNowAria: (name: string) => `Back up now into ${name}`,
    backingUp: "Backing up…",
    backUpNow: "Back up now",

    // Copy notes to Git
    gitTitle: "Copy notes to Git",
    gitDescription: (scheduled: boolean) =>
      `Push a memory's notes and history to a private Git repository. No keys are included.${
        scheduled ? " Every scheduled backup copies them too." : " They are copied when you ask."
      }`,
    gitLoadFailed: "Couldn't load your memories",
    gitLoading: "Loading your memories…",
    noMemories: "No memories yet.",
    notCopied: "Not copied anywhere.",
    branchLine: (url: ReactNode, branch: ReactNode) => (
      <>
        {url} · branch {branch}
      </>
    ),
    notCopiedYet: "Not copied yet.",
    copied: "Copied",
    legacyText: (secret: ReactNode) => (
      <>
        The saved key {secret} was used for this copy and is also named by a connected tool. palaia
        uses it for neither until you say whose it is.
      </>
    ),
    legacyPush: "It's this copy's",
    legacyConnector: "It's the tool's",
    copyNowAria: (vault: string) => `Copy ${vault} now`,
    copying: "Copying…",
    copyNow: "Copy now",
    change: "Change",
    stopCopyingAria: (vault: string) => `Stop copying ${vault}`,
    stopCopying: "Stop copying",
    stopCopyingTitle: (vault: string) => `Stop copying ${vault} to Git?`,
    stopCopyingText:
      "palaia forgets the address of the repository. The notes in palaia and the copy that is already there stay.",
    stopCopyingToken:
      "The access token is deleted. To copy again, you need to enter a token, usually a new one from your Git host.",
    setUp: "Set up",
    copiedToGit: (vault: string) => `Copied ${vault} to Git.`,
    copiesAgain: (vault: string) => `${vault} copies with it again.`,
    leftForTool: "Left for the tool.",
    noLongerCopied: (vault: string) => `${vault} is no longer copied to Git.`,
    savedWhere: (vault: string) => `Saved where ${vault} is copied.`,
    repoAddress: "Repository address",
    repoAddressHint: "The https address of an empty repository you own.",
    branch: "Branch",
    branchHint:
      "palaia never overwrites changes it didn't make. Use a branch only this memory writes to.",
    userName: "User name",
    userNameHint: "Leave empty for GitHub. Other hosts may want your account name.",
    accessToken: "Access token",
    tokenStored: "Stored — type a new one to replace it",
    tokenHint: (hasToken: boolean) =>
      `A token from your Git host that may write to this repository (on GitHub: a fine-grained token with "Contents: read and write"). palaia stores it encrypted and never shows it again.${
        hasToken ? " Leave empty to keep the stored one." : ""
      }`,
    save: "Save",
  },
  de: {
    title: "Backups",
    description: "Bewahre eine Kopie deiner Gedächtnisse und Einstellungen an einem sicheren Ort auf.",
    settings: "Einstellungen",
    loadFailedTitle: "Deine Backups konnten nicht geladen werden",
    loadFailedText: "palaia hat mit einem Fehler geantwortet.",
    loading: "Deine Backups werden geladen …",
    saving: "Speichert …",
    cancel: "Abbrechen",
    copy: "Kopieren",
    commandCopied: "Befehl kopiert.",
    copyFailed: "Kopieren hat nicht geklappt. Markiere den Text und kopiere ihn selbst.",
    blockedFootnote:
      "Automatische Backups und Kopien nach Git richtest du hier ebenfalls ein, sobald die Dashboard-Anmeldung eingeschaltet ist.",
    ranBackup: (name: string, artifact: string) => `In ${name} gesichert: ${artifact}`,


    bytes: (n: number) => `${n} Bytes`,
    kb: (n: string) => `${n} KB`,
    mb: (n: string) => `${n} MB`,
    gb: (n: string) => `${n} GB`,
    everyDay: "Jeden Tag",
    everyDays: (n: number) => `Alle ${n} Tage`,
    everyHour: "Jede Stunde",
    everyHours: (n: number) => `Alle ${n} Std.`,
    keepsAll: "behält jedes Backup",
    keepsNewest: (n: number) => (n === 1 ? "behält das neueste" : `behält die neuesten ${n}`),
    kindFolder: "Ordner",
    whoSchedule: "nach Zeitplan",
    whoRequest: "auf Anfrage",

    whatsIncluded:
      "Jedes Gedächtnis im Datenordner von palaia samt Verlauf, die Einstellungen von palaia, " +
      "dein Inhaber-Konto, der Zugangsschlüssel jeder KI-App, gespeicherte Schlüssel für " +
      "Add-ons und verbundene Tools sowie deine Automationen und Webhooks. Nicht dabei sind " +
      "ein Gedächtnis, das du in einem anderen Ordner angelegt hast, und was ein Add-on selbst " +
      "gespeichert hat, zum Beispiel eine Beobachtungsliste. Auf einem neuen Server startet das " +
      "Add-on ohne diese Daten. Der Suchindex fehlt. palaia baut ihn nach einer " +
      "Wiederherstellung aus deinen Notizen neu auf.",

    storeHelp: (store: string) =>
      `${store} führt palaia in einem eigenen Container aus. Öffne dort ein Terminal für die palaia-App und führe das hier aus. Die Datei landet im Ordner, in dem du gerade bist:`,
    installerHelp:
      "Mit dem palaia-Installer oder Docker Compose installiert? Führe das auf dem Server aus:",
    plainHelp: "Ohne Docker installiert? Führe stattdessen das hier aus:",
    eitherWay:
      "In beiden Fällen bekommst du eine Datei in dem Ordner, in dem du den Befehl ausgeführt hast. Bewahre sie wie ein Passwort auf.",

    signInOnRestart:
      "Die Dashboard-Anmeldung ist eingeschaltet. Melde dich nach dem Neustart an und lade dein Backup hier herunter.",
    needsSignInTitle: "Backups brauchen die Dashboard-Anmeldung",
    createOwner: "Inhaber-Konto anlegen",
    turningOn: "Wird eingeschaltet …",
    turnOn: "Dashboard-Anmeldung einschalten",
    needsSignInText:
      "Backups enthalten deine Zugangsschlüssel, deshalb bietet palaia sie erst nach der Anmeldung an.",
    needsOwnerFirst: "Für die Anmeldung brauchst du zuerst ein Inhaber-Konto.",
    restartsOnce: "palaia startet einmal neu, um das zu übernehmen.",
    backUpFromServer: "Stattdessen vom Server aus sichern",

    outsideTitleOne: (key: string) => `„${key}“ ist nicht im Backup`,
    outsideTitleMany: (n: number) => `${n} Gedächtnisse sind nicht im Backup`,
    outsideTextOne:
      "Es liegt in einem Ordner außerhalb des Datenordners von palaia. Sichere diesen Ordner selbst:",
    outsideTextMany:
      "Sie liegen in Ordnern außerhalb des Datenordners von palaia. Sichere diese Ordner selbst:",

    backupTitle: "Backup",
    backupDescription: "Lade eine Kopie deiner Gedächtnisse und Einstellungen herunter.",
    backedUpAgo: (when: string) => `Gesichert ${when}`,
    lastFailed: "Letztes Backup fehlgeschlagen",
    preparing: "Datei wird vorbereitet …",
    download: "Backup herunterladen",
    encryptedStrong: "Mit deinem Backup-Passwort verschlüsselt.",
    encryptedText:
      "Die Datei enthält private Daten und Zugangsschlüssel. Nur dieses Passwort öffnet sie.",
    plainStrong: "Enthält private Daten und Zugangsschlüssel.",
    plainText: "Wer die Datei hat, kann sie nutzen. Bewahre sie deshalb wie ein Passwort auf.",
    whatsIncludedTitle: "Was ist enthalten?",
    howToRestore: "So stellst du ein Backup wieder her",

    passwordTitle: "Backup-Passwort",
    passwordDescription:
      "Verschlüsselt jedes Backup, damit eine kopierte Datei ohne das Passwort nutzlos ist.",
    passwordSet: "Festgelegt",
    passwordNotSet: "Nicht festgelegt",
    currentPassword: "Aktuelles Backup-Passwort",
    newPassword: "Neues Backup-Passwort",
    passwordHint: (n: number) => `Mindestens ${n} Zeichen.`,
    passwordTooShort: (n: number) => `Nimm mindestens ${n} Zeichen.`,
    typeAgain: "Noch einmal eingeben",
    passwordMismatch: "Die beiden Passwörter stimmen nicht überein.",
    changePassword: "Passwort ändern",
    setNewPassword: "Neues Passwort festlegen",
    setPassword: "Backup-Passwort festlegen",
    passwordChanged: "Backup-Passwort geändert.",
    newPasswordSet: "Neues Backup-Passwort festgelegt.",
    passwordSetToast: "Backup-Passwort festgelegt. Ab jetzt ist jedes Backup verschlüsselt.",
    losePasswordTitle: "Wenn du dieses Passwort verlierst, sind die zugehörigen Backups verloren",
    losePasswordText:
      "Niemand kann ein Backup ohne das Passwort öffnen, mit dem es geschrieben wurde, auch palaia nicht. Schreib es dir an einem sicheren Ort auf, zum Beispiel in deinem Passwortmanager.",
    onceSet:
      "Sobald es festgelegt ist, wird jedes Backup verschlüsselt: der Download hier, die automatischen Backups in Ordner und die, die auf dem Server entstehen. palaia braucht es, bevor es Schlüssel für andere Dienste aufbewahren kann.",
    everyEncrypted:
      "Jedes Backup ist verschlüsselt. Zum Wiederherstellen brauchst du die Datei und das Passwort, mit dem sie geschrieben wurde.",
    forgotIt: "Ich habe es vergessen",
    changeNote: "Backups, die vor der Änderung entstanden sind, brauchen weiter das alte Passwort.",
    forgotTitle: "Bisherige Backups brauchen weiter das alte Passwort",
    forgotText:
      "palaia erzeugt einen neuen Schlüssel für das neue Passwort. Er schützt nur neue Backups. Die früheren kann er nicht öffnen.",

    autoTitle: "Automatische Backups",
    autoDescription:
      "palaia kann ein Backup von selbst in einem Ordner speichern, zum Beispiel auf einer externen Festplatte.",
    off: "Aus",
    noFolders: "Noch keine Backup-Ordner.",
    onlyWhenAsked: "palaia sichert nur dann in diese Ordner, wenn du es verlangst.",
    howToAddFolder: "So fügst du einen Ordner hinzu",
    changeFolders: "Ordner oder Zeitplan ändern",
    configHelp: (config: ReactNode) => (
      <>
        Ordner und Zeitplan legst du in {config} auf dem Server fest, auf dem palaia läuft. Zum
        Beispiel ein Ordner, der eine Woche täglicher Backups aufbewahrt:
      </>
    ),
    thenRestart: "Starte palaia danach neu.",
    moreAboutFolders: "Mehr zu Backup-Ordnern",
    noRunYet: "Hier wurde noch kein Backup geschrieben.",
    backedUp: "Gesichert",
    failed: "Fehlgeschlagen",
    backingUpNow: "Backup läuft gerade.",
    nextRun: (next: string, lastStarted: string | null) =>
      fullStop(`Nächstes: ${next}${lastStarted !== null ? ` · zuletzt gestartet ${lastStarted}` : ""}`),
    backUpNowAria: (name: string) => `Jetzt in ${name} sichern`,
    backingUp: "Sichert …",
    backUpNow: "Jetzt sichern",

    gitTitle: "Notizen nach Git kopieren",
    gitDescription: (scheduled: boolean) =>
      `Schiebe die Notizen und den Verlauf eines Gedächtnisses in ein privates Git-Repository. Schlüssel sind nicht dabei.${
        scheduled
          ? " Jedes geplante Backup kopiert sie ebenfalls."
          : " Sie werden kopiert, wenn du es verlangst."
      }`,
    gitLoadFailed: "Deine Gedächtnisse konnten nicht geladen werden",
    gitLoading: "Deine Gedächtnisse werden geladen …",
    noMemories: "Noch keine Gedächtnisse.",
    notCopied: "Nirgendwohin kopiert.",
    branchLine: (url: ReactNode, branch: ReactNode) => (
      <>
        {url} · Branch {branch}
      </>
    ),
    notCopiedYet: "Noch nicht kopiert.",
    copied: "Kopiert",
    legacyText: (secret: ReactNode) => (
      <>
        Der gespeicherte Schlüssel {secret} wurde für diese Kopie genutzt und wird auch von einem
        verbundenen Tool genannt. palaia nutzt ihn für keins von beiden, bis du sagst, wem er
        gehört.
      </>
    ),
    legacyPush: "Er gehört zu dieser Kopie",
    legacyConnector: "Er gehört zum Tool",
    copyNowAria: (vault: string) => `${vault} jetzt kopieren`,
    copying: "Kopiert …",
    copyNow: "Jetzt kopieren",
    change: "Ändern",
    stopCopyingAria: (vault: string) => `Kopieren von ${vault} beenden`,
    stopCopying: "Nicht mehr kopieren",
    stopCopyingTitle: (vault: string) => `${vault} nicht mehr nach Git kopieren?`,
    stopCopyingText:
      "palaia vergisst die Adresse des Repositorys. Die Notizen in palaia und die Kopie, die dort schon liegt, bleiben.",
    stopCopyingToken:
      "Das Zugriffstoken wird gelöscht. Um wieder zu kopieren, musst du ein Token eingeben, meist ein neues von deinem Git-Anbieter.",
    setUp: "Einrichten",
    copiedToGit: (vault: string) => `${vault} nach Git kopiert.`,
    copiesAgain: (vault: string) => `${vault} kopiert wieder mit ihm.`,
    leftForTool: "Dem Tool überlassen.",
    noLongerCopied: (vault: string) => `${vault} wird nicht mehr nach Git kopiert.`,
    savedWhere: (vault: string) => `Ziel für die Kopie von ${vault} gespeichert.`,
    repoAddress: "Adresse des Repositorys",
    repoAddressHint: "Die https-Adresse eines leeren Repositorys, das dir gehört.",
    branch: "Branch",
    branchHint:
      "palaia überschreibt nie Änderungen, die es nicht selbst gemacht hat. Nimm einen Branch, in den nur dieses Gedächtnis schreibt.",
    userName: "Benutzername",
    userNameHint: "Für GitHub leer lassen. Andere Anbieter wollen eventuell deinen Kontonamen.",
    accessToken: "Zugriffstoken",
    tokenStored: "Gespeichert – gib ein neues ein, um es zu ersetzen",
    tokenHint: (hasToken: boolean) =>
      `Ein Token deines Git-Anbieters, das in dieses Repository schreiben darf (bei GitHub: ein feingranulares Token mit „Contents: read and write“). palaia speichert es verschlüsselt und zeigt es nie wieder an.${
        hasToken ? " Leer lassen, um das gespeicherte zu behalten." : ""
      }`,
    save: "Speichern",
  },
  es: {
    title: "Copias de seguridad",
    description: "Guarda una copia de tus memorias y ajustes en un lugar seguro.",
    settings: "Ajustes",
    loadFailedTitle: "No se pudieron cargar tus copias de seguridad",
    loadFailedText: "palaia respondió con un error.",
    loading: "Cargando tus copias de seguridad…",
    saving: "Guardando…",
    cancel: "Cancelar",
    copy: "Copiar",
    commandCopied: "Comando copiado.",
    copyFailed: "No se pudo copiar. Selecciona el texto y cópialo tú.",
    blockedFootnote:
      "Las copias de seguridad automáticas y las copias a Git también se configuran aquí, cuando el inicio de sesión del panel esté activado.",
    ranBackup: (name: string, artifact: string) => `Copia guardada en ${name}: ${artifact}`,


    bytes: (n: number) => `${n} bytes`,
    kb: (n: string) => `${n} KB`,
    mb: (n: string) => `${n} MB`,
    gb: (n: string) => `${n} GB`,
    everyDay: "Cada día",
    everyDays: (n: number) => `Cada ${n} días`,
    everyHour: "Cada hora",
    everyHours: (n: number) => `Cada ${n} h`,
    keepsAll: "conserva todas las copias",
    keepsNewest: (n: number) => (n === 1 ? "conserva la más reciente" : `conserva las ${n} más recientes`),
    kindFolder: "Carpeta",
    whoSchedule: "programada",
    whoRequest: "a petición",

    whatsIncluded:
      "Todas las memorias de la carpeta de datos de palaia con su historial, los ajustes de " +
      "palaia, tu cuenta de propietario, la clave de acceso de cada app de IA, las claves " +
      "guardadas para complementos y herramientas conectadas, y tus automatizaciones y " +
      "webhooks. No se incluyen una memoria que creaste en otra carpeta ni lo que un complemento " +
      "guardó él mismo, por ejemplo una lista de seguimiento. En un servidor nuevo, ese " +
      "complemento empieza sin esos datos. El índice de búsqueda se deja fuera. palaia lo " +
      "reconstruye a partir de tus notas después de restaurar.",

    storeHelp: (store: string) =>
      `${store} ejecuta palaia en su propio contenedor. Abre allí un terminal de la app palaia y ejecuta esto. Escribe el archivo en la carpeta en la que estás:`,
    installerHelp:
      "Si lo instalaste con el instalador de palaia o con Docker Compose, ejecuta esto en el servidor:",
    plainHelp: "Si lo instalaste sin Docker, ejecuta esto en su lugar:",
    eitherWay:
      "En ambos casos obtienes un archivo en la carpeta desde la que lo ejecutaste. Guárdalo como una contraseña.",

    signInOnRestart:
      "El inicio de sesión del panel está activado. Tras el reinicio, inicia sesión y descarga aquí tu copia de seguridad.",
    needsSignInTitle: "Las copias de seguridad necesitan el inicio de sesión del panel",
    createOwner: "Crear la cuenta de propietario",
    turningOn: "Activando…",
    turnOn: "Activar el inicio de sesión del panel",
    needsSignInText:
      "Las copias de seguridad contienen tus claves de acceso, así que palaia solo las ofrece después de iniciar sesión.",
    needsOwnerFirst: "Para iniciar sesión primero necesitas una cuenta de propietario.",
    restartsOnce: "palaia se reinicia una vez para aplicarlo.",
    backUpFromServer: "Hacer la copia desde el servidor",

    outsideTitleOne: (key: string) => `«${key}» no está en la copia de seguridad`,
    outsideTitleMany: (n: number) => `${n} memorias no están en la copia de seguridad`,
    outsideTextOne:
      "Está en una carpeta fuera de la carpeta de datos de palaia. Haz tú mismo la copia de esa carpeta:",
    outsideTextMany:
      "Están en carpetas fuera de la carpeta de datos de palaia. Haz tú mismo la copia de esas carpetas:",

    backupTitle: "Copia de seguridad",
    backupDescription: "Descarga una copia de tus memorias y ajustes.",
    backedUpAgo: (when: string) => `Copia hecha ${when}`,
    lastFailed: "La última copia falló",
    preparing: "Preparando el archivo…",
    download: "Descargar copia de seguridad",
    encryptedStrong: "Cifrada con tu contraseña de copia de seguridad.",
    encryptedText:
      "El archivo contiene datos privados y claves de acceso. Solo esa contraseña lo abre.",
    plainStrong: "Incluye datos privados y claves de acceso.",
    plainText: "Cualquiera que tenga el archivo puede usarlos, así que guárdalo como una contraseña.",
    whatsIncludedTitle: "¿Qué incluye?",
    howToRestore: "Cómo restaurar una copia de seguridad",

    passwordTitle: "Contraseña de la copia de seguridad",
    passwordDescription:
      "Cifra cada copia de seguridad, para que un archivo copiado no sirva de nada sin ella.",
    passwordSet: "Establecida",
    passwordNotSet: "Sin establecer",
    currentPassword: "Contraseña actual de la copia de seguridad",
    newPassword: "Nueva contraseña de la copia de seguridad",
    passwordHint: (n: number) => `Al menos ${n} caracteres.`,
    passwordTooShort: (n: number) => `Usa al menos ${n} caracteres.`,
    typeAgain: "Escríbela otra vez",
    passwordMismatch: "Las dos contraseñas no coinciden.",
    changePassword: "Cambiar contraseña",
    setNewPassword: "Establecer nueva contraseña",
    setPassword: "Establecer contraseña de la copia de seguridad",
    passwordChanged: "Contraseña de la copia de seguridad cambiada.",
    newPasswordSet: "Nueva contraseña de la copia de seguridad establecida.",
    passwordSetToast:
      "Contraseña de la copia de seguridad establecida. A partir de ahora, cada copia se cifra.",
    losePasswordTitle: "Si pierdes esta contraseña, pierdes sus copias de seguridad",
    losePasswordText:
      "Nadie puede abrir una copia de seguridad sin la contraseña con la que se escribió, ni siquiera palaia. Apúntala en un lugar seguro, por ejemplo en tu gestor de contraseñas.",
    onceSet:
      "Una vez establecida, cada copia de seguridad se cifra: la descarga de aquí, las automáticas en carpetas y las que se hacen en el servidor. palaia la necesita antes de poder guardar claves de otros servicios.",
    everyEncrypted:
      "Cada copia de seguridad está cifrada. Para restaurar una necesitas el archivo y la contraseña con la que se escribió.",
    forgotIt: "La he olvidado",
    changeNote: "Las copias hechas antes del cambio siguen necesitando la contraseña anterior.",
    forgotTitle: "Las copias hechas hasta ahora siguen necesitando la contraseña anterior",
    forgotText:
      "palaia crea una clave nueva para la nueva contraseña. Solo protege las copias nuevas. No puede abrir las anteriores.",

    autoTitle: "Copias de seguridad automáticas",
    autoDescription:
      "palaia puede guardar una copia de seguridad en una carpeta por sí solo, por ejemplo en un disco externo.",
    off: "Desactivadas",
    noFolders: "Aún no hay carpetas de copia de seguridad.",
    onlyWhenAsked: "palaia solo hace copias en estas carpetas cuando se lo pides.",
    howToAddFolder: "Cómo añadir una carpeta",
    changeFolders: "Cambiar carpetas o programación",
    configHelp: (config: ReactNode) => (
      <>
        Las carpetas y la programación se definen en {config} en el servidor donde se ejecuta
        palaia. Por ejemplo, una carpeta que conserva una semana de copias diarias:
      </>
    ),
    thenRestart: "Después reinicia palaia.",
    moreAboutFolders: "Más sobre las carpetas de copia de seguridad",
    noRunYet: "Aún no se ha escrito ninguna copia aquí.",
    backedUp: "Copia hecha",
    failed: "Falló",
    backingUpNow: "Haciendo la copia ahora.",
    nextRun: (next: string, lastStarted: string | null) =>
      `Próxima: ${next}${lastStarted !== null ? ` · última iniciada ${lastStarted}` : ""}.`,
    backUpNowAria: (name: string) => `Hacer copia ahora en ${name}`,
    backingUp: "Haciendo la copia…",
    backUpNow: "Hacer copia ahora",

    gitTitle: "Copiar notas a Git",
    gitDescription: (scheduled: boolean) =>
      `Envía las notas y el historial de una memoria a un repositorio Git privado. No se incluyen claves.${
        scheduled
          ? " Cada copia de seguridad programada también las copia."
          : " Se copian cuando se lo pides."
      }`,
    gitLoadFailed: "No se pudieron cargar tus memorias",
    gitLoading: "Cargando tus memorias…",
    noMemories: "Aún no hay memorias.",
    notCopied: "No se copia a ningún sitio.",
    branchLine: (url: ReactNode, branch: ReactNode) => (
      <>
        {url} · rama {branch}
      </>
    ),
    notCopiedYet: "Aún sin copiar.",
    copied: "Copiado",
    legacyText: (secret: ReactNode) => (
      <>
        La clave guardada {secret} se usaba para esta copia y también la nombra una herramienta
        conectada. palaia no la usa para ninguna de las dos hasta que digas de quién es.
      </>
    ),
    legacyPush: "Es de esta copia",
    legacyConnector: "Es de la herramienta",
    copyNowAria: (vault: string) => `Copiar ${vault} ahora`,
    copying: "Copiando…",
    copyNow: "Copiar ahora",
    change: "Cambiar",
    stopCopyingAria: (vault: string) => `Dejar de copiar ${vault}`,
    stopCopying: "Dejar de copiar",
    stopCopyingTitle: (vault: string) => `¿Dejar de copiar ${vault} a Git?`,
    stopCopyingText:
      "palaia olvida la dirección del repositorio. Las notas en palaia y la copia que ya está allí se conservan.",
    stopCopyingToken:
      "El token de acceso se elimina. Para volver a copiar, tienes que introducir un token, normalmente uno nuevo de tu servidor Git.",
    setUp: "Configurar",
    copiedToGit: (vault: string) => `${vault} copiada a Git.`,
    copiesAgain: (vault: string) => `${vault} vuelve a copiarse con ella.`,
    leftForTool: "Se deja para la herramienta.",
    noLongerCopied: (vault: string) => `${vault} ya no se copia a Git.`,
    savedWhere: (vault: string) => `Guardado el destino de la copia de ${vault}.`,
    repoAddress: "Dirección del repositorio",
    repoAddressHint: "La dirección https de un repositorio vacío que sea tuyo.",
    branch: "Rama",
    branchHint:
      "palaia nunca sobrescribe cambios que no hizo él. Usa una rama en la que solo escriba esta memoria.",
    userName: "Nombre de usuario",
    userNameHint: "Déjalo vacío para GitHub. Otros servidores pueden pedir el nombre de tu cuenta.",
    accessToken: "Token de acceso",
    tokenStored: "Guardado: escribe uno nuevo para reemplazarlo",
    tokenHint: (hasToken: boolean) =>
      `Un token de tu servidor Git que pueda escribir en este repositorio (en GitHub: un token de acceso detallado con «Contents: read and write»). palaia lo guarda cifrado y no lo vuelve a mostrar.${
        hasToken ? " Déjalo vacío para conservar el guardado." : ""
      }`,
    save: "Guardar",
  },
  fr: {
    title: "Sauvegardes",
    description: "Garde une copie de tes mémoires et de tes réglages en lieu sûr.",
    settings: "Réglages",
    loadFailedTitle: "Impossible de charger tes sauvegardes",
    loadFailedText: "palaia a répondu par une erreur.",
    loading: "Chargement de tes sauvegardes…",
    saving: "Enregistrement…",
    cancel: "Annuler",
    copy: "Copier",
    commandCopied: "Commande copiée.",
    copyFailed: "Impossible de copier. Sélectionne le texte et copie-le toi-même.",
    blockedFootnote:
      "Les sauvegardes automatiques et les copies vers Git se configurent aussi ici, une fois la connexion au tableau de bord activée.",
    ranBackup: (name: string, artifact: string) => `Sauvegarde faite dans ${name} : ${artifact}`,


    bytes: (n: number) => `${n} octets`,
    kb: (n: string) => `${n} Ko`,
    mb: (n: string) => `${n} Mo`,
    gb: (n: string) => `${n} Go`,
    everyDay: "Tous les jours",
    everyDays: (n: number) => `Tous les ${n} jours`,
    everyHour: "Toutes les heures",
    everyHours: (n: number) => `Toutes les ${n} h`,
    keepsAll: "garde toutes les sauvegardes",
    keepsNewest: (n: number) => (n === 1 ? "garde la plus récente" : `garde les ${n} plus récentes`),
    kindFolder: "Dossier",
    whoSchedule: "planifiée",
    whoRequest: "à la demande",

    whatsIncluded:
      "Toutes les mémoires du dossier de données de palaia avec leur historique, les réglages " +
      "de palaia, ton compte propriétaire, la clé d'accès de chaque app d'IA, les clés " +
      "enregistrées pour les modules et les outils connectés, ainsi que tes automatisations et " +
      "webhooks. Ne sont pas inclus une mémoire créée dans un autre dossier et ce qu'un module a " +
      "enregistré lui-même, par exemple une liste de suivi. Sur un nouveau serveur, ce module " +
      "démarre sans ces données. L'index de recherche est laissé de côté. palaia le " +
      "reconstruit à partir de tes notes après une restauration.",

    storeHelp: (store: string) =>
      `${store} fait tourner palaia dans son propre conteneur. Ouvre-y un terminal pour l'app palaia et lance ceci. Le fichier est écrit dans le dossier où tu te trouves :`,
    installerHelp:
      "Installé avec l'installateur de palaia ou avec Docker Compose ? Lance ceci sur le serveur :",
    plainHelp: "Installé sans Docker ? Lance plutôt ceci :",
    eitherWay:
      "Dans les deux cas, tu obtiens un fichier dans le dossier où tu as lancé la commande. Garde-le comme un mot de passe.",

    signInOnRestart:
      "La connexion au tableau de bord est activée. Après le redémarrage, connecte-toi et télécharge ta sauvegarde ici.",
    needsSignInTitle: "Les sauvegardes demandent la connexion au tableau de bord",
    createOwner: "Créer le compte propriétaire",
    turningOn: "Activation…",
    turnOn: "Activer la connexion au tableau de bord",
    needsSignInText:
      "Les sauvegardes contiennent tes clés d'accès, donc palaia ne les propose qu'une fois que tu es connecté.",
    needsOwnerFirst: "Pour te connecter, il te faut d'abord un compte propriétaire.",
    restartsOnce: "palaia redémarre une fois pour l'appliquer.",
    backUpFromServer: "Faire la sauvegarde depuis le serveur",

    outsideTitleOne: (key: string) => `« ${key} » n'est pas dans la sauvegarde`,
    outsideTitleMany: (n: number) => `${n} mémoires ne sont pas dans la sauvegarde`,
    outsideTextOne:
      "Elle se trouve dans un dossier en dehors du dossier de données de palaia. Sauvegarde ce dossier toi-même :",
    outsideTextMany:
      "Elles se trouvent dans des dossiers en dehors du dossier de données de palaia. Sauvegarde ces dossiers toi-même :",

    backupTitle: "Sauvegarde",
    backupDescription: "Télécharge une copie de tes mémoires et de tes réglages.",
    backedUpAgo: (when: string) => `Sauvegardé ${when}`,
    lastFailed: "La dernière sauvegarde a échoué",
    preparing: "Préparation du fichier…",
    download: "Télécharger la sauvegarde",
    encryptedStrong: "Chiffrée avec ton mot de passe de sauvegarde.",
    encryptedText:
      "Le fichier contient des données privées et des clés d'accès. Seul ce mot de passe l'ouvre.",
    plainStrong: "Contient des données privées et des clés d'accès.",
    plainText: "Quiconque a le fichier peut s'en servir, donc garde-le comme un mot de passe.",
    whatsIncludedTitle: "Qu'est-ce qui est inclus ?",
    howToRestore: "Comment restaurer une sauvegarde",

    passwordTitle: "Mot de passe de sauvegarde",
    passwordDescription:
      "Chiffre chaque sauvegarde, pour qu'un fichier copié ne serve à rien sans lui.",
    passwordSet: "Défini",
    passwordNotSet: "Non défini",
    currentPassword: "Mot de passe de sauvegarde actuel",
    newPassword: "Nouveau mot de passe de sauvegarde",
    passwordHint: (n: number) => `Au moins ${n} caractères.`,
    passwordTooShort: (n: number) => `Utilise au moins ${n} caractères.`,
    typeAgain: "Saisis-le à nouveau",
    passwordMismatch: "Les deux mots de passe ne sont pas identiques.",
    changePassword: "Changer le mot de passe",
    setNewPassword: "Définir le nouveau mot de passe",
    setPassword: "Définir le mot de passe de sauvegarde",
    passwordChanged: "Mot de passe de sauvegarde changé.",
    newPasswordSet: "Nouveau mot de passe de sauvegarde défini.",
    passwordSetToast:
      "Mot de passe de sauvegarde défini. Toutes les sauvegardes suivantes sont chiffrées.",
    losePasswordTitle: "Si tu perds ce mot de passe, ses sauvegardes sont perdues",
    losePasswordText:
      "Personne ne peut ouvrir une sauvegarde sans le mot de passe avec lequel elle a été écrite, palaia non plus. Note-le dans un endroit sûr, par exemple dans ton gestionnaire de mots de passe.",
    onceSet:
      "Une fois défini, toutes les sauvegardes sont chiffrées : le téléchargement ici, les sauvegardes automatiques dans des dossiers et celles faites sur le serveur. palaia en a besoin avant de pouvoir garder des clés pour d'autres services.",
    everyEncrypted:
      "Chaque sauvegarde est chiffrée. Pour en restaurer une, il te faut le fichier et le mot de passe avec lequel elle a été écrite.",
    forgotIt: "Je l'ai oublié",
    changeNote: "Les sauvegardes faites avant le changement ont toujours besoin de l'ancien mot de passe.",
    forgotTitle: "Les sauvegardes faites jusqu'ici ont toujours besoin de l'ancien mot de passe",
    forgotText:
      "palaia crée une nouvelle clé pour le nouveau mot de passe. Elle protège uniquement les nouvelles sauvegardes. Elle ne peut pas ouvrir les précédentes.",

    autoTitle: "Sauvegardes automatiques",
    autoDescription:
      "palaia peut enregistrer une sauvegarde de lui-même dans un dossier, par exemple sur un disque externe.",
    off: "Désactivées",
    noFolders: "Pas encore de dossier de sauvegarde.",
    onlyWhenAsked: "palaia ne sauvegarde dans ces dossiers que quand tu le demandes.",
    howToAddFolder: "Comment ajouter un dossier",
    changeFolders: "Modifier les dossiers ou la planification",
    configHelp: (config: ReactNode) => (
      <>
        Les dossiers et la planification se règlent dans {config} sur le serveur où tourne palaia.
        Par exemple, un dossier qui garde une semaine de sauvegardes quotidiennes :
      </>
    ),
    thenRestart: "Redémarre ensuite palaia.",
    moreAboutFolders: "En savoir plus sur les dossiers de sauvegarde",
    noRunYet: "Aucune sauvegarde écrite ici pour l'instant.",
    backedUp: "Sauvegardé",
    failed: "Échec",
    backingUpNow: "Sauvegarde en cours.",
    nextRun: (next: string, lastStarted: string | null) =>
      `Prochaine : ${next}${lastStarted !== null ? ` · dernière lancée ${lastStarted}` : ""}.`,
    backUpNowAria: (name: string) => `Sauvegarder maintenant dans ${name}`,
    backingUp: "Sauvegarde…",
    backUpNow: "Sauvegarder maintenant",

    gitTitle: "Copier les notes vers Git",
    gitDescription: (scheduled: boolean) =>
      `Envoie les notes et l'historique d'une mémoire vers un dépôt Git privé. Aucune clé n'est incluse.${
        scheduled
          ? " Chaque sauvegarde planifiée les copie aussi."
          : " Elles sont copiées quand tu le demandes."
      }`,
    gitLoadFailed: "Impossible de charger tes mémoires",
    gitLoading: "Chargement de tes mémoires…",
    noMemories: "Pas encore de mémoire.",
    notCopied: "Copiée nulle part.",
    branchLine: (url: ReactNode, branch: ReactNode) => (
      <>
        {url} · branche {branch}
      </>
    ),
    notCopiedYet: "Pas encore copiée.",
    copied: "Copié",
    legacyText: (secret: ReactNode) => (
      <>
        La clé enregistrée {secret} servait pour cette copie et est aussi citée par un outil
        connecté. palaia ne l'utilise ni pour l'un ni pour l'autre tant que tu n'as pas dit à qui
        elle est.
      </>
    ),
    legacyPush: "Elle est pour cette copie",
    legacyConnector: "Elle est pour l'outil",
    copyNowAria: (vault: string) => `Copier ${vault} maintenant`,
    copying: "Copie…",
    copyNow: "Copier maintenant",
    change: "Modifier",
    stopCopyingAria: (vault: string) => `Arrêter de copier ${vault}`,
    stopCopying: "Arrêter de copier",
    stopCopyingTitle: (vault: string) => `Arrêter de copier ${vault} vers Git ?`,
    stopCopyingText:
      "palaia oublie l'adresse du dépôt. Les notes dans palaia et la copie qui s'y trouve déjà restent.",
    stopCopyingToken:
      "Le jeton d'accès est supprimé. Pour copier à nouveau, tu dois saisir un jeton, en général un nouveau de ton hébergeur Git.",
    setUp: "Configurer",
    copiedToGit: (vault: string) => `${vault} copiée vers Git.`,
    copiesAgain: (vault: string) => `${vault} se copie de nouveau avec elle.`,
    leftForTool: "Laissée à l'outil.",
    noLongerCopied: (vault: string) => `${vault} n'est plus copiée vers Git.`,
    savedWhere: (vault: string) => `Destination de la copie de ${vault} enregistrée.`,
    repoAddress: "Adresse du dépôt",
    repoAddressHint: "L'adresse https d'un dépôt vide qui t'appartient.",
    branch: "Branche",
    branchHint:
      "palaia n'écrase jamais des modifications qu'il n'a pas faites. Utilise une branche dans laquelle seule cette mémoire écrit.",
    userName: "Nom d'utilisateur",
    userNameHint: "Laisse vide pour GitHub. D'autres hébergeurs peuvent demander le nom de ton compte.",
    accessToken: "Jeton d'accès",
    tokenStored: "Enregistré : saisis-en un nouveau pour le remplacer",
    tokenHint: (hasToken: boolean) =>
      `Un jeton de ton hébergeur Git qui peut écrire dans ce dépôt (sur GitHub : un jeton à granularité fine avec « Contents: read and write »). palaia le stocke chiffré et ne l'affiche plus jamais.${
        hasToken ? " Laisse vide pour garder celui qui est enregistré." : ""
      }`,
    save: "Enregistrer",
  },
  it: {
    title: "Backup",
    description: "Tieni una copia delle tue memorie e delle tue impostazioni in un posto sicuro.",
    settings: "Impostazioni",
    loadFailedTitle: "Impossibile caricare i tuoi backup",
    loadFailedText: "palaia ha risposto con un errore.",
    loading: "Caricamento dei tuoi backup…",
    saving: "Salvataggio…",
    cancel: "Annulla",
    copy: "Copia",
    commandCopied: "Comando copiato.",
    copyFailed: "Impossibile copiare. Seleziona il testo e copialo tu.",
    blockedFootnote:
      "I backup automatici e le copie su Git si configurano anche qui, quando l'accesso alla dashboard è attivo.",
    ranBackup: (name: string, artifact: string) => `Backup salvato in ${name}: ${artifact}`,


    bytes: (n: number) => `${n} byte`,
    kb: (n: string) => `${n} KB`,
    mb: (n: string) => `${n} MB`,
    gb: (n: string) => `${n} GB`,
    everyDay: "Ogni giorno",
    everyDays: (n: number) => `Ogni ${n} giorni`,
    everyHour: "Ogni ora",
    everyHours: (n: number) => `Ogni ${n} h`,
    keepsAll: "conserva tutti i backup",
    keepsNewest: (n: number) => (n === 1 ? "conserva il più recente" : `conserva i ${n} più recenti`),
    kindFolder: "Cartella",
    whoSchedule: "pianificato",
    whoRequest: "su richiesta",

    whatsIncluded:
      "Ogni memoria nella cartella dei dati di palaia con la sua cronologia, le impostazioni di " +
      "palaia, l'account del proprietario, la chiave di accesso di ogni app di AI, le chiavi " +
      "salvate per i componenti aggiuntivi e gli strumenti collegati, e le tue automazioni e i " +
      "tuoi webhook. Non sono inclusi una memoria che hai creato in un'altra cartella e ciò che " +
      "un componente aggiuntivo ha salvato da sé, per esempio una lista di titoli da seguire. Su " +
      "un nuovo server quel componente parte senza quei dati. L'indice di ricerca resta fuori. " +
      "palaia lo ricostruisce dalle tue note dopo un ripristino.",

    storeHelp: (store: string) =>
      `${store} esegue palaia nel suo container. Apri lì un terminale per l'app palaia ed esegui questo. Il file viene scritto nella cartella in cui ti trovi:`,
    installerHelp:
      "Se l'hai installato con l'installer di palaia o con Docker Compose, esegui questo sul server:",
    plainHelp: "Se l'hai installato senza Docker, esegui invece questo:",
    eitherWay:
      "In entrambi i casi ottieni un file nella cartella da cui l'hai eseguito. Conservalo come una password.",

    signInOnRestart:
      "L'accesso alla dashboard è attivo. Dopo il riavvio, accedi e scarica qui il tuo backup.",
    needsSignInTitle: "I backup richiedono l'accesso alla dashboard",
    createOwner: "Crea l'account del proprietario",
    turningOn: "Attivazione…",
    turnOn: "Attiva l'accesso alla dashboard",
    needsSignInText:
      "I backup contengono le tue chiavi di accesso, quindi palaia li offre solo dopo che hai effettuato l'accesso.",
    needsOwnerFirst: "Per accedere ti serve prima un account del proprietario.",
    restartsOnce: "palaia si riavvia una volta per applicarlo.",
    backUpFromServer: "Fai il backup dal server",

    outsideTitleOne: (key: string) => `«${key}» non è nel backup`,
    outsideTitleMany: (n: number) => `${n} memorie non sono nel backup`,
    outsideTextOne:
      "Si trova in una cartella fuori dalla cartella dei dati di palaia. Fai tu il backup di quella cartella:",
    outsideTextMany:
      "Si trovano in cartelle fuori dalla cartella dei dati di palaia. Fai tu il backup di quelle cartelle:",

    backupTitle: "Backup",
    backupDescription: "Scarica una copia delle tue memorie e impostazioni.",
    backedUpAgo: (when: string) => `Backup fatto ${when}`,
    lastFailed: "L'ultimo backup è fallito",
    preparing: "Preparazione del file…",
    download: "Scarica il backup",
    encryptedStrong: "Cifrato con la tua password del backup.",
    encryptedText: "Il file contiene dati privati e chiavi di accesso. Solo quella password lo apre.",
    plainStrong: "Include dati privati e chiavi di accesso.",
    plainText: "Chiunque abbia il file può usarli, quindi conservalo come una password.",
    whatsIncludedTitle: "Cosa è incluso?",
    howToRestore: "Come ripristinare un backup",

    passwordTitle: "Password del backup",
    passwordDescription:
      "Cifra ogni backup, così un file copiato è inutile senza di essa.",
    passwordSet: "Impostata",
    passwordNotSet: "Non impostata",
    currentPassword: "Password attuale del backup",
    newPassword: "Nuova password del backup",
    passwordHint: (n: number) => `Almeno ${n} caratteri.`,
    passwordTooShort: (n: number) => `Usa almeno ${n} caratteri.`,
    typeAgain: "Scrivila di nuovo",
    passwordMismatch: "Le due password non coincidono.",
    changePassword: "Cambia password",
    setNewPassword: "Imposta la nuova password",
    setPassword: "Imposta la password del backup",
    passwordChanged: "Password del backup cambiata.",
    newPasswordSet: "Nuova password del backup impostata.",
    passwordSetToast: "Password del backup impostata. Da ora ogni backup è cifrato.",
    losePasswordTitle: "Se perdi questa password, i suoi backup sono persi",
    losePasswordText:
      "Nessuno può aprire un backup senza la password con cui è stato scritto, nemmeno palaia. Annotala in un posto sicuro, per esempio nel tuo gestore di password.",
    onceSet:
      "Una volta impostata, ogni backup è cifrato: il download qui, quelli automatici nelle cartelle e quelli fatti sul server. palaia ne ha bisogno prima di poter conservare chiavi per altri servizi.",
    everyEncrypted:
      "Ogni backup è cifrato. Per ripristinarne uno ti servono il file e la password con cui è stato scritto.",
    forgotIt: "L'ho dimenticata",
    changeNote: "I backup fatti prima della modifica richiedono ancora la vecchia password.",
    forgotTitle: "I backup fatti finora richiedono ancora la vecchia password",
    forgotText:
      "palaia crea una nuova chiave per la nuova password. Protegge solo i nuovi backup. Non può aprire quelli fatti prima.",

    autoTitle: "Backup automatici",
    autoDescription:
      "palaia può salvare un backup in una cartella da solo, per esempio su un disco esterno.",
    off: "Disattivati",
    noFolders: "Ancora nessuna cartella di backup.",
    onlyWhenAsked: "palaia fa il backup in queste cartelle solo quando glielo chiedi.",
    howToAddFolder: "Come aggiungere una cartella",
    changeFolders: "Cambia cartelle o pianificazione",
    configHelp: (config: ReactNode) => (
      <>
        Le cartelle e la pianificazione si impostano in {config} sul server su cui gira palaia.
        Per esempio, una cartella che conserva una settimana di backup giornalieri:
      </>
    ),
    thenRestart: "Poi riavvia palaia.",
    moreAboutFolders: "Di più sulle cartelle di backup",
    noRunYet: "Qui non è ancora stato scritto nessun backup.",
    backedUp: "Backup fatto",
    failed: "Fallito",
    backingUpNow: "Backup in corso.",
    nextRun: (next: string, lastStarted: string | null) =>
      `Prossimo: ${next}${lastStarted !== null ? ` · ultimo avviato ${lastStarted}` : ""}.`,
    backUpNowAria: (name: string) => `Fai il backup ora in ${name}`,
    backingUp: "Backup in corso…",
    backUpNow: "Fai il backup ora",

    gitTitle: "Copia le note su Git",
    gitDescription: (scheduled: boolean) =>
      `Invia le note e la cronologia di una memoria a un repository Git privato. Non sono incluse chiavi.${
        scheduled
          ? " Anche ogni backup pianificato le copia."
          : " Vengono copiate quando glielo chiedi."
      }`,
    gitLoadFailed: "Impossibile caricare le tue memorie",
    gitLoading: "Caricamento delle tue memorie…",
    noMemories: "Ancora nessuna memoria.",
    notCopied: "Non copiata da nessuna parte.",
    branchLine: (url: ReactNode, branch: ReactNode) => (
      <>
        {url} · branch {branch}
      </>
    ),
    notCopiedYet: "Non ancora copiata.",
    copied: "Copiata",
    legacyText: (secret: ReactNode) => (
      <>
        La chiave salvata {secret} era usata per questa copia ed è nominata anche da uno strumento
        collegato. palaia non la usa per nessuno dei due finché non dici di chi è.
      </>
    ),
    legacyPush: "È di questa copia",
    legacyConnector: "È dello strumento",
    copyNowAria: (vault: string) => `Copia ${vault} ora`,
    copying: "Copia in corso…",
    copyNow: "Copia ora",
    change: "Modifica",
    stopCopyingAria: (vault: string) => `Smetti di copiare ${vault}`,
    stopCopying: "Smetti di copiare",
    stopCopyingTitle: (vault: string) => `Smettere di copiare ${vault} su Git?`,
    stopCopyingText:
      "palaia dimentica l'indirizzo del repository. Le note in palaia e la copia che è già lì restano.",
    stopCopyingToken:
      "Il token di accesso viene eliminato. Per copiare di nuovo devi inserire un token, di solito uno nuovo dal tuo host Git.",
    setUp: "Configura",
    copiedToGit: (vault: string) => `${vault} copiata su Git.`,
    copiesAgain: (vault: string) => `${vault} si copia di nuovo con essa.`,
    leftForTool: "Lasciata allo strumento.",
    noLongerCopied: (vault: string) => `${vault} non viene più copiata su Git.`,
    savedWhere: (vault: string) => `Destinazione della copia di ${vault} salvata.`,
    repoAddress: "Indirizzo del repository",
    repoAddressHint: "L'indirizzo https di un repository vuoto che è tuo.",
    branch: "Branch",
    branchHint:
      "palaia non sovrascrive mai modifiche che non ha fatto lui. Usa un branch su cui scrive solo questa memoria.",
    userName: "Nome utente",
    userNameHint: "Lascia vuoto per GitHub. Altri host possono richiedere il nome del tuo account.",
    accessToken: "Token di accesso",
    tokenStored: "Salvato: scrivine uno nuovo per sostituirlo",
    tokenHint: (hasToken: boolean) =>
      `Un token del tuo host Git che possa scrivere in questo repository (su GitHub: un token a grana fine con «Contents: read and write»). palaia lo salva cifrato e non lo mostra mai più.${
        hasToken ? " Lascia vuoto per tenere quello salvato." : ""
      }`,
    save: "Salva",
  },
});
