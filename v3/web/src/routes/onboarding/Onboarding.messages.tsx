/**
 * The first-run setup's own texts (Onboarding.tsx, steps.ts and
 * RestartByHand.tsx), in every language — see `lib/i18n.ts`. Labels of
 * other pages (Settings › Access & sign-in) read as those pages show them.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../../lib/i18n";

export const onboardingMessages = defineMessages("onboarding", {
  en: {
    documentTitle: "Set up · palaia",
    leaveSetup: "Leave setup",
    cantReach: "Can't reach palaia",
    loading: "Loading setup…",
    noAnswerTitle: "palaia doesn't answer right now",
    triesAgain: (error: string) => `${error} This page tries again by itself.`,
    needsALook: "palaia needs a look",
    stillReachable:
      "Until then, palaia can still be reached from the internet.",
    continue: "Continue",
    // The steps, as the step list names them.
    stepGoal: "How you'll use palaia",
    stepMemory: "Your first memory",
    stepAccount: "Your account",
    stepCloud: "Cloud access",
    stepConnect: "Connect an AI app",
    stepModel: "Tidying up",
    stepConsolidation: "When to tidy up",
    stepDone: "Done",
    // How you'll use palaia
    goalTitle: "How do you want to use palaia?",
    goalDescription:
      "You can change this later in Settings › Access & sign-in.",
    goalCloudTitle: "With ChatGPT and Claude",
    goalCloudText:
      "Your AI apps — also the Claude app on your phone or Mac — reach palaia over a secure " +
      "web address and sign in with your account. This dashboard stays on your private network.",
    goalPrivateTitle: "Only on my own devices",
    goalPrivateText:
      "For AI apps on computers in your private network, such as Claude Desktop or Claude " +
      "Code CLI. ChatGPT and claude.ai can't connect.",
    recommended: "Recommended",
    internetOffTitle: "This turns off access from the internet",
    internetOffText:
      "Only devices on your network or VPN can reach palaia afterwards. ChatGPT, claude.ai and " +
      "other apps that connect from the internet stop working.",
    // Your first memory
    memoryReadyTitle: "Your memory is ready",
    memoryReadyOne: (name: string) =>
      `“${name}” is where your AI apps save and find notes.`,
    memoryReadyMany: (count: number) =>
      `${count} memories are ready for your AI apps.`,
    memoryTitle: "Create your first memory",
    memoryDescription:
      "A memory is a folder of notes your AI apps read and write. You can add more later.",
    createMemory: "Create memory",
    nameLabel: "Name",
    nameHint: "Lowercase letters, numbers and dashes, e.g. work.",
    purposeLabel: "What it's for",
    purposeHint:
      "AI apps read this to choose the right memory. Leave it empty to add it later.",
    purposePlaceholder: "Projects, decisions and notes",
    moreOptions: "More options",
    folderLabel: "Folder",
    folderHint: "Leave empty to keep it in palaia's data folder.",
    exampleNotes: "Add two example notes",
    exampleNotesNote: "— delete them any time",
    history: "Every change is saved with its history, so you can undo it.",
    // Your account
    accountReadyTitle: "Your account is set up",
    accountReadyCloud:
      "You sign in with it to this dashboard and when an AI app connects to palaia.",
    accountReadyPrivate: "You sign in with it to this dashboard.",
    restartSignInTitle: "Restart palaia to turn on sign-in",
    restartSignInText:
      "From then on, the dashboard asks for your account. Setup continues here. If palaia asks, sign in with the account you created.",
    accountOpenTitle: "The dashboard doesn't ask for your account yet",
    accountOpenText:
      "Your account is set up, but anyone who can open this address can read and change everything. Turning sign-in on restarts palaia once.",
    leaveOpen: "Leave it open",
    passwordsDiffer: "The two passwords are not the same.",
    accountTitle: "Create your account",
    accountCloud:
      "You sign in with this account to the dashboard and whenever ChatGPT or Claude " +
      "connects. AI apps never see the password.",
    accountPrivate:
      "Optional. With an account, this dashboard asks for your password. Without one, " +
      "anyone on your private network can open it.",
    skip: "Skip",
    createAccount: "Create account",
    username: "Username",
    password: "Password",
    passwordHint: (length: number) => `At least ${length} characters.`,
    repeatPassword: "Repeat the password",
    suggestPassword: "Suggest a password",
    suggestAnother: "Suggest another",
    suggestedLabel: "Suggested password",
    suggestedHint:
      "It's in both fields now. Save it in your password manager or write it down before you " +
      "continue: palaia can't show it again.",
    copy: "Copy",
    passwordCopied: "Password copied.",
    passwordCopyFailed:
      "Couldn't copy. Select the password and copy it yourself.",
    signInRestartNote: "Turning sign-in on restarts palaia once.",
    // Done
    doneTitle: "You're set up",
    openPalaia: "Open palaia",
    connectAnother: "Connect another AI app",
    rowMemory: "Memory",
    noneYet: "None yet",
    rowAccount: "Account",
    setUp: "Set up",
    setUpOpen: "Set up, but the dashboard doesn't ask for it",
    notSetUp: "Not set up",
    rowCloud: "Cloud access",
    on: "On",
    off: "Off",
    rowApp: "AI app",
    connected: "Connected",
    waitingFirst: "Waiting for the first request",
    pillDone: "Done",
    pillOpen: "Open",
    // Issue 745: the sentence that starts bringing an existing memory in,
    // the same one the install skill gives at its end.
    migrateHint: (phrase: string) =>
      `Have notes or an AI memory somewhere else? Any time, tell an AI app connected to ` +
      `palaia “${phrase}”. Nothing in the old tool is changed.`,
    migratePhrase: "bring my old memory into palaia",
    // RestartByHand
    restartByHandTitle: "Restart palaia on its server",
    restartByHandText: (command: ReactNode) => (
      <>This palaia can't restart itself here. Run {command} where it runs.</>
    ),
    restartByHandContinues:
      "This page continues by itself once palaia is back.",
  },
  de: {
    documentTitle: "Einrichten · palaia",
    leaveSetup: "Einrichtung verlassen",
    cantReach: "palaia ist nicht erreichbar",
    loading: "Die Einrichtung wird geladen…",
    noAnswerTitle: "palaia antwortet gerade nicht",
    triesAgain: (error: string) =>
      `${error} Die Seite versucht es von selbst noch einmal.`,
    needsALook: "Bei palaia stimmt etwas nicht",
    stillReachable: "Bis dahin ist palaia noch aus dem Internet erreichbar.",
    continue: "Weiter",
    stepGoal: "Wie du palaia nutzt",
    stepMemory: "Dein erstes Gedächtnis",
    stepAccount: "Dein Konto",
    stepCloud: "Cloud-Zugang",
    stepConnect: "Eine KI-App verbinden",
    stepModel: "Aufräumen",
    stepConsolidation: "Wann aufräumen",
    stepDone: "Fertig",
    goalTitle: "Wie willst du palaia nutzen?",
    goalDescription:
      "Du kannst das später unter Einstellungen › Zugang & Anmeldung ändern.",
    goalCloudTitle: "Mit ChatGPT und Claude",
    goalCloudText:
      "Deine KI-Apps, auch die Claude-App auf deinem Handy oder Mac, erreichen palaia über " +
      "eine sichere Webadresse und melden sich mit deinem Konto an. Dieses Dashboard bleibt " +
      "in deinem privaten Netzwerk.",
    goalPrivateTitle: "Nur auf meinen eigenen Geräten",
    goalPrivateText:
      "Für KI-Apps auf Computern in deinem privaten Netzwerk, etwa Claude Desktop oder " +
      "Claude Code CLI. ChatGPT und claude.ai können sich nicht verbinden.",
    recommended: "Empfohlen",
    internetOffTitle: "Damit schaltest du den Zugang aus dem Internet aus",
    internetOffText:
      "Danach erreichen nur noch Geräte in deinem Netzwerk oder VPN palaia. ChatGPT, " +
      "claude.ai und andere Apps, die sich über das Internet verbinden, funktionieren dann " +
      "nicht mehr.",
    memoryReadyTitle: "Dein Gedächtnis ist bereit",
    memoryReadyOne: (name: string) =>
      `In „${name}“ speichern und finden deine KI-Apps Notizen.`,
    memoryReadyMany: (count: number) =>
      `${count} Gedächtnisse stehen deinen KI-Apps bereit.`,
    memoryTitle: "Leg dein erstes Gedächtnis an",
    memoryDescription:
      "Ein Gedächtnis ist ein Ordner mit Notizen, die deine KI-Apps lesen und schreiben. " +
      "Weitere kannst du später anlegen.",
    createMemory: "Gedächtnis anlegen",
    nameLabel: "Name",
    nameHint: "Kleinbuchstaben, Ziffern und Bindestriche, z. B. work.",
    purposeLabel: "Wofür es da ist",
    purposeHint:
      "Daran erkennen KI-Apps das richtige Gedächtnis. Lass es leer, wenn du es später " +
      "ergänzen willst.",
    purposePlaceholder: "Projekte, Entscheidungen und Notizen",
    moreOptions: "Weitere Optionen",
    folderLabel: "Ordner",
    folderHint: "Lass es leer, dann liegt es in palaias Datenordner.",
    exampleNotes: "Zwei Beispielnotizen anlegen",
    exampleNotesNote: "– du kannst sie jederzeit löschen",
    history:
      "Jede Änderung wird mit ihrem Verlauf gespeichert, du kannst sie also rückgängig machen.",
    accountReadyTitle: "Dein Konto ist eingerichtet",
    accountReadyCloud:
      "Damit meldest du dich hier im Dashboard an und wenn sich eine KI-App mit palaia verbindet.",
    accountReadyPrivate: "Damit meldest du dich hier im Dashboard an.",
    restartSignInTitle: "Starte palaia neu, um die Anmeldung einzuschalten",
    restartSignInText:
      "Ab dann fragt das Dashboard nach deinem Konto. Die Einrichtung geht hier weiter. Wenn palaia danach fragt, melde dich mit dem angelegten Konto an.",
    accountOpenTitle: "Das Dashboard fragt noch nicht nach deinem Konto",
    accountOpenText:
      "Dein Konto ist eingerichtet, aber wer diese Adresse öffnen kann, kann alles lesen und ändern. Wenn du die Anmeldung einschaltest, startet palaia einmal neu.",
    leaveOpen: "Offen lassen",
    passwordsDiffer: "Die beiden Passwörter sind nicht gleich.",
    accountTitle: "Leg dein Konto an",
    accountCloud:
      "Mit diesem Konto meldest du dich im Dashboard an und jedes Mal, wenn sich ChatGPT oder " +
      "Claude verbindet. KI-Apps sehen das Passwort nie.",
    accountPrivate:
      "Optional. Mit einem Konto fragt dieses Dashboard nach deinem Passwort. Ohne Konto kann " +
      "es jeder in deinem privaten Netzwerk öffnen.",
    skip: "Überspringen",
    createAccount: "Konto anlegen",
    username: "Benutzername",
    password: "Passwort",
    passwordHint: (length: number) => `Mindestens ${length} Zeichen.`,
    repeatPassword: "Passwort wiederholen",
    suggestPassword: "Passwort vorschlagen",
    suggestAnother: "Anderes vorschlagen",
    suggestedLabel: "Vorgeschlagenes Passwort",
    suggestedHint:
      "Es steht jetzt in beiden Feldern. Speicher es in deinem Passwort-Manager oder schreib " +
      "es auf, bevor du weitermachst: palaia kann es dir nicht noch einmal zeigen.",
    copy: "Kopieren",
    passwordCopied: "Passwort kopiert.",
    passwordCopyFailed:
      "Kopieren ging nicht. Markier das Passwort und kopier es selbst.",
    signInRestartNote:
      "Wenn du die Anmeldung einschaltest, startet palaia einmal neu.",
    doneTitle: "Alles eingerichtet",
    openPalaia: "palaia öffnen",
    connectAnother: "Weitere KI-App verbinden",
    rowMemory: "Gedächtnis",
    noneYet: "Noch keins",
    rowAccount: "Konto",
    setUp: "Eingerichtet",
    setUpOpen: "Eingerichtet, aber das Dashboard fragt nicht danach",
    notSetUp: "Nicht eingerichtet",
    rowCloud: "Cloud-Zugang",
    on: "An",
    off: "Aus",
    rowApp: "KI-App",
    connected: "Verbunden",
    waitingFirst: "Wartet auf die erste Anfrage",
    pillDone: "Erledigt",
    pillOpen: "Offen",
    migrateHint: (phrase: string) =>
      `Notizen oder ein KI-Gedächtnis woanders? Sag jederzeit einer mit palaia verbundenen ` +
      `KI-App „${phrase}“. Im alten Tool ändert sich nichts.`,
    migratePhrase: "Hol mein altes Gedächtnis nach palaia",
    restartByHandTitle: "Starte palaia auf seinem Server neu",
    restartByHandText: (command: ReactNode) => (
      <>
        Dieses palaia kann sich hier nicht selbst neu starten. Führ {command}{" "}
        dort aus, wo es läuft.
      </>
    ),
    restartByHandContinues:
      "Die Seite macht von selbst weiter, sobald palaia wieder da ist.",
  },
  es: {
    documentTitle: "Configuración · palaia",
    leaveSetup: "Salir de la configuración",
    cantReach: "No se puede acceder a palaia",
    loading: "Cargando la configuración…",
    noAnswerTitle: "palaia no responde ahora mismo",
    triesAgain: (error: string) =>
      `${error} Esta página lo intenta de nuevo por sí sola.`,
    needsALook: "palaia necesita que le eches un vistazo",
    stillReachable:
      "Hasta entonces, palaia sigue siendo accesible desde internet.",
    continue: "Continuar",
    stepGoal: "Cómo usarás palaia",
    stepMemory: "Tu primera memoria",
    stepAccount: "Tu cuenta",
    stepCloud: "Acceso en la nube",
    stepConnect: "Conectar una app de IA",
    stepModel: "Ordenar",
    stepConsolidation: "Cuándo ordenar",
    stepDone: "Listo",
    goalTitle: "¿Cómo quieres usar palaia?",
    goalDescription:
      "Puedes cambiarlo más tarde en Ajustes › Acceso e inicio de sesión.",
    goalCloudTitle: "Con ChatGPT y Claude",
    goalCloudText:
      "Tus apps de IA, también la app de Claude en tu móvil o Mac, llegan a palaia por una " +
      "dirección web segura e inician sesión con tu cuenta. Este panel se queda en tu red privada.",
    goalPrivateTitle: "Solo en mis propios dispositivos",
    goalPrivateText:
      "Para apps de IA en ordenadores de tu red privada, como Claude Desktop o Claude Code " +
      "CLI. ChatGPT y claude.ai no pueden conectarse.",
    recommended: "Recomendado",
    internetOffTitle: "Esto desactiva el acceso desde internet",
    internetOffText:
      "Después solo los dispositivos de tu red o VPN podrán llegar a palaia. ChatGPT, " +
      "claude.ai y otras apps que se conectan desde internet dejan de funcionar.",
    memoryReadyTitle: "Tu memoria está lista",
    memoryReadyOne: (name: string) =>
      `«${name}» es donde tus apps de IA guardan y encuentran notas.`,
    memoryReadyMany: (count: number) =>
      `${count} memorias están listas para tus apps de IA.`,
    memoryTitle: "Crea tu primera memoria",
    memoryDescription:
      "Una memoria es una carpeta de notas que tus apps de IA leen y escriben. Puedes añadir más después.",
    createMemory: "Crear memoria",
    nameLabel: "Nombre",
    nameHint: "Letras minúsculas, números y guiones, p. ej. work.",
    purposeLabel: "Para qué sirve",
    purposeHint:
      "Las apps de IA lo leen para elegir la memoria correcta. Déjalo vacío para añadirlo más tarde.",
    purposePlaceholder: "Proyectos, decisiones y notas",
    moreOptions: "Más opciones",
    folderLabel: "Carpeta",
    folderHint: "Déjalo vacío para que quede en la carpeta de datos de palaia.",
    exampleNotes: "Añadir dos notas de ejemplo",
    exampleNotesNote: "— bórralas cuando quieras",
    history:
      "Cada cambio se guarda con su historial, así que puedes deshacerlo.",
    accountReadyTitle: "Tu cuenta está configurada",
    accountReadyCloud:
      "Con ella inicias sesión en este panel y cuando una app de IA se conecta a palaia.",
    accountReadyPrivate: "Con ella inicias sesión en este panel.",
    restartSignInTitle: "Reinicia palaia para activar el inicio de sesión",
    restartSignInText:
      "A partir de entonces, el panel pide tu cuenta. La configuración continúa aquí. Si palaia lo pide, inicia sesión con la cuenta que creaste.",
    accountOpenTitle: "El panel todavía no pide tu cuenta",
    accountOpenText:
      "Tu cuenta está configurada, pero cualquiera que pueda abrir esta dirección puede leer y cambiar todo. Al activar el inicio de sesión, palaia se reinicia una vez.",
    leaveOpen: "Dejarlo abierto",
    passwordsDiffer: "Las dos contraseñas no coinciden.",
    accountTitle: "Crea tu cuenta",
    accountCloud:
      "Con esta cuenta inicias sesión en el panel y cada vez que se conecta ChatGPT o Claude. " +
      "Las apps de IA nunca ven la contraseña.",
    accountPrivate:
      "Opcional. Con una cuenta, este panel te pide la contraseña. Sin ella, cualquiera de tu " +
      "red privada puede abrirlo.",
    skip: "Omitir",
    createAccount: "Crear cuenta",
    username: "Nombre de usuario",
    password: "Contraseña",
    passwordHint: (length: number) => `Al menos ${length} caracteres.`,
    repeatPassword: "Repite la contraseña",
    suggestPassword: "Sugerir una contraseña",
    suggestAnother: "Sugerir otra",
    suggestedLabel: "Contraseña sugerida",
    suggestedHint:
      "Ya está en los dos campos. Guárdala en tu gestor de contraseñas o anótala antes de " +
      "continuar: palaia no puede mostrarla otra vez.",
    copy: "Copiar",
    passwordCopied: "Contraseña copiada.",
    passwordCopyFailed:
      "No se pudo copiar. Selecciona la contraseña y cópiala tú.",
    signInRestartNote:
      "Al activar el inicio de sesión, palaia se reinicia una vez.",
    doneTitle: "Todo configurado",
    openPalaia: "Abrir palaia",
    connectAnother: "Conectar otra app de IA",
    rowMemory: "Memoria",
    noneYet: "Ninguna todavía",
    rowAccount: "Cuenta",
    setUp: "Configurada",
    setUpOpen: "Configurada, pero el panel no la pide",
    notSetUp: "Sin configurar",
    rowCloud: "Acceso en la nube",
    on: "Activado",
    off: "Desactivado",
    rowApp: "App de IA",
    connected: "Conectada",
    waitingFirst: "Esperando la primera solicitud",
    pillDone: "Hecho",
    pillOpen: "Pendiente",
    migrateHint: (phrase: string) =>
      `¿Tienes notas o una memoria de IA en otro sitio? Cuando quieras, dile a una app de IA ` +
      `conectada a palaia «${phrase}». No cambia nada en la herramienta antigua.`,
    migratePhrase: "trae mi memoria antigua a palaia",
    restartByHandTitle: "Reinicia palaia en su servidor",
    restartByHandText: (command: ReactNode) => (
      <>
        Este palaia no puede reiniciarse solo aquí. Ejecuta {command} donde se
        ejecuta.
      </>
    ),
    restartByHandContinues:
      "Esta página continúa sola en cuanto palaia vuelve.",
  },
  fr: {
    documentTitle: "Configuration · palaia",
    leaveSetup: "Quitter la configuration",
    cantReach: "palaia est injoignable",
    loading: "Chargement de la configuration…",
    noAnswerTitle: "palaia ne répond pas pour le moment",
    triesAgain: (error: string) => `${error} Cette page réessaie d'elle-même.`,
    needsALook: "palaia a besoin d'un coup d'œil",
    stillReachable: "D'ici là, palaia reste joignable depuis internet.",
    continue: "Continuer",
    stepGoal: "Comment tu utiliseras palaia",
    stepMemory: "Ta première mémoire",
    stepAccount: "Ton compte",
    stepCloud: "Accès cloud",
    stepConnect: "Connecter une app d'IA",
    stepModel: "Rangement",
    stepConsolidation: "Quand ranger",
    stepDone: "Terminé",
    goalTitle: "Comment veux-tu utiliser palaia ?",
    goalDescription:
      "Tu pourras le changer plus tard dans Réglages › Accès et connexion.",
    goalCloudTitle: "Avec ChatGPT et Claude",
    goalCloudText:
      "Tes apps d'IA, y compris l'app Claude sur ton téléphone ou ton Mac, joignent palaia par " +
      "une adresse web sécurisée et se connectent avec ton compte. Ce tableau de bord reste " +
      "sur ton réseau privé.",
    goalPrivateTitle: "Uniquement sur mes propres appareils",
    goalPrivateText:
      "Pour les apps d'IA sur des ordinateurs de ton réseau privé, comme Claude Desktop ou " +
      "Claude Code CLI. ChatGPT et claude.ai ne peuvent pas se connecter.",
    recommended: "Recommandé",
    internetOffTitle: "Cela désactive l'accès depuis internet",
    internetOffText:
      "Ensuite, seuls les appareils de ton réseau ou de ton VPN peuvent joindre palaia. " +
      "ChatGPT, claude.ai et les autres apps qui se connectent depuis internet cessent de " +
      "fonctionner.",
    memoryReadyTitle: "Ta mémoire est prête",
    memoryReadyOne: (name: string) =>
      `« ${name} » est l'endroit où tes apps d'IA enregistrent et retrouvent des notes.`,
    memoryReadyMany: (count: number) =>
      `${count} mémoires sont prêtes pour tes apps d'IA.`,
    memoryTitle: "Crée ta première mémoire",
    memoryDescription:
      "Une mémoire est un dossier de notes que tes apps d'IA lisent et écrivent. Tu pourras en ajouter d'autres plus tard.",
    createMemory: "Créer la mémoire",
    nameLabel: "Nom",
    nameHint: "Minuscules, chiffres et tirets, par ex. work.",
    purposeLabel: "À quoi elle sert",
    purposeHint:
      "Les apps d'IA le lisent pour choisir la bonne mémoire. Laisse vide pour l'ajouter plus tard.",
    purposePlaceholder: "Projets, décisions et notes",
    moreOptions: "Plus d'options",
    folderLabel: "Dossier",
    folderHint:
      "Laisse vide pour la garder dans le dossier de données de palaia.",
    exampleNotes: "Ajouter deux notes d'exemple",
    exampleNotesNote: "— supprime-les quand tu veux",
    history:
      "Chaque modification est enregistrée avec son historique, tu peux donc l'annuler.",
    accountReadyTitle: "Ton compte est configuré",
    accountReadyCloud:
      "Tu t'en sers pour te connecter à ce tableau de bord et quand une app d'IA se connecte à palaia.",
    accountReadyPrivate: "Tu t'en sers pour te connecter à ce tableau de bord.",
    restartSignInTitle: "Redémarre palaia pour activer la connexion",
    restartSignInText:
      "À partir de là, le tableau de bord demande ton compte. La configuration continue ici. Si palaia te le demande, connecte-toi avec le compte que tu as créé.",
    accountOpenTitle: "Le tableau de bord ne demande pas encore ton compte",
    accountOpenText:
      "Ton compte est configuré, mais quiconque peut ouvrir cette adresse peut tout lire et tout modifier. Activer la connexion redémarre palaia une fois.",
    leaveOpen: "Le laisser ouvert",
    passwordsDiffer: "Les deux mots de passe ne sont pas identiques.",
    accountTitle: "Crée ton compte",
    accountCloud:
      "Tu te connectes avec ce compte au tableau de bord et à chaque connexion de ChatGPT ou " +
      "de Claude. Les apps d'IA ne voient jamais le mot de passe.",
    accountPrivate:
      "Facultatif. Avec un compte, ce tableau de bord te demande ton mot de passe. Sans " +
      "compte, n'importe qui sur ton réseau privé peut l'ouvrir.",
    skip: "Passer",
    createAccount: "Créer le compte",
    username: "Nom d'utilisateur",
    password: "Mot de passe",
    passwordHint: (length: number) => `Au moins ${length} caractères.`,
    repeatPassword: "Répète le mot de passe",
    suggestPassword: "Suggérer un mot de passe",
    suggestAnother: "En suggérer un autre",
    suggestedLabel: "Mot de passe suggéré",
    suggestedHint:
      "Il est maintenant dans les deux champs. Enregistre-le dans ton gestionnaire de mots de " +
      "passe ou note-le avant de continuer : palaia ne peut pas le réafficher.",
    copy: "Copier",
    passwordCopied: "Mot de passe copié.",
    passwordCopyFailed:
      "Impossible de copier. Sélectionne le mot de passe et copie-le toi-même.",
    signInRestartNote: "Activer la connexion redémarre palaia une fois.",
    doneTitle: "Tout est configuré",
    openPalaia: "Ouvrir palaia",
    connectAnother: "Connecter une autre app d'IA",
    rowMemory: "Mémoire",
    noneYet: "Aucune pour l'instant",
    rowAccount: "Compte",
    setUp: "Configuré",
    setUpOpen: "Configuré, mais le tableau de bord ne le demande pas",
    notSetUp: "Non configuré",
    rowCloud: "Accès cloud",
    on: "Activé",
    off: "Désactivé",
    rowApp: "App d'IA",
    connected: "Connectée",
    waitingFirst: "En attente de la première requête",
    pillDone: "Fait",
    pillOpen: "À faire",
    migrateHint: (phrase: string) =>
      `Tu as des notes ou une mémoire d'IA ailleurs ? Quand tu veux, dis à une app d'IA ` +
      `connectée à palaia « ${phrase} ». Rien ne change dans l'ancien outil.`,
    migratePhrase: "rapatrie mon ancienne mémoire dans palaia",
    restartByHandTitle: "Redémarre palaia sur son serveur",
    restartByHandText: (command: ReactNode) => (
      <>
        Ce palaia ne peut pas se redémarrer lui-même ici. Exécute {command} là
        où il tourne.
      </>
    ),
    restartByHandContinues:
      "Cette page continue d'elle-même dès que palaia est de retour.",
  },
  it: {
    documentTitle: "Configurazione · palaia",
    leaveSetup: "Esci dalla configurazione",
    cantReach: "palaia non è raggiungibile",
    loading: "Caricamento della configurazione…",
    noAnswerTitle: "palaia al momento non risponde",
    triesAgain: (error: string) => `${error} Questa pagina riprova da sola.`,
    needsALook: "palaia ha bisogno di un'occhiata",
    stillReachable: "Fino ad allora, palaia resta raggiungibile da internet.",
    continue: "Continua",
    stepGoal: "Come userai palaia",
    stepMemory: "La tua prima memoria",
    stepAccount: "Il tuo account",
    stepCloud: "Accesso cloud",
    stepConnect: "Collega un'app di AI",
    stepModel: "Riordino",
    stepConsolidation: "Quando riordinare",
    stepDone: "Fatto",
    goalTitle: "Come vuoi usare palaia?",
    goalDescription:
      "Puoi cambiarlo più tardi in Impostazioni › Accesso e login.",
    goalCloudTitle: "Con ChatGPT e Claude",
    goalCloudText:
      "Le tue app di AI, anche l'app di Claude sul telefono o sul Mac, raggiungono palaia " +
      "tramite un indirizzo web sicuro e accedono con il tuo account. Questa dashboard resta " +
      "nella tua rete privata.",
    goalPrivateTitle: "Solo sui miei dispositivi",
    goalPrivateText:
      "Per le app di AI sui computer della tua rete privata, come Claude Desktop o Claude " +
      "Code CLI. ChatGPT e claude.ai non possono collegarsi.",
    recommended: "Consigliato",
    internetOffTitle: "Questo disattiva l'accesso da internet",
    internetOffText:
      "Dopo, solo i dispositivi della tua rete o VPN raggiungono palaia. ChatGPT, claude.ai e " +
      "le altre app che si collegano da internet smettono di funzionare.",
    memoryReadyTitle: "La tua memoria è pronta",
    memoryReadyOne: (name: string) =>
      `«${name}» è dove le tue app di AI salvano e trovano le note.`,
    memoryReadyMany: (count: number) =>
      `${count} memorie sono pronte per le tue app di AI.`,
    memoryTitle: "Crea la tua prima memoria",
    memoryDescription:
      "Una memoria è una cartella di note che le tue app di AI leggono e scrivono. Potrai aggiungerne altre più tardi.",
    createMemory: "Crea memoria",
    nameLabel: "Nome",
    nameHint: "Lettere minuscole, numeri e trattini, ad es. work.",
    purposeLabel: "A cosa serve",
    purposeHint:
      "Le app di AI lo leggono per scegliere la memoria giusta. Lascialo vuoto per aggiungerlo più tardi.",
    purposePlaceholder: "Progetti, decisioni e note",
    moreOptions: "Altre opzioni",
    folderLabel: "Cartella",
    folderHint: "Lascialo vuoto per tenerla nella cartella dati di palaia.",
    exampleNotes: "Aggiungi due note di esempio",
    exampleNotesNote: "— eliminale quando vuoi",
    history:
      "Ogni modifica viene salvata con la sua cronologia, così puoi annullarla.",
    accountReadyTitle: "Il tuo account è configurato",
    accountReadyCloud:
      "Con questo accedi a questa dashboard e quando un'app di AI si collega a palaia.",
    accountReadyPrivate: "Con questo accedi a questa dashboard.",
    restartSignInTitle: "Riavvia palaia per attivare l'accesso",
    restartSignInText:
      "Da quel momento la dashboard chiede il tuo account. La configurazione continua qui. Se palaia lo chiede, accedi con l'account che hai creato.",
    accountOpenTitle: "La dashboard non chiede ancora il tuo account",
    accountOpenText:
      "Il tuo account è configurato, ma chiunque possa aprire questo indirizzo può leggere e modificare tutto. Attivando l'accesso, palaia si riavvia una volta.",
    leaveOpen: "Lasciarla aperta",
    passwordsDiffer: "Le due password non sono uguali.",
    accountTitle: "Crea il tuo account",
    accountCloud:
      "Con questo account accedi alla dashboard e ogni volta che si collega ChatGPT o Claude. " +
      "Le app di AI non vedono mai la password.",
    accountPrivate:
      "Facoltativo. Con un account, questa dashboard ti chiede la password. Senza, chiunque " +
      "nella tua rete privata può aprirla.",
    skip: "Salta",
    createAccount: "Crea account",
    username: "Nome utente",
    password: "Password",
    passwordHint: (length: number) => `Almeno ${length} caratteri.`,
    repeatPassword: "Ripeti la password",
    suggestPassword: "Suggerisci una password",
    suggestAnother: "Suggeriscine un'altra",
    suggestedLabel: "Password suggerita",
    suggestedHint:
      "Ora è in entrambi i campi. Salvala nel tuo gestore di password o annotala prima di " +
      "continuare: palaia non può mostrarla di nuovo.",
    copy: "Copia",
    passwordCopied: "Password copiata.",
    passwordCopyFailed:
      "Impossibile copiare. Seleziona la password e copiala tu.",
    signInRestartNote: "Attivando l'accesso, palaia si riavvia una volta.",
    doneTitle: "Tutto configurato",
    openPalaia: "Apri palaia",
    connectAnother: "Collega un'altra app di AI",
    rowMemory: "Memoria",
    noneYet: "Ancora nessuna",
    rowAccount: "Account",
    setUp: "Configurato",
    setUpOpen: "Configurato, ma la dashboard non lo chiede",
    notSetUp: "Non configurato",
    rowCloud: "Accesso cloud",
    on: "Attivo",
    off: "Disattivato",
    rowApp: "App di AI",
    connected: "Collegata",
    waitingFirst: "In attesa della prima richiesta",
    pillDone: "Fatto",
    pillOpen: "Da fare",
    migrateHint: (phrase: string) =>
      `Hai note o una memoria di AI altrove? Quando vuoi, di' a un'app di AI collegata a ` +
      `palaia «${phrase}». Nel vecchio strumento non cambia nulla.`,
    migratePhrase: "porta la mia vecchia memoria in palaia",
    restartByHandTitle: "Riavvia palaia sul suo server",
    restartByHandText: (command: ReactNode) => (
      <>
        Questo palaia non può riavviarsi da solo qui. Esegui {command} dove
        gira.
      </>
    ),
    restartByHandContinues:
      "Questa pagina continua da sola appena palaia è di nuovo disponibile.",
  },
});
