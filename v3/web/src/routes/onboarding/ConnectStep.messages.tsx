/**
 * The connect step's own texts (ConnectStep.tsx), in English and German —
 * see `lib/i18n.ts`. Button and menu names inside ChatGPT, Claude and
 * Claude Desktop stay as their English interfaces show them; the panel for
 * apps on the private network (`components/ConnectPanel.tsx`) and the app
 * list (`lib/clients.ts`) have catalogs of their own once they adopt this.
 */
import { defineMessages } from "../../lib/i18n";

export const connectStepMessages = defineMessages("connectStep", {
  en: {
    claudeSteps: [
      "In the Claude app or on claude.ai, open Settings → Connectors.",
      "Choose Add custom connector, name it palaia and paste the address.",
      "Click Connect, sign in with your palaia account and allow access.",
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
    extensionWhere:
      "For a computer on your private network. For the Claude app on your phone, use cloud " +
      "access with the Claude connector.",
    preparing: "Preparing…",
    downloadExtension: "Download extension",
  },
  de: {
    claudeSteps: [
      "Öffne in der Claude-App oder auf claude.ai Settings → Connectors.",
      "Wähl Add custom connector, nenn ihn palaia und füg die Adresse ein.",
      "Klick auf Connect, melde dich mit deinem palaia-Konto an und erlaube den Zugriff.",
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
      "Öffnet Claude mit Name und Adresse schon eingetragen; prüf beides und klick auf Add. " +
      "Oder füg palaia von Hand mit dieser Adresse hinzu:",
    copy: "Kopieren",
    copied: "Kopiert",
    addressCopied: "Adresse kopiert.",
    addressCopyFailed: "Kopieren ging nicht. Markier die Adresse und kopier sie selbst.",
    extensionDownload: "Lade die palaia-Erweiterung für Claude Desktop herunter.",
    extensionOpen:
      "Öffne die Datei. Claude Desktop zeigt palaias Adresse und einen neuen Zugangsschlüssel an.",
    extensionInstall: "Klick auf Install.",
    extensionWhere:
      "Für einen Computer in deinem privaten Netzwerk. Für die Claude-App auf deinem Handy " +
      "nimm den Cloud-Zugang mit dem Claude-Connector.",
    preparing: "Wird vorbereitet…",
    downloadExtension: "Erweiterung herunterladen",
  },
});
