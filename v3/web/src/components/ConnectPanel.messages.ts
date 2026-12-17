/**
 * The connect panel's texts (`ConnectPanel.tsx`, an app on the private
 * network), in every language — see `lib/i18n.ts`. The app's name comes
 * in as `app`; the texts of the app list itself are in
 * `lib/clients.messages.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const connectPanelMessages = defineMessages("connectPanel", {
  en: {
    toolSet: "Tool set",
    toolSetOption: (label: string, tools: number) => `${label} · ${tools} tools`,
    toolSetHint: (app: string) =>
      `Tool sets limit which memories and tools ${app} sees. Fewer tools help an AI pick the ` +
      "right one. Change them under Settings › Advanced.",
    revoked: (app: string) => `${app} can no longer use palaia.`,
    more: "More options",
    waitingFor: (app: string) => `Waiting for ${app} …`,
    lastRequest: (ago: string) => `Last request ${ago}`,
    signedInAgo: (ago: string) => `Signed in ${ago}`,
    connectAgainHint: (app: string) =>
      `Setting up ${app} on another computer, or again on this one? Connect again.`,
    connectAgain: "Connect again",
    signOut: "Sign out",
    signOutTitle: (app: string) => `Sign ${app} out?`,
    signOutBody: (app: string) =>
      `${app} can no longer renew its sign-in. It stops reading and saving your memories ` +
      "once the current one runs out, within 15 minutes by default. To connect it again, " +
      "paste the command again.",
    signedOut: (app: string) => `${app} is signed out.`,
    signInIntro: (app: string) =>
      `${app} signs in with your palaia account, so there is no access key to copy.`,
    pasteInTerminal: "Paste this into a terminal and press Enter",
    signInNext: "Your browser opens: sign in with your palaia account and click Allow.",
    letAppSetUp: (app: string) => `Or let ${app} set it up`,
    pasteIntoChat: (app: string) => `Paste it into a chat with ${app}.`,
    keyInsteadHint: "No browser on this computer, or signing in doesn’t work? Use an access key.",
    useKeyInstead: "Use an access key instead",
    signInInsteadHint: (app: string) =>
      `${app} can also sign in with your palaia account, with no key to copy.`,
    useSignInInstead: "Sign in with your account instead",
    createKeyTitle: (app: string) => `Create an access key for ${app}`,
    createKeyHint: "Next you paste one command, and the key is already in it.",
    alreadySetUp: (app: string) => `Already set up ${app}? Then try it`,
    replaceToContinue:
      "Not set up yet, or the key is lost? palaia shows a key only once, so replace it: you get " +
      "a new command, and the old key stops working.",
    askIt: (app: string) => `Ask ${app}: “What do you remember about this project?”`,
    openSettings: "Open ChatGPT settings",
    desktopAdd:
      "In Settings › MCP servers, choose Add server. Enter palaia as the name, select " +
      "Streamable HTTP and paste this URL. If palaia is already listed, edit its entry instead.",
    desktopHeader:
      "Under Headers, choose Add header. Enter Authorization as the name and paste the full " +
      "value below. Leave Bearer token env var empty.",
    desktopSave: "Choose Save, then Restart.",
    desktopAuthenticate:
      "Choose Save, then Restart. Next to palaia, choose Authenticate and allow access in your " +
      "browser. If you cancel, choose Authenticate again.",
    desktopHelp:
      "Can’t connect? Check that this computer can reach this palaia. If MCP servers is " +
      "missing, update ChatGPT and check your workspace permissions.",
    desktopFile: "Settings file",
    desktopTestThen: "In a new local Codex chat, send this test message.",
    desktopReadOnly: "Test read-only access",
    desktopReplace:
      "palaia creates a new key with the same permissions and turns the old one off. Then " +
      "replace the Authorization value in ChatGPT with the new one.",
    desktopReplaceToContinue:
      "Not set up yet, or the key is lost? palaia shows a key only once, so replace it and " +
      "paste the new Authorization value into ChatGPT. The old key stops working.",
    desktopSignOut:
      "ChatGPT can no longer renew its sign-in. It stops reading and saving your memories " +
      "once the current one runs out, within 15 minutes by default. To connect again, choose " +
      "Authenticate next to palaia in ChatGPT.",
    replacedDesktop: "New access key created. Update your local settings.",
    replaced: "New access key created. Paste the new command into the app.",
    replacedOldMayWork: (detail: string) =>
      `New access key created, but the old one may still work. ${detail} Replace the access ` +
      "key again to turn it off.",
    copied: (what: string) => `${what} copied.`,
    copyFailed: "Couldn't copy. Select the text and copy it yourself.",
    command: "Command",
    settings: "Settings",
    prompt: "Prompt",
    accessKey: "Access key",
    testPrompt: "Test prompt",
    connected: "Connected",
    introDesktop: "Connect directly from a computer that can reach this palaia.",
    desktopSettingsTab: "Desktop settings",
    codexCliTab: "Codex CLI",
    title: (app: string) => `Connect ${app}`,
    chooseWhat: (app: string) => `Choose what ${app} can use`,
    memory: "Memory",
    read: "Read",
    save: "Save",
    readMemory: (memory: string) => `Read ${memory}`,
    saveToMemory: (memory: string) => `Save to ${memory}`,
    uncheckSave: "Uncheck Save for read-only access.",
    selectOne: "Select at least one memory.",
    noMemoryYet: "This tool set has no memory yet. The key works as soon as you create one.",
    everyMemory: "Every memory, read and save.",
    creatingKey: "Creating access key…",
    createKey: "Create access key",
    managePalaia: (app: string) =>
      `Let ${app} manage palaia: updates, settings, backups, connections`,
    managePalaiaHint:
      "Only tick this for an app you trust like yourself. It could change every setting and " +
      "start every action the dashboard has. You can take it back under AI apps.",
    setUp: "Set up the connection",
    pasteInto: (app: string) => `Paste into ${app}`,
    howToConnect: (app: string) => `How to connect ${app}`,
    copy: "Copy",
    copySettings: "Copy settings",
    download: (file: string) => `Download ${file}`,
    saveWhere: (app: string) => `Save it where ${app} reads its settings.`,
    copyPrompt: "Copy prompt",
    keyShownOnce: "Access key (shown once)",
    keepKeyLocal: "Keep the key in your local settings. Paste only the test prompt into chat.",
    keyInCommand: "It’s already in the command above. palaia can’t show it again.",
    replaceKey: "Replace access key",
    revokeAccess: "Revoke access",
    revokeTitle: (app: string) => `Revoke access for ${app}?`,
    revokeBody: (app: string) =>
      `${app} stops reading and saving your memories right away. You can connect it again ` +
      "later with a new access key.",
    replaceTitle: (app: string) => `Replace the access key for ${app}?`,
    replaceBody: (app: string) =>
      "palaia creates a new key with the same permissions and turns the old one off. " +
      `${app} stops working until you paste the new command.`,
  },
  de: {
    toolSet: "Tool-Set",
    toolSetOption: (label: string, tools: number) => `${label} · ${tools} Tools`,
    toolSetHint: (app: string) =>
      `Ein Tool-Set legt fest, welche Gedächtnisse und Tools ${app} sieht. Mit weniger Tools ` +
      "findet eine KI leichter das richtige. Ändern kannst du sie unter Einstellungen › Erweitert.",
    revoked: (app: string) => `${app} kann palaia nicht mehr nutzen.`,
    more: "Weitere Optionen",
    waitingFor: (app: string) => `Warte auf ${app} …`,
    lastRequest: (ago: string) => `Letzte Anfrage ${ago}`,
    signedInAgo: (ago: string) => `Angemeldet ${ago}`,
    connectAgainHint: (app: string) =>
      `${app} auf einem anderen Computer oder hier noch einmal einrichten? Verbinde neu.`,
    connectAgain: "Neu verbinden",
    signOut: "Abmelden",
    signOutTitle: (app: string) => `${app} abmelden?`,
    signOutBody: (app: string) =>
      `${app} kann seine Anmeldung nicht mehr erneuern. Sobald die aktuelle abläuft, ` +
      "standardmäßig nach höchstens 15 Minuten, kann die App deine Gedächtnisse nicht mehr " +
      "lesen und nichts mehr darin speichern. Um sie wieder zu verbinden, füg den Befehl " +
      "noch einmal ein.",
    signedOut: (app: string) => `${app} ist abgemeldet.`,
    signInIntro: (app: string) =>
      `${app} meldet sich mit deinem palaia-Konto an, du musst also keinen Zugangsschlüssel ` +
      "kopieren.",
    pasteInTerminal: "Füg das in ein Terminal ein und drück Enter",
    signInNext:
      "Dein Browser öffnet sich: Melde dich mit deinem palaia-Konto an und klick auf Erlauben.",
    letAppSetUp: (app: string) => `Oder lass ${app} das einrichten`,
    pasteIntoChat: (app: string) => `Füg das in einen Chat mit ${app} ein.`,
    keyInsteadHint:
      "Kein Browser auf diesem Computer, oder die Anmeldung klappt nicht? Nimm einen " +
      "Zugangsschlüssel.",
    useKeyInstead: "Stattdessen einen Zugangsschlüssel nutzen",
    signInInsteadHint: (app: string) =>
      `${app} kann sich auch mit deinem palaia-Konto anmelden, ganz ohne Schlüssel zum Kopieren.`,
    useSignInInstead: "Stattdessen mit deinem Konto anmelden",
    createKeyTitle: (app: string) => `Erstell einen Zugangsschlüssel für ${app}`,
    createKeyHint: "Danach fügst du einen Befehl ein, in dem der Schlüssel schon steht.",
    alreadySetUp: (app: string) => `${app} schon eingerichtet? Dann probier es aus`,
    replaceToContinue:
      "Noch nicht eingerichtet, oder der Schlüssel ist weg? palaia zeigt einen Schlüssel nur " +
      "einmal, also ersetz ihn: Du bekommst einen neuen Befehl, und der alte Schlüssel " +
      "funktioniert nicht mehr.",
    askIt: (app: string) => `Frag ${app}: „Was weißt du über dieses Projekt?“`,
    openSettings: "ChatGPT-Einstellungen öffnen",
    desktopAdd:
      "Wähl unter Settings › MCP servers den Punkt Add server. Gib palaia als Namen ein, wähl " +
      "Streamable HTTP und füg diese URL ein. Steht palaia dort schon, bearbeite stattdessen " +
      "seinen Eintrag.",
    desktopHeader:
      "Wähl unter Headers den Punkt Add header. Gib Authorization als Namen ein und füg den " +
      "ganzen Wert von unten ein. Lass Bearer token env var leer.",
    desktopSave: "Wähl Save und dann Restart.",
    desktopAuthenticate:
      "Wähl Save und dann Restart. Wähl neben palaia Authenticate und erlaub den Zugriff im " +
      "Browser. Hast du abgebrochen, wähl noch einmal Authenticate.",
    desktopHelp:
      "Keine Verbindung? Prüf, ob dieser Computer dieses palaia erreicht. Fehlt MCP servers, " +
      "aktualisier ChatGPT und prüf deine Rechte im Workspace.",
    desktopFile: "Einstellungsdatei",
    desktopTestThen: "Schick diese Testnachricht in einem neuen lokalen Codex-Chat.",
    desktopReadOnly: "Nur Lesezugriff testen",
    desktopReplace:
      "palaia erstellt einen neuen Schlüssel mit denselben Rechten und schaltet den alten ab. " +
      "Ersetz danach den Wert bei Authorization in ChatGPT durch den neuen.",
    desktopReplaceToContinue:
      "Noch nicht eingerichtet, oder der Schlüssel ist weg? palaia zeigt einen Schlüssel nur " +
      "einmal, also ersetz ihn und füg den neuen Wert bei Authorization in ChatGPT ein. Der " +
      "alte Schlüssel funktioniert dann nicht mehr.",
    desktopSignOut:
      "ChatGPT kann seine Anmeldung nicht mehr erneuern. Sobald die aktuelle abläuft, " +
      "standardmäßig nach höchstens 15 Minuten, kann es deine Gedächtnisse nicht mehr lesen " +
      "und nichts mehr darin speichern. Um es wieder zu verbinden, wähl in ChatGPT neben " +
      "palaia Authenticate.",
    replacedDesktop: "Neuer Zugangsschlüssel erstellt. Aktualisier deine lokalen Einstellungen.",
    replaced: "Neuer Zugangsschlüssel erstellt. Füg den neuen Befehl in die App ein.",
    replacedOldMayWork: (detail: string) =>
      `Neuer Zugangsschlüssel erstellt, aber der alte funktioniert vielleicht noch. ${detail} ` +
      "Ersetz den Zugangsschlüssel noch einmal, um ihn abzuschalten.",
    copied: (what: string) => `${what} kopiert.`,
    copyFailed: "Kopieren ging nicht. Markier den Text und kopier ihn selbst.",
    command: "Befehl",
    settings: "Einstellungen",
    prompt: "Prompt",
    accessKey: "Zugangsschlüssel",
    testPrompt: "Test-Prompt",
    connected: "Verbunden",
    introDesktop: "Verbinde dich direkt von einem Computer, der dieses palaia erreicht.",
    desktopSettingsTab: "Desktop-Einstellungen",
    codexCliTab: "Codex CLI",
    title: (app: string) => `${app} verbinden`,
    chooseWhat: (app: string) => `Wähl, was ${app} nutzen darf`,
    memory: "Gedächtnis",
    read: "Lesen",
    save: "Speichern",
    readMemory: (memory: string) => `${memory} lesen`,
    saveToMemory: (memory: string) => `In ${memory} speichern`,
    uncheckSave: "Nimm das Häkchen bei Speichern weg, wenn die App nur lesen soll.",
    selectOne: "Wähl mindestens ein Gedächtnis.",
    noMemoryYet:
      "Dieses Tool-Set hat noch kein Gedächtnis. Der Schlüssel funktioniert, sobald du eins " +
      "anlegst.",
    everyMemory: "Jedes Gedächtnis, lesen und speichern.",
    creatingKey: "Zugangsschlüssel wird erstellt…",
    createKey: "Zugangsschlüssel erstellen",
    managePalaia: (app: string) =>
      `${app} darf palaia verwalten: Updates, Einstellungen, Backups, Verbindungen`,
    managePalaiaHint:
      "Setz den Haken nur bei einer App, der du wie dir selbst vertraust. Sie könnte jede " +
      "Einstellung ändern und alles starten, was das Dashboard kann. Unter „KI-Apps“ kannst du es " +
      "jederzeit zurücknehmen.",
    setUp: "Verbindung einrichten",
    pasteInto: (app: string) => `In ${app} einfügen`,
    howToConnect: (app: string) => `So verbindest du ${app}`,
    copy: "Kopieren",
    copySettings: "Einstellungen kopieren",
    download: (file: string) => `${file} herunterladen`,
    saveWhere: (app: string) => `Speichere sie dort, wo ${app} seine Einstellungen liest.`,
    copyPrompt: "Prompt kopieren",
    keyShownOnce: "Zugangsschlüssel (wird nur einmal gezeigt)",
    keepKeyLocal:
      "Lass den Schlüssel in deinen lokalen Einstellungen. Füg nur den Test-Prompt in den Chat ein.",
    keyInCommand: "Er steht schon im Befehl oben. palaia kann ihn nicht noch einmal zeigen.",
    replaceKey: "Zugangsschlüssel ersetzen",
    revokeAccess: "Zugriff entziehen",
    revokeTitle: (app: string) => `${app} den Zugriff entziehen?`,
    revokeBody: (app: string) =>
      `${app} kann deine Gedächtnisse ab sofort nicht mehr lesen und nichts mehr darin ` +
      "speichern. Mit einem neuen Zugangsschlüssel kannst du die App später wieder verbinden.",
    replaceTitle: (app: string) => `Zugangsschlüssel für ${app} ersetzen?`,
    replaceBody: (app: string) =>
      "palaia erstellt einen neuen Schlüssel mit denselben Rechten und schaltet den alten ab. " +
      `${app} funktioniert erst wieder, wenn du den neuen Befehl einfügst.`,
  },
  es: {
    toolSet: "Conjunto de herramientas",
    toolSetOption: (label: string, tools: number) => `${label} · ${tools} herramientas`,
    toolSetHint: (app: string) =>
      `Un conjunto de herramientas limita qué memorias y herramientas ve ${app}. Con menos ` +
      "herramientas, una IA elige más fácilmente la correcta. Puedes cambiarlo en Ajustes › Avanzado.",
    revoked: (app: string) => `${app} ya no puede usar palaia.`,
    more: "Más opciones",
    waitingFor: (app: string) => `Esperando a ${app} …`,
    lastRequest: (ago: string) => `Última solicitud ${ago}`,
    signedInAgo: (ago: string) => `Sesión iniciada ${ago}`,
    connectAgainHint: (app: string) =>
      `¿Configuras ${app} en otro ordenador, o de nuevo en este? Vuelve a conectar.`,
    connectAgain: "Volver a conectar",
    signOut: "Cerrar sesión",
    signOutTitle: (app: string) => `¿Cerrar la sesión de ${app}?`,
    signOutBody: (app: string) =>
      `${app} ya no puede renovar su inicio de sesión. En cuanto caduque el actual, por defecto ` +
      "en 15 minutos como máximo, deja de leer y de guardar tus memorias. Para volver a " +
      "conectarla, pega el comando otra vez.",
    signedOut: (app: string) => `Se cerró la sesión de ${app}.`,
    signInIntro: (app: string) =>
      `${app} inicia sesión con tu cuenta de palaia, así que no hay que copiar ninguna clave de acceso.`,
    pasteInTerminal: "Pega esto en una terminal y pulsa Intro",
    signInNext:
      "Se abre tu navegador: inicia sesión con tu cuenta de palaia y haz clic en Permitir.",
    letAppSetUp: (app: string) => `O deja que ${app} lo configure`,
    pasteIntoChat: (app: string) => `Pégalo en un chat con ${app}.`,
    keyInsteadHint:
      "¿No hay navegador en este ordenador, o iniciar sesión no funciona? Usa una clave de acceso.",
    useKeyInstead: "Usar una clave de acceso en su lugar",
    signInInsteadHint: (app: string) =>
      `${app} también puede iniciar sesión con tu cuenta de palaia, sin ninguna clave que copiar.`,
    useSignInInstead: "Iniciar sesión con tu cuenta en su lugar",
    createKeyTitle: (app: string) => `Crea una clave de acceso para ${app}`,
    createKeyHint: "Después pegas un comando que ya lleva la clave dentro.",
    alreadySetUp: (app: string) => `¿Ya configuraste ${app}? Entonces pruébalo`,
    replaceToContinue:
      "¿Aún no está configurado, o se perdió la clave? palaia muestra una clave solo una vez, " +
      "así que sustitúyela: recibes un comando nuevo y la clave antigua deja de funcionar.",
    askIt: (app: string) => `Pregunta a ${app}: «¿Qué recuerdas de este proyecto?»`,
    openSettings: "Abrir los ajustes de ChatGPT",
    desktopAdd:
      "En Settings › MCP servers, elige Add server. Escribe palaia como nombre, selecciona " +
      "Streamable HTTP y pega esta URL. Si palaia ya aparece, edita su entrada.",
    desktopHeader:
      "En Headers, elige Add header. Escribe Authorization como nombre y pega el valor " +
      "completo de abajo. Deja vacío Bearer token env var.",
    desktopSave: "Elige Save y después Restart.",
    desktopAuthenticate:
      "Elige Save y después Restart. Junto a palaia, elige Authenticate y permite el acceso " +
      "en el navegador. Si cancelas, vuelve a elegir Authenticate.",
    desktopHelp:
      "¿No conecta? Comprueba que este ordenador llega a este palaia. Si no aparece MCP " +
      "servers, actualiza ChatGPT y revisa tus permisos en el espacio de trabajo.",
    desktopFile: "Archivo de ajustes",
    desktopTestThen: "Envía este mensaje de prueba en un chat local nuevo de Codex.",
    desktopReadOnly: "Probar el acceso de solo lectura",
    desktopReplace:
      "palaia crea una clave nueva con los mismos permisos y desactiva la antigua. Después, " +
      "sustituye el valor de Authorization en ChatGPT por el nuevo.",
    desktopReplaceToContinue:
      "¿Aún no está configurado, o se perdió la clave? palaia muestra una clave solo una vez, " +
      "así que sustitúyela y pega el nuevo valor de Authorization en ChatGPT. La clave antigua " +
      "deja de funcionar.",
    desktopSignOut:
      "ChatGPT ya no puede renovar su inicio de sesión. En cuanto caduque el actual, por " +
      "defecto en 15 minutos como máximo, deja de leer y de guardar tus memorias. Para volver " +
      "a conectarlo, elige Authenticate junto a palaia en ChatGPT.",
    replacedDesktop: "Se creó una nueva clave de acceso. Actualiza tus ajustes locales.",
    replaced: "Se creó una nueva clave de acceso. Pega el nuevo comando en la app.",
    replacedOldMayWork: (detail: string) =>
      `Se creó una nueva clave de acceso, pero la antigua puede seguir funcionando. ${detail} ` +
      "Vuelve a sustituir la clave de acceso para desactivarla.",
    copied: (what: string) => `${what} copiado.`,
    copyFailed: "No se pudo copiar. Selecciona el texto y cópialo tú.",
    command: "Comando",
    settings: "Ajustes",
    prompt: "Prompt",
    accessKey: "Clave de acceso",
    testPrompt: "Prompt de prueba",
    connected: "Conectado",
    introDesktop: "Conéctate directamente desde un ordenador que llegue a este palaia.",
    desktopSettingsTab: "Ajustes de escritorio",
    codexCliTab: "Codex CLI",
    title: (app: string) => `Conectar ${app}`,
    chooseWhat: (app: string) => `Elige lo que puede usar ${app}`,
    memory: "Memoria",
    read: "Leer",
    save: "Guardar",
    readMemory: (memory: string) => `Leer ${memory}`,
    saveToMemory: (memory: string) => `Guardar en ${memory}`,
    uncheckSave: "Desmarca Guardar si la app solo debe leer.",
    selectOne: "Elige al menos una memoria.",
    noMemoryYet:
      "Este conjunto de herramientas aún no tiene memoria. La clave funciona en cuanto crees una.",
    everyMemory: "Todas las memorias, leer y guardar.",
    creatingKey: "Creando la clave de acceso…",
    createKey: "Crear clave de acceso",
    managePalaia: (app: string) =>
      `Dejar que ${app} gestione palaia: actualizaciones, ajustes, copias de seguridad, conexiones`,
    managePalaiaHint:
      "Marca esto solo para una app en la que confíes como en ti mismo. Podría cambiar cada " +
      "ajuste e iniciar cada acción que tiene el panel. Puedes quitárselo en «Apps de IA».",
    setUp: "Configurar la conexión",
    pasteInto: (app: string) => `Pegar en ${app}`,
    howToConnect: (app: string) => `Cómo conectar ${app}`,
    copy: "Copiar",
    copySettings: "Copiar ajustes",
    download: (file: string) => `Descargar ${file}`,
    saveWhere: (app: string) => `Guárdalo donde ${app} lee sus ajustes.`,
    copyPrompt: "Copiar prompt",
    keyShownOnce: "Clave de acceso (se muestra una sola vez)",
    keepKeyLocal:
      "Deja la clave en tus ajustes locales. Pega en el chat solo el prompt de prueba.",
    keyInCommand: "Ya está en el comando de arriba. palaia no puede mostrarla otra vez.",
    replaceKey: "Sustituir la clave de acceso",
    revokeAccess: "Revocar el acceso",
    revokeTitle: (app: string) => `¿Revocar el acceso de ${app}?`,
    revokeBody: (app: string) =>
      `${app} deja de leer y de guardar tus memorias de inmediato. Más adelante puedes volver ` +
      "a conectarla con una nueva clave de acceso.",
    replaceTitle: (app: string) => `¿Sustituir la clave de acceso de ${app}?`,
    replaceBody: (app: string) =>
      "palaia crea una clave nueva con los mismos permisos y desactiva la antigua. " +
      `${app} deja de funcionar hasta que pegues el nuevo comando.`,
  },
  fr: {
    toolSet: "Jeu d'outils",
    toolSetOption: (label: string, tools: number) =>
      `${label} · ${tools} ${tools <= 1 ? "outil" : "outils"}`,
    toolSetHint: (app: string) =>
      `Un jeu d'outils limite les mémoires et les outils que voit ${app}. Avec moins ` +
      "d'outils, une IA choisit plus facilement le bon. Tu peux le changer dans Réglages › Avancé.",
    revoked: (app: string) => `${app} ne peut plus utiliser palaia.`,
    more: "Plus d'options",
    waitingFor: (app: string) => `En attente de ${app} …`,
    lastRequest: (ago: string) => `Dernière requête ${ago}`,
    signedInAgo: (ago: string) => `Connecté ${ago}`,
    connectAgainHint: (app: string) =>
      `Tu configures ${app} sur un autre ordinateur, ou à nouveau sur celui-ci ? Reconnecte-le.`,
    connectAgain: "Reconnecter",
    signOut: "Se déconnecter",
    signOutTitle: (app: string) => `Déconnecter ${app} ?`,
    signOutBody: (app: string) =>
      `${app} ne peut plus renouveler sa connexion. Dès que la connexion actuelle expire, par ` +
      "défaut dans les 15 minutes, l'app ne lit plus et n'enregistre plus tes mémoires. Pour " +
      "la reconnecter, colle à nouveau la commande.",
    signedOut: (app: string) => `${app} est déconnecté.`,
    signInIntro: (app: string) =>
      `${app} se connecte avec ton compte palaia, il n'y a donc aucune clé d'accès à copier.`,
    pasteInTerminal: "Colle ceci dans un terminal et appuie sur Entrée",
    signInNext:
      "Ton navigateur s'ouvre : connecte-toi avec ton compte palaia et clique sur Autoriser.",
    letAppSetUp: (app: string) => `Ou laisse ${app} s'en occuper`,
    pasteIntoChat: (app: string) => `Colle-le dans une conversation avec ${app}.`,
    keyInsteadHint:
      "Pas de navigateur sur cet ordinateur, ou la connexion ne marche pas ? Utilise une clé d'accès.",
    useKeyInstead: "Utiliser plutôt une clé d'accès",
    signInInsteadHint: (app: string) =>
      `${app} peut aussi se connecter avec ton compte palaia, sans aucune clé à copier.`,
    useSignInInstead: "Se connecter plutôt avec ton compte",
    createKeyTitle: (app: string) => `Crée une clé d'accès pour ${app}`,
    createKeyHint: "Ensuite, tu colles une commande qui contient déjà la clé.",
    alreadySetUp: (app: string) => `${app} est déjà configuré ? Alors essaie-le`,
    replaceToContinue:
      "Pas encore configuré, ou la clé est perdue ? palaia n'affiche une clé qu'une seule fois, " +
      "alors remplace-la : tu obtiens une nouvelle commande, et l'ancienne clé cesse de " +
      "fonctionner.",
    askIt: (app: string) => `Demande à ${app} : « Que sais-tu de ce projet ? »`,
    openSettings: "Ouvrir les réglages de ChatGPT",
    desktopAdd:
      "Dans Settings › MCP servers, choisis Add server. Saisis palaia comme nom, choisis " +
      "Streamable HTTP et colle cette URL. Si palaia y figure déjà, modifie plutôt son entrée.",
    desktopHeader:
      "Sous Headers, choisis Add header. Saisis Authorization comme nom et colle la valeur " +
      "complète ci-dessous. Laisse Bearer token env var vide.",
    desktopSave: "Choisis Save, puis Restart.",
    desktopAuthenticate:
      "Choisis Save, puis Restart. À côté de palaia, choisis Authenticate et autorise l'accès " +
      "dans ton navigateur. Si tu annules, choisis à nouveau Authenticate.",
    desktopHelp:
      "Pas de connexion ? Vérifie que cet ordinateur peut joindre ce palaia. Si MCP servers " +
      "n'apparaît pas, mets ChatGPT à jour et vérifie tes droits dans l'espace de travail.",
    desktopFile: "Fichier de réglages",
    desktopTestThen: "Envoie ce message de test dans une nouvelle conversation Codex locale.",
    desktopReadOnly: "Tester l'accès en lecture seule",
    desktopReplace:
      "palaia crée une nouvelle clé avec les mêmes droits et désactive l'ancienne. Remplace " +
      "ensuite la valeur Authorization dans ChatGPT par la nouvelle.",
    desktopReplaceToContinue:
      "Pas encore configuré, ou la clé est perdue ? palaia n'affiche une clé qu'une fois, " +
      "alors remplace-la et colle la nouvelle valeur Authorization dans ChatGPT. L'ancienne " +
      "clé cesse de fonctionner.",
    desktopSignOut:
      "ChatGPT ne peut plus renouveler sa connexion. Dès que la connexion actuelle expire, par " +
      "défaut dans les 15 minutes, il ne lit plus et n'enregistre plus tes mémoires. Pour le " +
      "reconnecter, choisis Authenticate à côté de palaia dans ChatGPT.",
    replacedDesktop: "Nouvelle clé d'accès créée. Mets à jour tes réglages locaux.",
    replaced: "Nouvelle clé d'accès créée. Colle la nouvelle commande dans l'app.",
    replacedOldMayWork: (detail: string) =>
      `Nouvelle clé d'accès créée, mais l'ancienne fonctionne peut-être encore. ${detail} ` +
      "Remplace à nouveau la clé d'accès pour la désactiver.",
    copied: (what: string) => `${what} copié.`,
    copyFailed: "Impossible de copier. Sélectionne le texte et copie-le toi-même.",
    command: "Commande",
    settings: "Réglages",
    prompt: "Prompt",
    accessKey: "Clé d'accès",
    testPrompt: "Prompt de test",
    connected: "Connecté",
    introDesktop: "Connecte-toi directement depuis un ordinateur qui peut joindre ce palaia.",
    desktopSettingsTab: "Réglages de bureau",
    codexCliTab: "Codex CLI",
    title: (app: string) => `Connecter ${app}`,
    chooseWhat: (app: string) => `Choisis ce que ${app} peut utiliser`,
    memory: "Mémoire",
    read: "Lire",
    save: "Enregistrer",
    readMemory: (memory: string) => `Lire ${memory}`,
    saveToMemory: (memory: string) => `Enregistrer dans ${memory}`,
    uncheckSave: "Décoche Enregistrer pour un accès en lecture seule.",
    selectOne: "Choisis au moins une mémoire.",
    noMemoryYet:
      "Ce jeu d'outils n'a pas encore de mémoire. La clé fonctionne dès que tu en crées une.",
    everyMemory: "Toutes les mémoires, lecture et enregistrement.",
    creatingKey: "Création de la clé d'accès…",
    createKey: "Créer une clé d'accès",
    managePalaia: (app: string) =>
      `Laisser ${app} gérer palaia : mises à jour, réglages, sauvegardes, connexions`,
    managePalaiaHint:
      "Ne coche ceci que pour une app à laquelle tu fais confiance comme à toi-même. Elle " +
      "pourrait modifier chaque réglage et lancer chaque action du tableau de bord. Tu peux " +
      "le lui retirer dans « Apps d'IA ».",
    setUp: "Configurer la connexion",
    pasteInto: (app: string) => `Coller dans ${app}`,
    howToConnect: (app: string) => `Comment connecter ${app}`,
    copy: "Copier",
    copySettings: "Copier les réglages",
    download: (file: string) => `Télécharger ${file}`,
    saveWhere: (app: string) => `Enregistre-le là où ${app} lit ses réglages.`,
    copyPrompt: "Copier le prompt",
    keyShownOnce: "Clé d'accès (affichée une seule fois)",
    keepKeyLocal:
      "Garde la clé dans tes réglages locaux. Colle uniquement le prompt de test dans la conversation.",
    keyInCommand: "Elle est déjà dans la commande ci-dessus. palaia ne peut pas la réafficher.",
    replaceKey: "Remplacer la clé d'accès",
    revokeAccess: "Révoquer l'accès",
    revokeTitle: (app: string) => `Révoquer l'accès de ${app} ?`,
    revokeBody: (app: string) =>
      `${app} cesse immédiatement de lire et d'enregistrer tes mémoires. Tu pourras le ` +
      "reconnecter plus tard avec une nouvelle clé d'accès.",
    replaceTitle: (app: string) => `Remplacer la clé d'accès de ${app} ?`,
    replaceBody: (app: string) =>
      "palaia crée une nouvelle clé avec les mêmes droits et désactive l'ancienne. " +
      `${app} ne fonctionne plus tant que tu n'as pas collé la nouvelle commande.`,
  },
  it: {
    toolSet: "Set di strumenti",
    toolSetOption: (label: string, tools: number) =>
      `${label} · ${tools} ${tools === 1 ? "strumento" : "strumenti"}`,
    toolSetHint: (app: string) =>
      `Un set di strumenti limita quali memorie e strumenti vede ${app}. Con meno strumenti, ` +
      "un'AI sceglie più facilmente quello giusto. Puoi cambiarlo in Impostazioni › Avanzate.",
    revoked: (app: string) => `${app} non può più usare palaia.`,
    more: "Altre opzioni",
    waitingFor: (app: string) => `In attesa di ${app} …`,
    lastRequest: (ago: string) => `Ultima richiesta ${ago}`,
    signedInAgo: (ago: string) => `Accesso effettuato ${ago}`,
    connectAgainHint: (app: string) =>
      `Configuri ${app} su un altro computer, o di nuovo su questo? Collegalo di nuovo.`,
    connectAgain: "Collega di nuovo",
    signOut: "Esci",
    signOutTitle: (app: string) => `Far uscire ${app}?`,
    signOutBody: (app: string) =>
      `${app} non può più rinnovare il suo accesso. Quando quello attuale scade, per impostazione ` +
      "predefinita entro 15 minuti, non legge più né salva le tue memorie. Per collegarlo di " +
      "nuovo, incolla di nuovo il comando.",
    signedOut: (app: string) => `${app} è uscito.`,
    signInIntro: (app: string) =>
      `${app} accede con il tuo account palaia, quindi non c'è nessuna chiave di accesso da copiare.`,
    pasteInTerminal: "Incolla questo in un terminale e premi Invio",
    signInNext:
      "Si apre il tuo browser: accedi con il tuo account palaia e clicca su Consenti.",
    letAppSetUp: (app: string) => `Oppure lascia che ${app} lo configuri`,
    pasteIntoChat: (app: string) => `Incollalo in una chat con ${app}.`,
    keyInsteadHint:
      "Nessun browser su questo computer, o l'accesso non funziona? Usa una chiave di accesso.",
    useKeyInstead: "Usa invece una chiave di accesso",
    signInInsteadHint: (app: string) =>
      `${app} può accedere anche con il tuo account palaia, senza nessuna chiave da copiare.`,
    useSignInInstead: "Accedi invece con il tuo account",
    createKeyTitle: (app: string) => `Crea una chiave di accesso per ${app}`,
    createKeyHint: "Poi incolli un comando che contiene già la chiave.",
    alreadySetUp: (app: string) => `Hai già configurato ${app}? Allora provalo`,
    replaceToContinue:
      "Non ancora configurato, o la chiave è andata persa? palaia mostra una chiave una sola " +
      "volta, quindi sostituiscila: ottieni un nuovo comando e la vecchia chiave smette di " +
      "funzionare.",
    askIt: (app: string) => `Chiedi a ${app}: «Cosa ricordi di questo progetto?»`,
    openSettings: "Apri le impostazioni di ChatGPT",
    desktopAdd:
      "In Settings › MCP servers scegli Add server. Scrivi palaia come nome, scegli Streamable " +
      "HTTP e incolla questo URL. Se palaia è già presente, modifica invece la sua voce.",
    desktopHeader:
      "In Headers scegli Add header. Scrivi Authorization come nome e incolla il valore " +
      "completo qui sotto. Lascia vuoto Bearer token env var.",
    desktopSave: "Scegli Save e poi Restart.",
    desktopAuthenticate:
      "Scegli Save e poi Restart. Accanto a palaia scegli Authenticate e consenti l'accesso " +
      "nel browser. Se annulli, scegli di nuovo Authenticate.",
    desktopHelp:
      "Non si collega? Verifica che questo computer raggiunga questo palaia. Se manca MCP " +
      "servers, aggiorna ChatGPT e controlla i tuoi permessi nello spazio di lavoro.",
    desktopFile: "File delle impostazioni",
    desktopTestThen: "Invia questo messaggio di prova in una nuova chat locale di Codex.",
    desktopReadOnly: "Prova l'accesso in sola lettura",
    desktopReplace:
      "palaia crea una nuova chiave con gli stessi permessi e disattiva quella vecchia. Poi " +
      "sostituisci il valore di Authorization in ChatGPT con quello nuovo.",
    desktopReplaceToContinue:
      "Non ancora configurato, o la chiave è persa? palaia mostra una chiave una sola volta, " +
      "quindi sostituiscila e incolla il nuovo valore di Authorization in ChatGPT. La vecchia " +
      "chiave smette di funzionare.",
    desktopSignOut:
      "ChatGPT non può più rinnovare il suo accesso. Quando quello attuale scade, per " +
      "impostazione predefinita entro 15 minuti, non legge più né salva le tue memorie. Per " +
      "collegarlo di nuovo, scegli Authenticate accanto a palaia in ChatGPT.",
    replacedDesktop: "Nuova chiave di accesso creata. Aggiorna le tue impostazioni locali.",
    replaced: "Nuova chiave di accesso creata. Incolla il nuovo comando nell'app.",
    replacedOldMayWork: (detail: string) =>
      `Nuova chiave di accesso creata, ma la vecchia potrebbe funzionare ancora. ${detail} ` +
      "Sostituisci di nuovo la chiave di accesso per disattivarla.",
    copied: (what: string) => `${what} copiato.`,
    copyFailed: "Impossibile copiare. Seleziona il testo e copialo tu.",
    command: "Comando",
    settings: "Impostazioni",
    prompt: "Prompt",
    accessKey: "Chiave di accesso",
    testPrompt: "Prompt di prova",
    connected: "Collegato",
    introDesktop: "Collegati direttamente da un computer che raggiunge questo palaia.",
    desktopSettingsTab: "Impostazioni desktop",
    codexCliTab: "Codex CLI",
    title: (app: string) => `Collega ${app}`,
    chooseWhat: (app: string) => `Scegli cosa può usare ${app}`,
    memory: "Memoria",
    read: "Leggi",
    save: "Salva",
    readMemory: (memory: string) => `Leggi ${memory}`,
    saveToMemory: (memory: string) => `Salva in ${memory}`,
    uncheckSave: "Togli la spunta da Salva se l'app deve solo leggere.",
    selectOne: "Scegli almeno una memoria.",
    noMemoryYet:
      "Questo set di strumenti non ha ancora una memoria. La chiave funziona appena ne crei una.",
    everyMemory: "Tutte le memorie, lettura e salvataggio.",
    creatingKey: "Creazione della chiave di accesso…",
    createKey: "Crea chiave di accesso",
    managePalaia: (app: string) =>
      `Lascia che ${app} gestisca palaia: aggiornamenti, impostazioni, backup, collegamenti`,
    managePalaiaHint:
      "Spunta questa opzione solo per un'app di cui ti fidi come di te stesso. Potrebbe " +
      "cambiare ogni impostazione e avviare ogni azione della dashboard. Puoi toglierglielo " +
      "in «App di AI».",
    setUp: "Configura il collegamento",
    pasteInto: (app: string) => `Incolla in ${app}`,
    howToConnect: (app: string) => `Come collegare ${app}`,
    copy: "Copia",
    copySettings: "Copia le impostazioni",
    download: (file: string) => `Scarica ${file}`,
    saveWhere: (app: string) => `Salvalo dove ${app} legge le sue impostazioni.`,
    copyPrompt: "Copia il prompt",
    keyShownOnce: "Chiave di accesso (mostrata una sola volta)",
    keepKeyLocal:
      "Tieni la chiave nelle tue impostazioni locali. Incolla nella chat solo il prompt di prova.",
    keyInCommand: "È già nel comando qui sopra. palaia non può mostrarla di nuovo.",
    replaceKey: "Sostituisci la chiave di accesso",
    revokeAccess: "Revoca l'accesso",
    revokeTitle: (app: string) => `Revocare l'accesso a ${app}?`,
    revokeBody: (app: string) =>
      `${app} smette subito di leggere e salvare le tue memorie. Potrai collegarlo di nuovo ` +
      "più tardi con una nuova chiave di accesso.",
    replaceTitle: (app: string) => `Sostituire la chiave di accesso di ${app}?`,
    replaceBody: (app: string) =>
      "palaia crea una nuova chiave con gli stessi permessi e disattiva la vecchia. " +
      `${app} smette di funzionare finché non incolli il nuovo comando.`,
  },
});
