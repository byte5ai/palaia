/**
 * The app list's texts that palaia's setup shows (`CLIENT_TEXTS` in
 * `clients.ts`), in English and German — see `i18n.ts`. The English stays in
 * `clients.ts` because the docs site reads the list from there. Menu and
 * button names inside ChatGPT and Codex stay as their English interfaces
 * show them.
 */
import { CHATGPT_PLANS_CHECKED, CLIENT_TEXTS, type ClientTexts } from "./clients";
import { defineMessages } from "./i18n";

export const clientMessages = defineMessages("clients", {
  en: CLIENT_TEXTS,
  de: {
    oneCommand: "ein Befehl · 1 Min.",
    onePaste: "einmal einfügen · 1 Min.",
    aFewMinutes: "ein paar Minuten",
    anyOtherApp: "Eine andere KI-App",
    chatgptDesktopLabel: "ChatGPT Desktop / Codex",
    chatgptDesktopHint:
      "Verbinde ChatGPT auf deinem Computer direkt über dein privates Netzwerk mit palaia.",
    codexDesktopSteps: [
      "Wechsle in der Desktop-App zu Codex. Wähl unter Settings › Configuration User config und " +
        "öffne config.toml.",
      "Füg diese Einstellungen in die Datei ein und speichere sie. Steht palaia dort schon, " +
        "ersetz nur seinen Servereintrag.",
      "Starte die ChatGPT-Desktop-App neu und beginne einen Chat, der diesen Computer nutzen " +
        "darf. Nimm local Work, wenn es das gibt, sonst Codex (auch bei Free und Go).",
    ],
    claudeWhen: "Für Claude im Browser, in Claude Desktop und auf dem Handy.",
    chatgptWhen: "Für ChatGPT im Browser.",
    grokWhen: "Für Grok im Browser, unter iOS und unter Android.",
    claudeDesktopWhen: "Für Claude Desktop ohne Cloud-Zugang.",
    claudeDesktopWhenCloud: "Nur ohne Cloud-Zugang nötig.",
    claudeCodeWhen: "Für Claude Code im Terminal.",
    codexWhen: "Für die ChatGPT-Desktop-App und Codex.",
    geminiWhen: "Für Antigravity und Gemini CLI.",
    lmStudioWhen: "Für lokale Modelle in LM Studio.",
    genericWhen: "Für jede App, die einen Server über seine Adresse hinzufügen kann.",
    toolSetAddress: (path: string) =>
      path === "default"
        ? "„default“ in der Adresse ist palaias Standard-Tool-Set, kein Gedächtnis. Es enthält " +
          "alle deine Gedächtnisse, solange du das nicht unter Settings › Advanced änderst."
        : `„${path}“ in der Adresse ist ein Tool-Set, kein Gedächtnis. Welche Gedächtnisse es ` +
          "enthält, siehst du unter Settings › Advanced.",
    replacesFile: (target: string) =>
      `Das ist eine vollständige ${target}, in der nur palaia steht. Nimm sie nur, wenn diese ` +
      "Datei noch nichts anderes enthält: Dort gespeichert, ersetzt sie alles darin. Sonst füg " +
      "den Eintrag oben in deine vorhandene Datei ein.",
    claudePlanNote:
      "Mit jedem Tarif (auch Free) kannst du palaia als benutzerdefinierten Connector " +
      "hinzufügen.",
    chatgptPlanNote:
      "Damit ChatGPT im Browser Notizen speichern kann, brauchst du einen Business-, " +
      "Enterprise- oder Edu-Workspace; dort muss vielleicht ein Admin palaia hinzufügen oder " +
      "es dir erlauben. Mit Pro kann ChatGPT nur nachschlagen; Plus, Go und Free nennt OpenAI " +
      `nicht (OpenAI-Hilfe, Stand ${CHATGPT_PLANS_CHECKED}).`,
    grokPlanNote: "Verbinde Grok im Browser, unter iOS oder Android, sobald der Cloud-Zugang an ist.",
    readCheck: "Such in meinem palaia-Gedächtnis nach einer Notiz namens Palaia connection check.",
    writeCheck:
      'Speichere in palaia eine Testnotiz mit einem eindeutigen Titel, der mit "Palaia ' +
      'connection check" beginnt, und einem kurzen, eindeutigen Satz. Lies die gespeicherte ' +
      "Notiz aus palaia und nenn mir diesen Satz.",
    saveCheck:
      'Speichere in palaia eine Testnotiz mit dem Titel "Palaia connection check" und sag mir, ' +
      "was palaia zurückgegeben hat.",
    connectPrompt: (address: string, header: string) =>
      `Bitte verbinde dich als MCP-Server mit meinem palaia-Hub:\n${address}\n` +
      `Schick bei jeder Anfrage den Header "${header}" mit.\n` +
      "Ruf danach zum Test etwas aus palaia ab und sag mir, was du gefunden hast.",
    claudeCodeTerminal:
      "Zeilen wie „No MCP server named palaia“ sind in Ordnung. Kein Terminal offen? Im " +
      "Code-Tab der Claude-App öffnest du mit „Terminal“ (Ctrl+`) eins. Dort steht „command " +
      "not found: claude“? Dann installier zuerst Claude Code fürs Terminal: " +
      "code.claude.com/docs/en/setup",
    codexTokenEnv:
      "Die export-Zeile setzt den Schlüssel nur in diesem Terminal, und Codex liest ihn bei " +
      "jedem Start. Trag die Zeile auch in die Startdatei deiner Shell ein (zum Beispiel " +
      "~/.zshrc oder ~/.bashrc), sonst verliert Codex die Verbindung im nächsten Terminal.",
    claudeCodeEarlierFolder:
      "palaia schon einmal nur für einen Ordner zu Claude Code hinzugefügt? Füg das einmal auch " +
      "in diesem Ordner ein, sonst nutzt Claude Code dort weiter die alte Einrichtung.",
    claudeCodeKeyPrompt: (commands: string) =>
      "Bitte verbinde Claude Code für alle meine Ordner mit meinem palaia-Gedächtnis. Führ " +
      "diese Befehle nacheinander in einem Terminal aus (die Meldung „No MCP server named " +
      `palaia“ ist in Ordnung):\n${commands}\n` +
      "Sag mir danach, ob beim letzten Befehl Connected steht.",
    claudeCodeSignInPrompt: (commands: string) =>
      "Bitte verbinde Claude Code für alle meine Ordner mit meinem palaia-Gedächtnis. Führ " +
      "diese Befehle nacheinander in einem Terminal aus (die Meldung „No MCP server named " +
      `palaia“ ist in Ordnung):\n${commands}\n` +
      "Sag mir danach, dass ich eine neue Sitzung starten, /mcp eingeben, palaia und dann " +
      "Authenticate wählen und mich im Browser mit meinem palaia-Konto anmelden soll.",
  },
});

/**
 * One of the app list's English texts — an entry's name, estimate, plan
 * note or desktop steps, as `clients.ts` has it — in the language of
 * `texts`. A text the catalog does not hold (an app's own name, such as
 * "Codex") is returned as it is.
 */
export function clientText<T extends string | readonly string[]>(english: T, texts: ClientTexts): T {
  for (const key of Object.keys(CLIENT_TEXTS) as (keyof ClientTexts)[]) {
    if (CLIENT_TEXTS[key] === english) return texts[key] as T;
  }
  return english;
}
