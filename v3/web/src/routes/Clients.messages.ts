/**
 * AI apps › Apps (`Clients.tsx`) in English, German, Spanish, French and
 * Italian — see `lib/i18n.ts`. The per-app texts from `lib/clients.ts`
 * (subtitles, plan notes, when-to-use) are not here.
 */
import { fullStop } from "../lib/format";
import { defineMessages } from "../lib/i18n";

export const clientsPageMessages = defineMessages("clientsPage", {
  en: {
    // Status of a row
    connectsFromInternet: "Connects from the internet",
    signsInWithAccount: "Signs in with your palaia account",
    readyToConnect: "Ready to connect",
    needsCloudMode: "Needs Cloud mode",
    needsSignIn: "Needs sign-in",
    turnOnSignInFirst: "Turn on sign-in for AI apps first",
    oneClickDownload: "One-click download",
    onPrivateNetwork: "On your private network",
    connected: "Connected",
    lastRequest: (ago: string) => `Last request ${ago}`,
    signedIn: (ago: string) => `Signed in ${ago}`,
    waitingForFirstUse: "Waiting for first use",
    keyCreatedNoRequest: "Access key created, no request yet",
    notConnected: "Not connected",
    manage: "Manage",
    howToConnect: "How to connect",
    connect: "Connect",
    rowAction: (action: string, app: string) => `${action}: ${app}`,

    // Signed-in apps in a panel
    toolSet: (name: string) => `Tool set: ${name}`,
    signOut: "Sign out",
    signOutTitle: (app: string) => `Sign ${app} out?`,
    signOutBody: (app: string) =>
      `${app} can no longer renew its sign-in and loses access to your memories within 15 minutes. To connect it again, sign in from the app once more.`,
    signedOut: (app: string) => `${app} is signed out.`,

    // Claude Desktop card
    connectApp: (app: string) => `Connect ${app}`,
    desktopDescription: "Download the Claude Desktop extension, then open it.",
    desktopStepsUnknown:
      "Claude Desktop shows palaia’s address. Click Install. Without palaia’s sign-in the " +
      "file brings a new access key; with sign-in on, a browser window opens the first " +
      "time Claude Desktop uses palaia: sign in with your palaia account and choose Allow.",
    desktopStepsSignIn:
      "Claude Desktop shows palaia’s address. Click Install. The first time Claude " +
      "Desktop uses palaia, a browser window opens: sign in with your palaia account " +
      "and choose Allow.",
    desktopStepsKey: "Claude Desktop shows palaia’s address and a new access key. Click Install.",
    preparingFile: "Preparing the file…",
    downloadExtension: "Download extension",
    connectedLastRequest: (ago: string) => `Connected — last request ${ago}.`,
    extensionDownloaded:
      "An extension was downloaded. This turns green when Claude Desktop sends its first request.",
    advanced: "Advanced",
    revokeAccess: "Revoke access",
    revoked: (app: string) => `${app} can no longer use palaia.`,
    revokeTitle: (app: string) => `Revoke access for ${app}?`,
    revokeBody: (app: string) =>
      `Every extension downloaded for ${app} stops working right away. Download a new one to connect it again.`,

    // Cloud app card
    pasteAddress: (withInstall: boolean, app: string) =>
      `${withInstall ? "Or paste" : "Paste"} this address into ${app}’s custom connector settings, then sign in with your palaia account when it asks.`,
    copy: "Copy",
    addressCopied: "Address copied.",
    addressCopyFailed: "Couldn't copy. Select the address and copy it yourself.",
    needsCloudTitle: (app: string) => `${app} needs Cloud mode`,
    setUpCloudMode: "Set up Cloud mode",
    needsCloudBody: (app: string) =>
      `${app} connects from the internet. Set up Cloud mode to give it a public address; your dashboard stays private.`,
    connectsFromInternetTitle: (app: string) => `${app} connects from the internet`,
    needsSignInTitle: (app: string) => `${app} needs sign-in for AI apps`,
    openAccess: "Open Access & sign-in",
    needsBoth:
      "It needs Cloud mode and sign-in for AI apps. Access & sign-in shows what this palaia has turned on.",
    needsSignInBody: (app: string) =>
      `${app} signs in with your palaia account. Turn on sign-in for AI apps, then come back here.`,

    // The page
    loadErrorTitle: "Couldn't load your AI apps",
    loadErrorBody: "palaia didn’t say which apps are connected, so this page can’t show them yet.",
    loading: "Loading your AI apps…",
    connectedCount: (connected: number, total: number) => `${connected} of ${total} connected`,
    colApp: "App",
    colHow: "How it connects",
    colStatus: "Status",
    colLastRequest: "Last request",
    colAction: "Action",
    groupInUse: "In use",
    groupAvailable: "Available",
    emptyInUse: "No app connected yet. Pick one below.",
    emptyAvailable: "Every supported app is in use.",
    noKeysTitle: "This palaia can't create access keys",
    noKeysBody: (app: string) =>
      `Its access key store is turned off, so ${app} can’t be connected from here.`,
  },
  de: {
    connectsFromInternet: "Verbindet sich über das Internet",
    signsInWithAccount: "Meldet sich mit deinem palaia-Konto an",
    readyToConnect: "Bereit zum Verbinden",
    needsCloudMode: "Braucht den Cloud-Modus",
    needsSignIn: "Braucht Anmeldung",
    turnOnSignInFirst: "Schalte zuerst die Anmeldung für KI-Apps ein",
    oneClickDownload: "Download mit einem Klick",
    onPrivateNetwork: "In deinem privaten Netzwerk",
    connected: "Verbunden",
    lastRequest: (ago: string) => `Letzte Anfrage ${ago}`,
    signedIn: (ago: string) => `Angemeldet ${ago}`,
    waitingForFirstUse: "Wartet auf die erste Nutzung",
    keyCreatedNoRequest: "Zugangsschlüssel erstellt, noch keine Anfrage",
    notConnected: "Nicht verbunden",
    manage: "Verwalten",
    howToConnect: "So verbindest du sie",
    connect: "Verbinden",
    rowAction: (action: string, app: string) => `${action}: ${app}`,

    // Signed-in apps in a panel
    toolSet: (name: string) => `Tool-Set: ${name}`,
    signOut: "Abmelden",
    signOutTitle: (app: string) => `${app} abmelden?`,
    signOutBody: (app: string) =>
      `${app} kann seine Anmeldung nicht mehr erneuern und verliert innerhalb von 15 Minuten den Zugriff auf deine Gedächtnisse. Um die App wieder zu verbinden, melde dich in ihr noch einmal an.`,
    signedOut: (app: string) => `${app} ist abgemeldet.`,

    connectApp: (app: string) => `${app} verbinden`,
    desktopDescription: "Lade die Erweiterung für Claude Desktop herunter und öffne sie.",
    desktopStepsUnknown:
      "Claude Desktop zeigt die Adresse von palaia. Klick auf „Installieren“. Ohne die " +
      "Anmeldung von palaia enthält die Datei einen neuen Zugangsschlüssel; ist die Anmeldung " +
      "an, öffnet sich beim ersten Mal, wenn Claude Desktop palaia nutzt, ein Browserfenster: " +
      "Melde dich mit deinem palaia-Konto an und wähle „Erlauben“.",
    desktopStepsSignIn:
      "Claude Desktop zeigt die Adresse von palaia. Klick auf „Installieren“. Beim ersten " +
      "Mal, wenn Claude Desktop palaia nutzt, öffnet sich ein Browserfenster: Melde dich mit " +
      "deinem palaia-Konto an und wähle „Erlauben“.",
    desktopStepsKey:
      "Claude Desktop zeigt die Adresse von palaia und einen neuen Zugangsschlüssel. Klick auf „Installieren“.",
    preparingFile: "Datei wird vorbereitet …",
    downloadExtension: "Erweiterung herunterladen",
    connectedLastRequest: (ago: string) => fullStop(`Verbunden – letzte Anfrage ${ago}`),
    extensionDownloaded:
      "Eine Erweiterung wurde heruntergeladen. Das hier wird grün, sobald Claude Desktop die erste Anfrage schickt.",
    advanced: "Erweitert",
    revokeAccess: "Zugriff entziehen",
    revoked: (app: string) => `${app} kann palaia nicht mehr nutzen.`,
    revokeTitle: (app: string) => `Zugriff für ${app} entziehen?`,
    revokeBody: (app: string) =>
      `Jede für ${app} heruntergeladene Erweiterung funktioniert sofort nicht mehr. Lade eine neue herunter, um sie wieder zu verbinden.`,

    pasteAddress: (withInstall: boolean, app: string) =>
      `${withInstall ? "Oder füg" : "Füg"} diese Adresse in die Einstellungen für eigene Konnektoren von ${app} ein und melde dich dann mit deinem palaia-Konto an, wenn danach gefragt wird.`,
    copy: "Kopieren",
    addressCopied: "Adresse kopiert.",
    addressCopyFailed: "Kopieren hat nicht geklappt. Markier die Adresse und kopier sie selbst.",
    needsCloudTitle: (app: string) => `${app} braucht den Cloud-Modus`,
    setUpCloudMode: "Cloud-Modus einrichten",
    needsCloudBody: (app: string) =>
      `${app} verbindet sich über das Internet. Richte den Cloud-Modus ein, damit es eine öffentliche Adresse bekommt; dein Dashboard bleibt privat.`,
    connectsFromInternetTitle: (app: string) => `${app} verbindet sich über das Internet`,
    needsSignInTitle: (app: string) => `${app} braucht die Anmeldung für KI-Apps`,
    openAccess: "Zugang & Anmeldung öffnen",
    needsBoth:
      "Dafür brauchst du den Cloud-Modus und die Anmeldung für KI-Apps. Unter „Zugang & Anmeldung“ siehst du, was dieses palaia eingeschaltet hat.",
    needsSignInBody: (app: string) =>
      `${app} meldet sich mit deinem palaia-Konto an. Schalte die Anmeldung für KI-Apps ein und komm dann hierher zurück.`,

    loadErrorTitle: "Deine KI-Apps konnten nicht geladen werden",
    loadErrorBody:
      "palaia hat nicht gesagt, welche Apps verbunden sind, deshalb kann diese Seite sie noch nicht zeigen.",
    loading: "Deine KI-Apps werden geladen …",
    connectedCount: (connected: number, total: number) => `${connected} von ${total} verbunden`,
    colApp: "App",
    colHow: "Verbindung",
    colStatus: "Status",
    colLastRequest: "Letzte Anfrage",
    colAction: "Aktion",
    groupInUse: "In Benutzung",
    groupAvailable: "Verfügbar",
    emptyInUse: "Noch keine App verbunden. Such unten eine aus.",
    emptyAvailable: "Alle unterstützten Apps sind in Benutzung.",
    noKeysTitle: "Dieses palaia kann keine Zugangsschlüssel erstellen",
    noKeysBody: (app: string) =>
      `Der Speicher für Zugangsschlüssel ist ausgeschaltet, deshalb lässt sich ${app} von hier aus nicht verbinden.`,
  },
  es: {
    connectsFromInternet: "Se conecta desde internet",
    signsInWithAccount: "Inicia sesión con tu cuenta de palaia",
    readyToConnect: "Lista para conectar",
    needsCloudMode: "Necesita el modo Nube",
    needsSignIn: "Necesita inicio de sesión",
    turnOnSignInFirst: "Activa primero el inicio de sesión para apps de IA",
    oneClickDownload: "Descarga con un clic",
    onPrivateNetwork: "En tu red privada",
    connected: "Conectada",
    lastRequest: (ago: string) => `Última solicitud ${ago}`,
    signedIn: (ago: string) => `Sesión iniciada ${ago}`,
    waitingForFirstUse: "Esperando el primer uso",
    keyCreatedNoRequest: "Clave de acceso creada, aún sin solicitudes",
    notConnected: "No conectada",
    manage: "Administrar",
    howToConnect: "Cómo conectarla",
    connect: "Conectar",
    rowAction: (action: string, app: string) => `${action}: ${app}`,

    // Signed-in apps in a panel
    toolSet: (name: string) => `Conjunto de herramientas: ${name}`,
    signOut: "Cerrar sesión",
    signOutTitle: (app: string) => `¿Cerrar la sesión de ${app}?`,
    signOutBody: (app: string) =>
      `${app} ya no podrá renovar su sesión y perderá el acceso a tus memorias en un máximo de 15 minutos. Para volver a conectarla, inicia sesión otra vez desde la app.`,
    signedOut: (app: string) => `Se cerró la sesión de ${app}.`,

    connectApp: (app: string) => `Conectar ${app}`,
    desktopDescription: "Descarga la extensión de Claude Desktop y ábrela.",
    desktopStepsUnknown:
      "Claude Desktop muestra la dirección de palaia. Haz clic en Instalar. Sin el inicio de " +
      "sesión de palaia, el archivo trae una clave de acceso nueva; con el inicio de sesión " +
      "activado, la primera vez que Claude Desktop use palaia se abre una ventana del " +
      "navegador: inicia sesión con tu cuenta de palaia y elige Permitir.",
    desktopStepsSignIn:
      "Claude Desktop muestra la dirección de palaia. Haz clic en Instalar. La primera vez " +
      "que Claude Desktop use palaia se abre una ventana del navegador: inicia sesión con tu " +
      "cuenta de palaia y elige Permitir.",
    desktopStepsKey:
      "Claude Desktop muestra la dirección de palaia y una clave de acceso nueva. Haz clic en Instalar.",
    preparingFile: "Preparando el archivo…",
    downloadExtension: "Descargar la extensión",
    connectedLastRequest: (ago: string) => `Conectada — última solicitud ${ago}.`,
    extensionDownloaded:
      "Se descargó una extensión. Esto se pone en verde cuando Claude Desktop envía su primera solicitud.",
    advanced: "Avanzado",
    revokeAccess: "Revocar el acceso",
    revoked: (app: string) => `${app} ya no puede usar palaia.`,
    revokeTitle: (app: string) => `¿Revocar el acceso de ${app}?`,
    revokeBody: (app: string) =>
      `Todas las extensiones descargadas para ${app} dejan de funcionar al instante. Descarga una nueva para volver a conectarla.`,

    pasteAddress: (withInstall: boolean, app: string) =>
      `${withInstall ? "O pega" : "Pega"} esta dirección en los ajustes de conectores personalizados de ${app} e inicia sesión con tu cuenta de palaia cuando te lo pida.`,
    copy: "Copiar",
    addressCopied: "Dirección copiada.",
    addressCopyFailed: "No se pudo copiar. Selecciona la dirección y cópiala tú.",
    needsCloudTitle: (app: string) => `${app} necesita el modo Nube`,
    setUpCloudMode: "Configurar el modo Nube",
    needsCloudBody: (app: string) =>
      `${app} se conecta desde internet. Configura el modo Nube para darle una dirección pública; tu panel sigue siendo privado.`,
    connectsFromInternetTitle: (app: string) => `${app} se conecta desde internet`,
    needsSignInTitle: (app: string) => `${app} necesita el inicio de sesión para apps de IA`,
    openAccess: "Abrir Acceso e inicio de sesión",
    needsBoth:
      "Necesita el modo Nube y el inicio de sesión para apps de IA. En Acceso e inicio de sesión ves qué ha activado este palaia.",
    needsSignInBody: (app: string) =>
      `${app} inicia sesión con tu cuenta de palaia. Activa el inicio de sesión para apps de IA y vuelve aquí.`,

    loadErrorTitle: "No se pudieron cargar tus apps de IA",
    loadErrorBody:
      "palaia no dijo qué apps están conectadas, así que esta página aún no puede mostrarlas.",
    loading: "Cargando tus apps de IA…",
    connectedCount: (connected: number, total: number) => `${connected} de ${total} conectadas`,
    colApp: "App",
    colHow: "Cómo se conecta",
    colStatus: "Estado",
    colLastRequest: "Última solicitud",
    colAction: "Acción",
    groupInUse: "En uso",
    groupAvailable: "Disponibles",
    emptyInUse: "Todavía no hay ninguna app conectada. Elige una abajo.",
    emptyAvailable: "Todas las apps compatibles están en uso.",
    noKeysTitle: "Este palaia no puede crear claves de acceso",
    noKeysBody: (app: string) =>
      `Su almacén de claves de acceso está desactivado, así que ${app} no se puede conectar desde aquí.`,
  },
  fr: {
    connectsFromInternet: "Se connecte depuis internet",
    signsInWithAccount: "Se connecte avec ton compte palaia",
    readyToConnect: "Prête à connecter",
    needsCloudMode: "Demande le mode Cloud",
    needsSignIn: "Demande la connexion",
    turnOnSignInFirst: "Active d'abord la connexion pour les apps d'IA",
    oneClickDownload: "Téléchargement en un clic",
    onPrivateNetwork: "Sur ton réseau privé",
    connected: "Connectée",
    lastRequest: (ago: string) => `Dernière requête ${ago}`,
    signedIn: (ago: string) => `Connectée ${ago}`,
    waitingForFirstUse: "En attente d'une première utilisation",
    keyCreatedNoRequest: "Clé d'accès créée, pas encore de requête",
    notConnected: "Non connectée",
    manage: "Gérer",
    howToConnect: "Comment la connecter",
    connect: "Connecter",
    rowAction: (action: string, app: string) => `${action} : ${app}`,

    // Signed-in apps in a panel
    toolSet: (name: string) => `Jeu d'outils : ${name}`,
    signOut: "Se déconnecter",
    signOutTitle: (app: string) => `Déconnecter ${app} ?`,
    signOutBody: (app: string) =>
      `${app} ne pourra plus renouveler sa connexion et perdra l'accès à tes mémoires dans les 15 minutes. Pour la reconnecter, connecte-toi à nouveau depuis l'app.`,
    signedOut: (app: string) => `${app} est déconnectée.`,

    connectApp: (app: string) => `Connecter ${app}`,
    desktopDescription: "Télécharge l'extension de Claude Desktop, puis ouvre-la.",
    desktopStepsUnknown:
      "Claude Desktop affiche l'adresse de palaia. Clique sur Installer. Sans la connexion " +
      "de palaia, le fichier apporte une nouvelle clé d'accès ; avec la connexion activée, " +
      "une fenêtre de navigateur s'ouvre la première fois que Claude Desktop utilise palaia : " +
      "connecte-toi avec ton compte palaia et choisis Autoriser.",
    desktopStepsSignIn:
      "Claude Desktop affiche l'adresse de palaia. Clique sur Installer. La première fois " +
      "que Claude Desktop utilise palaia, une fenêtre de navigateur s'ouvre : connecte-toi " +
      "avec ton compte palaia et choisis Autoriser.",
    desktopStepsKey:
      "Claude Desktop affiche l'adresse de palaia et une nouvelle clé d'accès. Clique sur Installer.",
    preparingFile: "Préparation du fichier…",
    downloadExtension: "Télécharger l'extension",
    connectedLastRequest: (ago: string) => `Connectée — dernière requête ${ago}.`,
    extensionDownloaded:
      "Une extension a été téléchargée. Ceci passe au vert dès que Claude Desktop envoie sa première requête.",
    advanced: "Avancé",
    revokeAccess: "Révoquer l'accès",
    revoked: (app: string) => `${app} ne peut plus utiliser palaia.`,
    revokeTitle: (app: string) => `Révoquer l'accès de ${app} ?`,
    revokeBody: (app: string) =>
      `Toutes les extensions téléchargées pour ${app} cessent de fonctionner immédiatement. Télécharges-en une nouvelle pour la reconnecter.`,

    pasteAddress: (withInstall: boolean, app: string) =>
      `${withInstall ? "Ou colle" : "Colle"} cette adresse dans les réglages des connecteurs personnalisés de ${app}, puis connecte-toi avec ton compte palaia quand il te le demande.`,
    copy: "Copier",
    addressCopied: "Adresse copiée.",
    addressCopyFailed: "Impossible de copier. Sélectionne l'adresse et copie-la toi-même.",
    needsCloudTitle: (app: string) => `${app} demande le mode Cloud`,
    setUpCloudMode: "Configurer le mode Cloud",
    needsCloudBody: (app: string) =>
      `${app} se connecte depuis internet. Configure le mode Cloud pour lui donner une adresse publique ; ton tableau de bord reste privé.`,
    connectsFromInternetTitle: (app: string) => `${app} se connecte depuis internet`,
    needsSignInTitle: (app: string) => `${app} demande la connexion pour les apps d'IA`,
    openAccess: "Ouvrir Accès et connexion",
    needsBoth:
      "Il faut le mode Cloud et la connexion pour les apps d'IA. Accès et connexion montre ce que ce palaia a activé.",
    needsSignInBody: (app: string) =>
      `${app} se connecte avec ton compte palaia. Active la connexion pour les apps d'IA, puis reviens ici.`,

    loadErrorTitle: "Impossible de charger tes apps d'IA",
    loadErrorBody:
      "palaia n'a pas dit quelles apps sont connectées, donc cette page ne peut pas encore les afficher.",
    loading: "Chargement de tes apps d'IA…",
    connectedCount: (connected: number, total: number) => `${connected} sur ${total} connectées`,
    colApp: "App",
    colHow: "Connexion",
    colStatus: "Statut",
    colLastRequest: "Dernière requête",
    colAction: "Action",
    groupInUse: "Utilisées",
    groupAvailable: "Disponibles",
    emptyInUse: "Aucune app connectée pour l'instant. Choisis-en une ci-dessous.",
    emptyAvailable: "Toutes les apps prises en charge sont utilisées.",
    noKeysTitle: "Ce palaia ne peut pas créer de clés d'accès",
    noKeysBody: (app: string) =>
      `Son stockage de clés d'accès est désactivé, donc ${app} ne peut pas être connectée d'ici.`,
  },
  it: {
    connectsFromInternet: "Si collega da internet",
    signsInWithAccount: "Accede con il tuo account palaia",
    readyToConnect: "Pronta da collegare",
    needsCloudMode: "Richiede la modalità Cloud",
    needsSignIn: "Richiede l'accesso",
    turnOnSignInFirst: "Attiva prima l'accesso per le app di AI",
    oneClickDownload: "Download con un clic",
    onPrivateNetwork: "Sulla tua rete privata",
    connected: "Collegata",
    lastRequest: (ago: string) => `Ultima richiesta ${ago}`,
    signedIn: (ago: string) => `Accesso effettuato ${ago}`,
    waitingForFirstUse: "In attesa del primo utilizzo",
    keyCreatedNoRequest: "Chiave di accesso creata, ancora nessuna richiesta",
    notConnected: "Non collegata",
    manage: "Gestisci",
    howToConnect: "Come collegarla",
    connect: "Collega",
    rowAction: (action: string, app: string) => `${action}: ${app}`,

    // Signed-in apps in a panel
    toolSet: (name: string) => `Set di strumenti: ${name}`,
    signOut: "Esci",
    signOutTitle: (app: string) => `Disconnettere ${app}?`,
    signOutBody: (app: string) =>
      `${app} non potrà più rinnovare l'accesso e perderà l'accesso alle tue memorie entro 15 minuti. Per collegarla di nuovo, accedi ancora una volta dall'app.`,
    signedOut: (app: string) => `${app} è disconnessa.`,

    connectApp: (app: string) => `Collega ${app}`,
    desktopDescription: "Scarica l'estensione di Claude Desktop, poi aprila.",
    desktopStepsUnknown:
      "Claude Desktop mostra l'indirizzo di palaia. Clicca su Installa. Senza l'accesso di " +
      "palaia il file porta con sé una nuova chiave di accesso; con l'accesso attivo, la " +
      "prima volta che Claude Desktop usa palaia si apre una finestra del browser: accedi " +
      "con il tuo account palaia e scegli Consenti.",
    desktopStepsSignIn:
      "Claude Desktop mostra l'indirizzo di palaia. Clicca su Installa. La prima volta che " +
      "Claude Desktop usa palaia si apre una finestra del browser: accedi con il tuo account " +
      "palaia e scegli Consenti.",
    desktopStepsKey:
      "Claude Desktop mostra l'indirizzo di palaia e una nuova chiave di accesso. Clicca su Installa.",
    preparingFile: "Preparazione del file…",
    downloadExtension: "Scarica l'estensione",
    connectedLastRequest: (ago: string) => `Collegata — ultima richiesta ${ago}.`,
    extensionDownloaded:
      "Un'estensione è stata scaricata. Qui diventa verde quando Claude Desktop invia la sua prima richiesta.",
    advanced: "Avanzate",
    revokeAccess: "Revoca l'accesso",
    revoked: (app: string) => `${app} non può più usare palaia.`,
    revokeTitle: (app: string) => `Revocare l'accesso di ${app}?`,
    revokeBody: (app: string) =>
      `Ogni estensione scaricata per ${app} smette subito di funzionare. Scaricane una nuova per collegarla di nuovo.`,

    pasteAddress: (withInstall: boolean, app: string) =>
      `${withInstall ? "Oppure incolla" : "Incolla"} questo indirizzo nelle impostazioni dei connettori personalizzati di ${app}, poi accedi con il tuo account palaia quando te lo chiede.`,
    copy: "Copia",
    addressCopied: "Indirizzo copiato.",
    addressCopyFailed: "Impossibile copiare. Seleziona l'indirizzo e copialo tu.",
    needsCloudTitle: (app: string) => `${app} richiede la modalità Cloud`,
    setUpCloudMode: "Configura la modalità Cloud",
    needsCloudBody: (app: string) =>
      `${app} si collega da internet. Configura la modalità Cloud per dargli un indirizzo pubblico; la tua dashboard resta privata.`,
    connectsFromInternetTitle: (app: string) => `${app} si collega da internet`,
    needsSignInTitle: (app: string) => `${app} richiede l'accesso per le app di AI`,
    openAccess: "Apri Accesso e login",
    needsBoth:
      "Richiede la modalità Cloud e l'accesso per le app di AI. In Accesso e login vedi che cosa ha attivato questo palaia.",
    needsSignInBody: (app: string) =>
      `${app} accede con il tuo account palaia. Attiva l'accesso per le app di AI, poi torna qui.`,

    loadErrorTitle: "Impossibile caricare le tue app di AI",
    loadErrorBody:
      "palaia non ha detto quali app sono collegate, quindi questa pagina non può ancora mostrarle.",
    loading: "Caricamento delle tue app di AI…",
    connectedCount: (connected: number, total: number) => `${connected} di ${total} collegate`,
    colApp: "App",
    colHow: "Come si collega",
    colStatus: "Stato",
    colLastRequest: "Ultima richiesta",
    colAction: "Azione",
    groupInUse: "In uso",
    groupAvailable: "Disponibili",
    emptyInUse: "Nessuna app collegata per ora. Scegline una qui sotto.",
    emptyAvailable: "Tutte le app supportate sono in uso.",
    noKeysTitle: "Questo palaia non può creare chiavi di accesso",
    noKeysBody: (app: string) =>
      `Il suo archivio delle chiavi di accesso è disattivato, quindi ${app} non si può collegare da qui.`,
  },
});
