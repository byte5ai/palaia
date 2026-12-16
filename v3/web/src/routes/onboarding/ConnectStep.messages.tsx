/**
 * The connect step's own texts (ConnectStep.tsx), in every language —
 * see `lib/i18n.ts`. Claude's way to a custom connector is named as
 * Anthropic's help pages name it in each language (support.claude.com
 * articles 11176164 and 11175166, claude.com/docs/connectors/custom/
 * add-unlisted; checked 2026-11-29, pinned by test_install_skill_drift.py).
 * Button and menu names inside ChatGPT and Claude Desktop stay as their
 * English interfaces show them. The panel for
 * apps on the private network and the app list have catalogs of their own:
 * `components/ConnectPanel.messages.ts` and `lib/clients.messages.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const connectStepMessages = defineMessages("connectStep", {
  en: {
    claudeSteps: [
      "On claude.ai or in the Claude desktop app, open Customize → Connectors. Your phone's " +
        "Claude app gets palaia from there.",
      "Click Add, then Add custom connector (or Custom → Web). Name it palaia, paste the " +
        "address and click Continue.",
      "Keep the sign-in settings Claude detected and click Add. If Claude then shows Connect, " +
        "click it, sign in with your palaia account and allow access.",
    ],
    chatgptSteps: [
      "On chatgpt.com (not the phone app), open Plugins, click +, then Add custom MCP server.",
      "Name it palaia, paste this address, choose OAuth and tick I understand and want to continue.",
      "Click Create as a plugin, sign in with your palaia account, allow access, then install it.",
    ],
    title: "Connect your AI app",
    description: "Pick an app to connect first. You can add more later.",
    continue: "Continue",
    skipForNow: "Skip for now",
    appGroup: "AI app",
    needsCloud: "Needs cloud access",
    throughCloud: "Through cloud access",
    downloadTheExtension: "Download the extension",
    onPrivateNetwork: "On your private network",
    connected: "Connected",
    receivedFirst: "palaia received the first request.",
    waiting: "Waiting",
    waitingText: "Waiting for the first request from your AI app…",
    chatgptWeb: "ChatGPT on the web",
    needsCloudText: (app: string) =>
      `${app} connects from the internet, so it needs cloud access. Your dashboard stays on ` +
      "your private network either way.",
    turnOnCloud: "Turn on cloud access",
    opensClaude:
      "Opens Claude with the name and address filled in; check them and click Add. Or add it " +
      "by hand with this address:",
    copy: "Copy",
    copied: "Copied",
    addressCopied: "Address copied.",
    addressCopyFailed: "Couldn't copy. Select the address and copy it yourself.",
    extensionDownload: "Download the palaia extension for Claude Desktop.",
    extensionOpen: "Open the file. Claude Desktop shows palaia's address and a new access key.",
    extensionInstall: "Click Install.",
    extensionOpenSignIn: "Open the file. Claude Desktop shows palaia's address.",
    extensionInstallSignIn:
      "Click Install. The first time Claude Desktop uses palaia, a browser window opens: sign " +
      "in with your palaia account and choose Allow.",
    extensionWhere:
      "For a computer on your private network. For the Claude app on your phone, use cloud " +
      "access with the Claude connector.",
    preparing: "Preparing…",
    downloadExtension: "Download extension",
  },
  de: {
    claudeSteps: [
      "Öffne auf claude.ai oder in der Claude-Desktop-App Anpassen → Connectors. Die " +
        "Claude-App auf deinem Handy übernimmt palaia von dort.",
      "Klick auf Hinzufügen, dann auf Benutzerdefinierten Connector hinzufügen (oder " +
        "Benutzerdefiniert → Web). Nenn ihn palaia, füg die Adresse ein und klick auf Weiter.",
      "Lass die Anmeldeeinstellungen so, wie Claude sie erkannt hat, und klick auf " +
        "Hinzufügen. Zeigt Claude dann Verbinden, klick darauf, melde dich mit deinem " +
        "palaia-Konto an und erlaube den Zugriff.",
    ],
    chatgptSteps: [
      "Öffne auf chatgpt.com (nicht in der Handy-App) Plugins, klick auf + und dann auf Add " +
        "custom MCP server.",
      "Nenn ihn palaia, füg diese Adresse ein, wähl OAuth und setz das Häkchen bei I understand " +
        "and want to continue.",
      "Klick auf Create as a plugin, melde dich mit deinem palaia-Konto an, erlaube den Zugriff " +
        "und installier das Plugin.",
    ],
    title: "Verbinde deine KI-App",
    description: "Wähl die App, die du zuerst verbinden willst. Weitere kannst du später hinzufügen.",
    continue: "Weiter",
    skipForNow: "Erst einmal überspringen",
    appGroup: "KI-App",
    needsCloud: "Braucht den Cloud-Zugang",
    throughCloud: "Über den Cloud-Zugang",
    downloadTheExtension: "Erweiterung herunterladen",
    onPrivateNetwork: "In deinem privaten Netzwerk",
    connected: "Verbunden",
    receivedFirst: "palaia hat die erste Anfrage bekommen.",
    waiting: "Wartet",
    waitingText: "Warte auf die erste Anfrage deiner KI-App…",
    chatgptWeb: "ChatGPT im Browser",
    needsCloudText: (app: string) =>
      `${app} verbindet sich über das Internet und braucht deshalb den Cloud-Zugang. Dein ` +
      "Dashboard bleibt so oder so in deinem privaten Netzwerk.",
    turnOnCloud: "Cloud-Zugang einschalten",
    opensClaude:
      "Öffnet Claude mit Name und Adresse schon eingetragen; prüf beides und klick auf " +
      "Hinzufügen. Oder füg palaia von Hand mit dieser Adresse hinzu:",
    copy: "Kopieren",
    copied: "Kopiert",
    addressCopied: "Adresse kopiert.",
    addressCopyFailed: "Kopieren ging nicht. Markier die Adresse und kopier sie selbst.",
    extensionDownload: "Lade die palaia-Erweiterung für Claude Desktop herunter.",
    extensionOpen:
      "Öffne die Datei. Claude Desktop zeigt palaias Adresse und einen neuen Zugangsschlüssel an.",
    extensionInstall: "Klick auf Install.",
    extensionOpenSignIn: "Öffne die Datei. Claude Desktop zeigt palaias Adresse an.",
    extensionInstallSignIn:
      "Klick auf Install. Wenn Claude Desktop palaia zum ersten Mal nutzt, öffnet sich ein " +
      "Browserfenster: Melde dich mit deinem palaia-Konto an und wähl Erlauben.",
    extensionWhere:
      "Für einen Computer in deinem privaten Netzwerk. Für die Claude-App auf deinem Handy " +
      "nimm den Cloud-Zugang mit dem Claude-Connector.",
    preparing: "Wird vorbereitet…",
    downloadExtension: "Erweiterung herunterladen",
  },
  es: {
    claudeSteps: [
      "En claude.ai o en la app de escritorio de Claude, abre la página de conectores " +
        "(claude.ai/customize/connectors). La app de Claude de tu móvil recibe palaia desde ahí.",
      "Haz clic en Añadir y luego en Añadir conector personalizado (o Personalizado → Web). " +
        "Ponle el nombre palaia, pega la dirección y haz clic en Continuar.",
      "Deja los ajustes de inicio de sesión que detectó Claude y haz clic en Añadir. Si Claude " +
        "muestra entonces Conectar, haz clic, inicia sesión con tu cuenta de palaia y permite " +
        "el acceso.",
    ],
    chatgptSteps: [
      "En chatgpt.com (no en la app del móvil), abre Plugins, haz clic en + y luego en Add " +
        "custom MCP server.",
      "Ponle el nombre palaia, pega esta dirección, elige OAuth y marca I understand and want " +
        "to continue.",
      "Haz clic en Create as a plugin, inicia sesión con tu cuenta de palaia, permite el " +
        "acceso y luego instálalo.",
    ],
    title: "Conecta tu app de IA",
    description: "Elige primero una app para conectar. Puedes añadir más después.",
    continue: "Continuar",
    skipForNow: "Omitir por ahora",
    appGroup: "App de IA",
    needsCloud: "Necesita el acceso en la nube",
    throughCloud: "Con el acceso en la nube",
    downloadTheExtension: "Descargar la extensión",
    onPrivateNetwork: "En tu red privada",
    connected: "Conectado",
    receivedFirst: "palaia recibió la primera solicitud.",
    waiting: "Esperando",
    waitingText: "Esperando la primera solicitud de tu app de IA…",
    chatgptWeb: "ChatGPT en la web",
    needsCloudText: (app: string) =>
      `${app} se conecta desde internet, así que necesita el acceso en la nube. Tu panel se ` +
      "queda en tu red privada en cualquier caso.",
    turnOnCloud: "Activar el acceso en la nube",
    opensClaude:
      "Abre Claude con el nombre y la dirección ya rellenos; compruébalos y haz clic en " +
      "Añadir. O añádelo a mano con esta dirección:",
    copy: "Copiar",
    copied: "Copiado",
    addressCopied: "Dirección copiada.",
    addressCopyFailed: "No se pudo copiar. Selecciona la dirección y cópiala tú.",
    extensionDownload: "Descarga la extensión de palaia para Claude Desktop.",
    extensionOpen:
      "Abre el archivo. Claude Desktop muestra la dirección de palaia y una clave de acceso nueva.",
    extensionInstall: "Haz clic en Install.",
    extensionOpenSignIn: "Abre el archivo. Claude Desktop muestra la dirección de palaia.",
    extensionInstallSignIn:
      "Haz clic en Install. La primera vez que Claude Desktop use palaia, se abre una ventana " +
      "del navegador: inicia sesión con tu cuenta de palaia y elige Permitir.",
    extensionWhere:
      "Para un ordenador de tu red privada. Para la app de Claude del móvil, usa el acceso en " +
      "la nube con el conector de Claude.",
    preparing: "Preparando…",
    downloadExtension: "Descargar la extensión",
  },
  fr: {
    claudeSteps: [
      "Sur claude.ai ou dans l'app de bureau Claude, ouvre la page des connecteurs " +
        "(claude.ai/customize/connectors). L'app Claude de ton téléphone reçoit palaia à " +
        "partir de là.",
      "Clique sur Ajouter, puis sur Ajouter un connecteur personnalisé (ou Personnalisé → " +
        "Web). Nomme-le palaia, colle l'adresse et clique sur Continuer.",
      "Garde les réglages de connexion détectés par Claude et clique sur Ajouter. Si Claude " +
        "affiche ensuite Connecter, clique dessus, connecte-toi avec ton compte palaia et " +
        "autorise l'accès.",
    ],
    chatgptSteps: [
      "Sur chatgpt.com (pas dans l'app du téléphone), ouvre Plugins, clique sur +, puis sur Add " +
        "custom MCP server.",
      "Nomme-le palaia, colle cette adresse, choisis OAuth et coche I understand and want to " +
        "continue.",
      "Clique sur Create as a plugin, connecte-toi avec ton compte palaia, autorise l'accès, " +
        "puis installe-le.",
    ],
    title: "Connecte ton app d'IA",
    description: "Choisis d'abord une app à connecter. Tu pourras en ajouter d'autres plus tard.",
    continue: "Continuer",
    skipForNow: "Passer pour l'instant",
    appGroup: "App d'IA",
    needsCloud: "Nécessite l'accès cloud",
    throughCloud: "Via l'accès cloud",
    downloadTheExtension: "Télécharger l'extension",
    onPrivateNetwork: "Sur ton réseau privé",
    connected: "Connecté",
    receivedFirst: "palaia a reçu la première requête.",
    waiting: "En attente",
    waitingText: "En attente de la première requête de ton app d'IA…",
    chatgptWeb: "ChatGPT sur le web",
    needsCloudText: (app: string) =>
      `${app} se connecte depuis internet, il lui faut donc l'accès cloud. Ton tableau de ` +
      "bord reste de toute façon sur ton réseau privé.",
    turnOnCloud: "Activer l'accès cloud",
    opensClaude:
      "Ouvre Claude avec le nom et l'adresse déjà remplis ; vérifie-les et clique sur Ajouter. " +
      "Ou ajoute-le à la main avec cette adresse :",
    copy: "Copier",
    copied: "Copié",
    addressCopied: "Adresse copiée.",
    addressCopyFailed: "Impossible de copier. Sélectionne l'adresse et copie-la toi-même.",
    extensionDownload: "Télécharge l'extension palaia pour Claude Desktop.",
    extensionOpen:
      "Ouvre le fichier. Claude Desktop affiche l'adresse de palaia et une nouvelle clé d'accès.",
    extensionInstall: "Clique sur Install.",
    extensionOpenSignIn: "Ouvre le fichier. Claude Desktop affiche l'adresse de palaia.",
    extensionInstallSignIn:
      "Clique sur Install. La première fois que Claude Desktop utilise palaia, une fenêtre de " +
      "navigateur s'ouvre : connecte-toi avec ton compte palaia et choisis Autoriser.",
    extensionWhere:
      "Pour un ordinateur de ton réseau privé. Pour l'app Claude de ton téléphone, utilise " +
      "l'accès cloud avec le connecteur Claude.",
    preparing: "Préparation…",
    downloadExtension: "Télécharger l'extension",
  },
  it: {
    claudeSteps: [
      "Su claude.ai o nell'app desktop di Claude, apri la pagina dei connettori " +
        "(claude.ai/customize/connectors). L'app di Claude sul telefono riceve palaia da lì.",
      "Clicca su Aggiungi, poi su Aggiungi connettore personalizzato (oppure Personalizzato → " +
        "Web). Chiamalo palaia, incolla l'indirizzo e clicca su Continua.",
      "Lascia le impostazioni di accesso rilevate da Claude e clicca su Aggiungi. Se Claude " +
        "mostra poi Connetti, cliccaci, accedi con il tuo account palaia e consenti l'accesso.",
    ],
    chatgptSteps: [
      "Su chatgpt.com (non nell'app del telefono), apri Plugins, clicca su +, poi su Add " +
        "custom MCP server.",
      "Chiamalo palaia, incolla questo indirizzo, scegli OAuth e spunta I understand and want " +
        "to continue.",
      "Clicca su Create as a plugin, accedi con il tuo account palaia, consenti l'accesso, " +
        "poi installalo.",
    ],
    title: "Collega la tua app di AI",
    description: "Scegli prima un'app da collegare. Potrai aggiungerne altre più tardi.",
    continue: "Continua",
    skipForNow: "Salta per ora",
    appGroup: "App di AI",
    needsCloud: "Richiede l'accesso cloud",
    throughCloud: "Tramite l'accesso cloud",
    downloadTheExtension: "Scarica l'estensione",
    onPrivateNetwork: "Nella tua rete privata",
    connected: "Collegato",
    receivedFirst: "palaia ha ricevuto la prima richiesta.",
    waiting: "In attesa",
    waitingText: "In attesa della prima richiesta della tua app di AI…",
    chatgptWeb: "ChatGPT sul web",
    needsCloudText: (app: string) =>
      `${app} si collega da internet, quindi ha bisogno dell'accesso cloud. La tua dashboard ` +
      "resta comunque nella tua rete privata.",
    turnOnCloud: "Attiva l'accesso cloud",
    opensClaude:
      "Apre Claude con nome e indirizzo già compilati; controllali e clicca su Aggiungi. " +
      "Oppure aggiungilo a mano con questo indirizzo:",
    copy: "Copia",
    copied: "Copiato",
    addressCopied: "Indirizzo copiato.",
    addressCopyFailed: "Impossibile copiare. Seleziona l'indirizzo e copialo tu.",
    extensionDownload: "Scarica l'estensione di palaia per Claude Desktop.",
    extensionOpen:
      "Apri il file. Claude Desktop mostra l'indirizzo di palaia e una nuova chiave di accesso.",
    extensionInstall: "Clicca su Install.",
    extensionOpenSignIn: "Apri il file. Claude Desktop mostra l'indirizzo di palaia.",
    extensionInstallSignIn:
      "Clicca su Install. La prima volta che Claude Desktop usa palaia, si apre una finestra " +
      "del browser: accedi con il tuo account palaia e scegli Consenti.",
    extensionWhere:
      "Per un computer nella tua rete privata. Per l'app di Claude sul telefono, usa " +
      "l'accesso cloud con il connettore di Claude.",
    preparing: "Preparazione…",
    downloadExtension: "Scarica l'estensione",
  },
});
