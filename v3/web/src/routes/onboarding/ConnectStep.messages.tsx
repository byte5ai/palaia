/**
 * The connect step's own texts (ConnectStep.tsx), in English and German —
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
      "Browserfenster: Melde dich mit deinem palaia-Konto an und wähl Allow.",
    extensionWhere:
      "Für einen Computer in deinem privaten Netzwerk. Für die Claude-App auf deinem Handy " +
      "nimm den Cloud-Zugang mit dem Claude-Connector.",
    preparing: "Wird vorbereitet…",
    downloadExtension: "Erweiterung herunterladen",
  },
});
