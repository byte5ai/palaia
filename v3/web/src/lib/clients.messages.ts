/**
 * The app list's texts that palaia's setup shows (`CLIENT_TEXTS` in
 * `clients.ts`), in every language — see `i18n.ts`. The English stays in
 * `clients.ts` because the docs site reads the list from there. Menu and
 * button names inside ChatGPT and Codex stay as their English interfaces
 * show them, and so do the names of palaia's own Settings pages (as in the
 * other catalogs, until those pages are translated).
 */
import { CHATGPT_PLANS_CHECKED, CLIENT_TEXTS, type ClientTexts, translateClientText } from "./clients";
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
          "alle deine Gedächtnisse, solange du das nicht unter Einstellungen › Erweitert änderst."
        : `„${path}“ in der Adresse ist ein Tool-Set, kein Gedächtnis. Welche Gedächtnisse es ` +
          "enthält, siehst du unter Einstellungen › Erweitert.",
    replacesFile: (target: string) =>
      `Das ist eine vollständige ${target}, in der nur palaia steht. Nimm sie nur, wenn diese ` +
      "Datei noch nichts anderes enthält: Dort gespeichert, ersetzt sie alles darin. Sonst füg " +
      "den Eintrag oben in deine vorhandene Datei ein.",
    claudeDesktopSubtitle:
      "Die Claude-App auf einem Computer in deinem privaten Netzwerk — ein Download der Erweiterung mit einem Klick",
    claudeSubtitle:
      "Die Claude-App auf Mac, Windows und dem Handy sowie claude.ai — ein benutzerdefinierter Connector",
    chatgptSubtitle:
      "ChatGPT im Web verbindet sich über die Cloud-Adresse deines eigenen Hubs.",
    grokSubtitle: "Eigene (Bring-your-own-)MCP-Connectors — Web, iOS und Android",
    reasonCloudOff: (name: string) =>
      `${name} verbindet sich aus dem Internet, braucht also Cloud-Zugang. Schalte ihn in der ` +
      "Einrichtung oder unter Einstellungen › Zugang & Anmeldung ein; dein Dashboard bleibt in deinem " +
      "privaten Netzwerk.",
    reasonSignInOff: (name: string, planNote: string) =>
      `${name} meldet sich mit deinem Konto bei palaia an, also muss die Anmeldung von palaia ` +
      "an sein. Falls sie noch nicht an ist, schalte den Cloud-Zugang unter Einstellungen › Zugang & Anmeldung " +
      `fertig ein. ${planNote}`,
    addCustomConnector: (name: string) =>
      `Füg in ${name} einen benutzerdefinierten Connector mit dieser Adresse hinzu.`,
    claudeByHand:
      "Öffne in Claude im Web oder in der Desktop-App Customize → Connectors, klick auf Add, " +
      "dann auf Add custom connector (oder Custom → Web) und füg diese Adresse hinzu.",
    connectorNote: (byHand: string) =>
      `${byHand} Wenn danach gefragt wird, melde dich mit deinem palaia-Konto an und erlaube den Zugriff.`,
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
    geminiSnippetWhere:
      "Füg den Eintrag `palaia` in `~/.gemini/settings.json` ein, in den Abschnitt " +
      "`mcpServers` (leg diesen Abschnitt an, wenn die Datei noch keinen hat), und starte " +
      "Gemini CLI dann neu.",
    lmStudioSnippetWhere:
      "Öffne in LM Studio `mcp.json` (Program › mcp.json) und füg den Eintrag `palaia` in den " +
      "Abschnitt `mcpServers` ein.",
    genericSnippetWhere:
      "Trag dort, wo deine App einen Server über seine Adresse hinzufügt, die erste Zeile als " +
      "Adresse ein und die zweite als Header, den sie bei jeder Anfrage mitschickt.",
    claudeCodeTelegram:
      "Eine laufende Claude-Code-Sitzung kann auch Nachrichten aus einem Telegram-Chat " +
      "bekommen und dort antworten: Leite den Chat an **Eine Claude-Code-Sitzung** weiter und " +
      "starte Claude Code mit dem Plugin `palaia-channel`. Die Schritte stehen unter " +
      "[Telegram](/telegram/#talk-to-a-claude-code-session).\n\nIn einer Organisation mit einem " +
      "Team- oder Enterprise-Tarif von claude.ai oder in einer Console-Organisation mit " +
      "verwalteten Einstellungen kann ein Admin das Plugin für alle erlauben, statt des " +
      "Entwickler-Schalters: Er trägt es in den verwalteten Einstellungen von Claude Code " +
      "unter `allowedChannelPlugins` ein, mit eingeschaltetem `channelsEnabled`. Diese Liste " +
      "ersetzt die von Anthropic, also lass die offiziellen Channel-Plugins darauf, die deine " +
      "Mitglieder nutzen.\n\n```json\n{\n  \"channelsEnabled\": true,\n  \"allowedChannelPlugins\": [\n  " +
      "  { \"marketplace\": \"palaia\", \"plugin\": \"palaia-channel\" }\n  ]\n}\n```\n\nDie Mitglieder " +
      "starten es dann mit `claude --channels plugin:palaia-channel@palaia` ([Claude Code " +
      "channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).",
  },
  es: {
    oneCommand: "un comando · 1 min",
    onePaste: "un pegado · 1 min",
    aFewMinutes: "un par de minutos",
    anyOtherApp: "Cualquier otra app de IA",
    chatgptDesktopLabel: "ChatGPT de escritorio / Codex",
    chatgptDesktopHint:
      "En tu ordenador, conecta ChatGPT directamente con palaia a través de tu red privada.",
    codexDesktopSteps: [
      "En la app de escritorio, cambia a Codex. En Settings › Configuration, elige User config y " +
        "abre config.toml.",
      "Pega estos ajustes en ese archivo y guárdalo. Si palaia ya aparece ahí, sustituye solo su " +
        "entrada de servidor.",
      "Reinicia la app de escritorio de ChatGPT y empieza un chat que pueda usar este ordenador. " +
        "Usa local Work si está disponible o elige Codex (también con Free y Go).",
    ],
    claudeWhen: "Para Claude en la web, en Claude Desktop y en el móvil.",
    chatgptWhen: "Para ChatGPT en el navegador.",
    grokWhen: "Para Grok en la web, en iOS y en Android.",
    claudeDesktopWhen: "Para Claude Desktop sin acceso a la nube.",
    claudeDesktopWhenCloud: "Solo hace falta sin acceso a la nube.",
    claudeCodeWhen: "Para Claude Code en el terminal.",
    codexWhen: "Para la app de escritorio de ChatGPT y Codex.",
    geminiWhen: "Para Antigravity y Gemini CLI.",
    lmStudioWhen: "Para modelos locales en LM Studio.",
    genericWhen: "Para cualquier app que pueda añadir un servidor por su dirección.",
    toolSetAddress: (path: string) =>
      path === "default"
        ? "«default» en la dirección es el perfil de herramientas predeterminado de palaia, no " +
          "una memoria. Incluye todas tus memorias, a menos que lo cambies en Ajustes › Avanzado."
        : `«${path}» en la dirección es un perfil de herramientas, no una memoria. En Ajustes › ` +
          "Avanzado ves qué memorias incluye.",
    replacesFile: (target: string) =>
      `Este es un ${target} completo con solo palaia dentro. Úsalo únicamente si ese archivo aún ` +
      "no contiene nada más: guardado ahí, sustituye todo lo que tenga. Si no, añade la entrada " +
      "de arriba al archivo que ya tienes.",
    claudeDesktopSubtitle:
      "La app de Claude en un ordenador de tu red privada — una extensión que se descarga con un clic",
    claudeSubtitle:
      "La app de Claude en Mac, Windows y móvil, y claude.ai — un conector personalizado",
    chatgptSubtitle:
      "ChatGPT en la web se conecta a través de la dirección en la nube de tu propio hub.",
    grokSubtitle: "Conectores MCP personalizados (bring-your-own) — web, iOS y Android",
    reasonCloudOff: (name: string) =>
      `${name} se conecta desde internet, así que necesita acceso a la nube. Actívalo en la ` +
      "configuración inicial o en Ajustes › Acceso e inicio de sesión; tu panel sigue en tu red privada.",
    reasonSignInOff: (name: string, planNote: string) =>
      `${name} inicia sesión en palaia con tu cuenta, así que el inicio de sesión de palaia debe ` +
      "estar activado. Si aún no lo está, termina de activar el acceso a la nube en Ajustes › " +
      `Acceso e inicio de sesión. ${planNote}`,
    addCustomConnector: (name: string) =>
      `En ${name}, añade un conector personalizado con esta dirección.`,
    claudeByHand:
      "En Claude en la web o en la app de escritorio, abre Customize → Connectors, haz clic en " +
      "Add, luego en Add custom connector (o Custom → Web) y añade esta dirección.",
    connectorNote: (byHand: string) =>
      `${byHand} Cuando te lo pida, inicia sesión con tu cuenta de palaia y permite el acceso.`,
    claudePlanNote:
      "Con cualquier plan (también Free) puedes añadir palaia como conector personalizado.",
    chatgptPlanNote:
      "Para guardar notas en la conexión web necesitas un espacio de trabajo de ChatGPT Business, " +
      "Enterprise o Edu, donde quizá un administrador tenga que añadir palaia o permitírtelo. Con " +
      "Pro, ChatGPT solo puede consultar; OpenAI no menciona Plus, Go ni Free " +
      `(centro de ayuda de OpenAI, comprobado el ${CHATGPT_PLANS_CHECKED}).`,
    grokPlanNote: "Conéctate desde la web, iOS o Android cuando el acceso a la nube esté activado.",
    readCheck: "Busca en mi memoria de palaia una nota llamada Palaia connection check.",
    writeCheck:
      'Guarda en palaia una nota de prueba con un título único que empiece por "Palaia connection ' +
      'check" y una frase corta y única. Lee la nota guardada desde palaia y repíteme esa frase.',
    saveCheck:
      'Guarda en palaia una nota de prueba titulada "Palaia connection check" y dime qué ' +
      "devolvió palaia.",
    connectPrompt: (address: string, header: string) =>
      `Conéctate como servidor MCP a mi hub de palaia:\n${address}\n` +
      `Envía el encabezado "${header}" en cada petición.\n` +
      "Después haz una consulta de prueba y cuéntame qué encontraste.",
    claudeCodeTerminal:
      "Las líneas que dicen «No MCP server named palaia» no son un problema. ¿No tienes un " +
      "terminal abierto? En la pestaña Code de la app de Claude, elige Terminal (Ctrl+`). ¿Dice " +
      "«command not found: claude»? Entonces instala primero Claude Code para el terminal: " +
      "code.claude.com/docs/en/setup",
    codexTokenEnv:
      "La línea export define la clave solo en este terminal, y Codex la lee cada vez que " +
      "arranca. Añade esa línea también al archivo de inicio de tu shell (por ejemplo ~/.zshrc o " +
      "~/.bashrc), o Codex perderá la conexión en el próximo terminal.",
    claudeCodeEarlierFolder:
      "¿Ya añadiste palaia a Claude Code antes, solo para una carpeta? Pega esto una vez también " +
      "en esa carpeta, o Claude Code seguirá usando allí la configuración antigua.",
    claudeCodeKeyPrompt: (commands: string) =>
      "Conecta Claude Code con mi memoria de palaia para todas mis carpetas. Ejecuta estos " +
      "comandos en un terminal, uno tras otro (un mensaje «No MCP server named palaia» no es " +
      `un problema):\n${commands}\n` +
      "Después dime si el último dice Connected.",
    claudeCodeSignInPrompt: (commands: string) =>
      "Conecta Claude Code con mi memoria de palaia para todas mis carpetas. Ejecuta estos " +
      "comandos en un terminal, uno tras otro (un mensaje «No MCP server named palaia» no es " +
      `un problema):\n${commands}\n` +
      "Después dime que inicie una sesión nueva, escriba /mcp, elija palaia, elija Authenticate " +
      "e inicie sesión con mi cuenta de palaia en el navegador.",
    geminiSnippetWhere:
      "Añade la entrada `palaia` a `~/.gemini/settings.json`, dentro de su sección " +
      "`mcpServers` (añade esa sección si el archivo no la tiene), y luego vuelve a iniciar " +
      "Gemini CLI.",
    lmStudioSnippetWhere:
      "En LM Studio, abre `mcp.json` (Program › mcp.json) y añade la entrada `palaia` dentro " +
      "de su sección `mcpServers`.",
    genericSnippetWhere:
      "Donde tu app añade un servidor por su dirección, pon la primera línea como dirección y " +
      "la segunda como una cabecera que envía con cada solicitud.",
    claudeCodeTelegram:
      "Una sesión de Claude Code en marcha también puede recibir mensajes de un chat de " +
      "Telegram y responder allí: dirige el chat a **Una sesión de Claude Code** y arranca " +
      "Claude Code con el plugin `palaia-channel`. " +
      "[Telegram](/telegram/#talk-to-a-claude-code-session) tiene los pasos.\n\nEn una " +
      "organización con un plan Team o Enterprise de claude.ai, o en una organización de " +
      "Console con ajustes gestionados, un administrador puede permitir el plugin para todos " +
      "en lugar de usar la opción de desarrollo: añádelo a `allowedChannelPlugins` en los " +
      "ajustes gestionados de Claude Code, con `channelsEnabled` activado. Esa lista sustituye " +
      "a la de Anthropic, así que mantén en ella los plugins de canal oficiales que usen tus " +
      "miembros.\n\n```json\n{\n  \"channelsEnabled\": true,\n  \"allowedChannelPlugins\": [\n    { " +
      "\"marketplace\": \"palaia\", \"plugin\": \"palaia-channel\" }\n  ]\n}\n```\n\nDespués, los miembros " +
      "lo arrancan con `claude --channels plugin:palaia-channel@palaia` ([Claude Code " +
      "channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).",
  },
  fr: {
    oneCommand: "une commande · 1 min",
    onePaste: "un collage · 1 min",
    aFewMinutes: "quelques minutes",
    anyOtherApp: "Une autre app d'IA",
    chatgptDesktopLabel: "ChatGPT desktop / Codex",
    chatgptDesktopHint:
      "Sur ton ordinateur, connecte ChatGPT directement à palaia via ton réseau privé.",
    codexDesktopSteps: [
      "Dans l'app de bureau, passe à Codex. Dans Settings › Configuration, choisis User config " +
        "et ouvre config.toml.",
      "Colle ces réglages dans ce fichier et enregistre-le. Si palaia y figure déjà, remplace " +
        "seulement son entrée de serveur.",
      "Redémarre l'app de bureau ChatGPT et lance une conversation qui peut utiliser cet " +
        "ordinateur. Prends local Work si disponible, sinon Codex (aussi avec Free et Go).",
    ],
    claudeWhen: "Pour Claude sur le web, dans Claude Desktop et sur ton téléphone.",
    chatgptWhen: "Pour ChatGPT dans le navigateur.",
    grokWhen: "Pour Grok sur le web, sur iOS et sur Android.",
    claudeDesktopWhen: "Pour Claude Desktop sans accès cloud.",
    claudeDesktopWhenCloud: "Nécessaire seulement sans accès cloud.",
    claudeCodeWhen: "Pour Claude Code dans le terminal.",
    codexWhen: "Pour l'app de bureau ChatGPT et Codex.",
    geminiWhen: "Pour Antigravity et Gemini CLI.",
    lmStudioWhen: "Pour les modèles locaux dans LM Studio.",
    genericWhen: "Pour toute app qui peut ajouter un serveur par son adresse.",
    toolSetAddress: (path: string) =>
      path === "default"
        ? "« default » dans l'adresse est le profil d'outils par défaut de palaia, pas une " +
          "mémoire. Il inclut toutes tes mémoires, sauf si tu changes cela dans Réglages › Avancé."
        : `« ${path} » dans l'adresse est un profil d'outils, pas une mémoire. Réglages › Avancé ` +
          "montre quelles mémoires il inclut.",
    replacesFile: (target: string) =>
      `Ceci est un ${target} complet qui ne contient que palaia. Ne l'utilise que si ce fichier ` +
      "ne contient encore rien d'autre : enregistré là, il remplace tout ce qui s'y trouve. " +
      "Sinon, ajoute l'entrée ci-dessus au fichier que tu as déjà.",
    claudeDesktopSubtitle:
      "L'app Claude sur un ordinateur de ton réseau privé — une extension à télécharger en un clic",
    claudeSubtitle:
      "L'app Claude sur Mac, Windows et téléphone, et claude.ai — un connecteur personnalisé",
    chatgptSubtitle:
      "ChatGPT sur le web se connecte via l'adresse cloud de ton propre hub.",
    grokSubtitle: "Connecteurs MCP personnalisés (bring-your-own) — web, iOS et Android",
    reasonCloudOff: (name: string) =>
      `${name} se connecte depuis Internet, il faut donc l'accès cloud. Active-le dans la ` +
      "configuration ou dans Réglages › Accès et connexion ; ton tableau de bord reste sur ton " +
      "réseau privé.",
    reasonSignInOff: (name: string, planNote: string) =>
      `${name} se connecte à palaia avec ton compte, donc la connexion de palaia doit être ` +
      "activée. Si elle ne l'est pas encore, termine l'activation de l'accès cloud dans " +
      `Réglages › Accès et connexion. ${planNote}`,
    addCustomConnector: (name: string) =>
      `Dans ${name}, ajoute un connecteur personnalisé avec cette adresse.`,
    claudeByHand:
      "Dans Claude sur le web ou dans l'app de bureau, ouvre Customize → Connectors, clique sur " +
      "Add, puis sur Add custom connector (ou Custom → Web), et ajoute cette adresse.",
    connectorNote: (byHand: string) =>
      `${byHand} Quand il te le demande, connecte-toi avec ton compte palaia et autorise l'accès.`,
    claudePlanNote:
      "Tous les forfaits (Free compris) peuvent ajouter palaia comme connecteur personnalisé.",
    chatgptPlanNote:
      "Pour enregistrer des notes via la connexion web, il faut un espace de travail ChatGPT " +
      "Business, Enterprise ou Edu, où un admin doit peut-être ajouter palaia ou te le permettre. " +
      "Avec Pro, ChatGPT peut seulement consulter ; OpenAI ne mentionne pas Plus, Go ni Free " +
      `(centre d'aide OpenAI, vérifié le ${CHATGPT_PLANS_CHECKED}).`,
    grokPlanNote: "Connecte-toi depuis le web, iOS ou Android dès que l'accès cloud est activé.",
    readCheck: "Cherche dans ma mémoire palaia une note appelée Palaia connection check.",
    writeCheck:
      'Enregistre dans palaia une note de test avec un titre unique commençant par "Palaia ' +
      'connection check" et une courte phrase unique. Relis la note enregistrée depuis palaia ' +
      "et cite-moi cette phrase.",
    saveCheck:
      'Enregistre dans palaia une note de test intitulée "Palaia connection check" et dis-moi ' +
      "ce que palaia a renvoyé.",
    connectPrompt: (address: string, header: string) =>
      `Connecte-toi comme serveur MCP à mon hub palaia :\n${address}\n` +
      `Envoie l'en-tête "${header}" avec chaque requête.\n` +
      "Fais ensuite une recherche de test et dis-moi ce que tu as trouvé.",
    claudeCodeTerminal:
      "Les lignes « No MCP server named palaia » sont normales. Pas de terminal ouvert ? Dans " +
      "l'onglet Code de l'app Claude, choisis Terminal (Ctrl+`). Il affiche « command not found: " +
      "claude » ? Installe d'abord Claude Code pour le terminal : code.claude.com/docs/en/setup",
    codexTokenEnv:
      "La ligne export ne définit la clé que dans ce terminal, et Codex la lit à chaque " +
      "démarrage. Ajoute aussi cette ligne au fichier de démarrage de ton shell (par exemple " +
      "~/.zshrc ou ~/.bashrc), sinon Codex perd la connexion dans le terminal suivant.",
    claudeCodeEarlierFolder:
      "Tu as déjà ajouté palaia à Claude Code, pour un seul dossier ? Colle ceci une fois aussi " +
      "dans ce dossier, sinon Claude Code y garde l'ancienne configuration.",
    claudeCodeKeyPrompt: (commands: string) =>
      "Connecte Claude Code à ma mémoire palaia pour tous mes dossiers. Exécute ces commandes " +
      "dans un terminal, l'une après l'autre (un message « No MCP server named palaia » est " +
      `normal) :\n${commands}\n` +
      "Dis-moi ensuite si la dernière affiche Connected.",
    claudeCodeSignInPrompt: (commands: string) =>
      "Connecte Claude Code à ma mémoire palaia pour tous mes dossiers. Exécute ces commandes " +
      "dans un terminal, l'une après l'autre (un message « No MCP server named palaia » est " +
      `normal) :\n${commands}\n` +
      "Dis-moi ensuite de démarrer une nouvelle session, de taper /mcp, de choisir palaia, de " +
      "choisir Authenticate et de me connecter avec mon compte palaia dans le navigateur.",
    geminiSnippetWhere:
      "Ajoute l'entrée `palaia` dans `~/.gemini/settings.json`, à l'intérieur de sa section " +
      "`mcpServers` (ajoute cette section si le fichier n'en a pas), puis redémarre Gemini CLI.",
    lmStudioSnippetWhere:
      "Dans LM Studio, ouvre `mcp.json` (Program › mcp.json) et ajoute l'entrée `palaia` à " +
      "l'intérieur de sa section `mcpServers`.",
    genericSnippetWhere:
      "Là où ton app ajoute un serveur par son adresse, saisis la première ligne comme adresse " +
      "et la deuxième comme en-tête qu'elle envoie avec chaque requête.",
    claudeCodeTelegram:
      "Une session Claude Code en cours peut aussi recevoir les messages d'un chat Telegram et " +
      "y répondre : dirige le chat vers **Une session Claude Code** et démarre Claude Code " +
      "avec le plugin `palaia-channel`. [Telegram](/telegram/#talk-to-a-claude-code-session) " +
      "donne les étapes.\n\nDans une organisation avec un forfait claude.ai Team ou Enterprise, " +
      "ou une organisation Console avec des réglages gérés, un admin peut autoriser le plugin " +
      "pour tout le monde au lieu du flag de développement : ajoute-le à " +
      "`allowedChannelPlugins` dans les réglages gérés de Claude Code, avec `channelsEnabled` " +
      "activé. Cette liste remplace celle d'Anthropic, garde-y donc les plugins de canal " +
      "officiels qu'utilisent tes membres.\n\n```json\n{\n  \"channelsEnabled\": true,\n  " +
      "\"allowedChannelPlugins\": [\n    { \"marketplace\": \"palaia\", \"plugin\": \"palaia-channel\" }\n " +
      " ]\n}\n```\n\nLes membres le démarrent ensuite avec `claude --channels " +
      "plugin:palaia-channel@palaia` ([Claude Code " +
      "channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).",
  },
  it: {
    oneCommand: "un comando · 1 min",
    onePaste: "un incolla · 1 min",
    aFewMinutes: "un paio di minuti",
    anyOtherApp: "Un'altra app di AI",
    chatgptDesktopLabel: "ChatGPT desktop / Codex",
    chatgptDesktopHint:
      "Sul tuo computer, collega ChatGPT direttamente a palaia attraverso la tua rete privata.",
    codexDesktopSteps: [
      "Nell'app desktop passa a Codex. In Settings › Configuration scegli User config e apri " +
        "config.toml.",
      "Incolla queste impostazioni in quel file e salvalo. Se palaia c'è già, sostituisci solo " +
        "la sua voce del server.",
      "Riavvia l'app desktop di ChatGPT e avvia una chat che può usare questo computer. Usa " +
        "local Work, se disponibile, altrimenti Codex (anche con Free e Go).",
    ],
    claudeWhen: "Per Claude sul web, in Claude Desktop e sul telefono.",
    chatgptWhen: "Per ChatGPT nel browser.",
    grokWhen: "Per Grok sul web, su iOS e su Android.",
    claudeDesktopWhen: "Per Claude Desktop senza accesso al cloud.",
    claudeDesktopWhenCloud: "Serve solo senza accesso al cloud.",
    claudeCodeWhen: "Per Claude Code nel terminale.",
    codexWhen: "Per l'app desktop di ChatGPT e Codex.",
    geminiWhen: "Per Antigravity e Gemini CLI.",
    lmStudioWhen: "Per i modelli locali in LM Studio.",
    genericWhen: "Per qualsiasi app che può aggiungere un server tramite il suo indirizzo.",
    toolSetAddress: (path: string) =>
      path === "default"
        ? "«default» nell'indirizzo è il profilo di strumenti predefinito di palaia, non una " +
          "memoria. Include tutte le tue memorie, a meno che tu non lo cambi in Impostazioni › Avanzate."
        : `«${path}» nell'indirizzo è un profilo di strumenti, non una memoria. In Impostazioni › ` +
          "Avanzate vedi quali memorie include.",
    replacesFile: (target: string) =>
      `Questo è un ${target} completo con dentro solo palaia. Usalo solo se quel file non ` +
      "contiene ancora nient'altro: salvato lì, sostituisce tutto ciò che c'è. Altrimenti " +
      "aggiungi la voce qui sopra al file che hai già.",
    claudeDesktopSubtitle:
      "L'app di Claude su un computer della tua rete privata — un'estensione da scaricare con un clic",
    claudeSubtitle:
      "L'app di Claude su Mac, Windows e telefono, e claude.ai — un connettore personalizzato",
    chatgptSubtitle:
      "ChatGPT sul web si collega tramite l'indirizzo cloud del tuo hub.",
    grokSubtitle: "Connettori MCP personalizzati (bring-your-own) — web, iOS e Android",
    reasonCloudOff: (name: string) =>
      `${name} si collega da internet, quindi serve l'accesso al cloud. Attivalo nella ` +
      "configurazione o in Impostazioni › Accesso e login; la tua dashboard resta nella tua rete privata.",
    reasonSignInOff: (name: string, planNote: string) =>
      `${name} accede a palaia con il tuo account, quindi l'accesso di palaia deve essere ` +
      "attivo. Se non lo è ancora, finisci di attivare l'accesso al cloud in Impostazioni › Accesso e login. " +
      `${planNote}`,
    addCustomConnector: (name: string) =>
      `In ${name}, aggiungi un connettore personalizzato con questo indirizzo.`,
    claudeByHand:
      "In Claude sul web o nell'app desktop, apri Customize → Connectors, clicca su Add, poi su " +
      "Add custom connector (o Custom → Web) e aggiungi questo indirizzo.",
    connectorNote: (byHand: string) =>
      `${byHand} Quando te lo chiede, accedi con il tuo account palaia e consenti l'accesso.`,
    claudePlanNote:
      "Ogni piano (anche Free) può aggiungere palaia come connettore personalizzato.",
    chatgptPlanNote:
      "Per salvare note con la connessione web serve uno spazio di lavoro ChatGPT Business, " +
      "Enterprise o Edu, dove forse un admin deve aggiungere palaia o consentirtelo. Con Pro " +
      "ChatGPT può solo consultare; OpenAI non cita Plus, Go né Free " +
      `(centro assistenza OpenAI, verificato il ${CHATGPT_PLANS_CHECKED}).`,
    grokPlanNote: "Collegati dal web, da iOS o da Android quando l'accesso al cloud è attivo.",
    readCheck: "Cerca nella mia memoria palaia una nota chiamata Palaia connection check.",
    writeCheck:
      'Salva in palaia una nota di prova con un titolo univoco che inizia con "Palaia ' +
      'connection check" e una breve frase univoca. Leggi la nota salvata da palaia e ripetimi ' +
      "quella frase.",
    saveCheck:
      'Salva in palaia una nota di prova intitolata "Palaia connection check" e dimmi cosa ha ' +
      "restituito palaia.",
    connectPrompt: (address: string, header: string) =>
      `Collegati come server MCP al mio hub palaia:\n${address}\n` +
      `Invia l'header "${header}" con ogni richiesta.\n` +
      "Poi fai una ricerca di prova e dimmi cosa hai trovato.",
    claudeCodeTerminal:
      "Le righe che dicono «No MCP server named palaia» vanno bene. Nessun terminale aperto? " +
      "Nella scheda Code dell'app di Claude scegli Terminal (Ctrl+`). Dice «command not found: " +
      "claude»? Allora installa prima Claude Code per il terminale: code.claude.com/docs/en/setup",
    codexTokenEnv:
      "La riga export imposta la chiave solo in questo terminale, e Codex la legge a ogni " +
      "avvio. Aggiungi quella riga anche al file di avvio della tua shell (ad esempio ~/.zshrc o " +
      "~/.bashrc), altrimenti Codex perde la connessione nel prossimo terminale.",
    claudeCodeEarlierFolder:
      "Hai già aggiunto palaia a Claude Code, solo per una cartella? Incolla questo una volta " +
      "anche in quella cartella, altrimenti Claude Code lì continua a usare la vecchia " +
      "configurazione.",
    claudeCodeKeyPrompt: (commands: string) =>
      "Collega Claude Code alla mia memoria palaia per tutte le mie cartelle. Esegui questi " +
      "comandi in un terminale, uno dopo l'altro (un messaggio «No MCP server named palaia» va " +
      `bene):\n${commands}\n` +
      "Poi dimmi se l'ultimo dice Connected.",
    claudeCodeSignInPrompt: (commands: string) =>
      "Collega Claude Code alla mia memoria palaia per tutte le mie cartelle. Esegui questi " +
      "comandi in un terminale, uno dopo l'altro (un messaggio «No MCP server named palaia» va " +
      `bene):\n${commands}\n` +
      "Poi dimmi di avviare una nuova sessione, digitare /mcp, scegliere palaia, scegliere " +
      "Authenticate e accedere con il mio account palaia nel browser.",
    geminiSnippetWhere:
      "Aggiungi la voce `palaia` a `~/.gemini/settings.json`, dentro la sua sezione " +
      "`mcpServers` (aggiungi quella sezione se il file non ce l'ha), poi riavvia Gemini CLI.",
    lmStudioSnippetWhere:
      "In LM Studio apri `mcp.json` (Program › mcp.json) e aggiungi la voce `palaia` dentro la " +
      "sua sezione `mcpServers`.",
    genericSnippetWhere:
      "Dove la tua app aggiunge un server tramite il suo indirizzo, inserisci la prima riga " +
      "come indirizzo e la seconda come header che invia con ogni richiesta.",
    claudeCodeTelegram:
      "Una sessione di Claude Code in esecuzione può anche ricevere messaggi da una chat di " +
      "Telegram e rispondere lì: indirizza la chat a **Una sessione di Claude Code** e avvia " +
      "Claude Code con il plugin `palaia-channel`. In " +
      "[Telegram](/telegram/#talk-to-a-claude-code-session) trovi i passaggi.\n\nIn " +
      "un'organizzazione con un piano claude.ai Team o Enterprise, o in un'organizzazione " +
      "Console con impostazioni gestite, un admin può consentire il plugin per tutti invece " +
      "del flag di sviluppo: aggiungilo a `allowedChannelPlugins` nelle impostazioni gestite " +
      "di Claude Code, con `channelsEnabled` attivo. Quell'elenco sostituisce quello di " +
      "Anthropic, quindi tienici anche i plugin di canale ufficiali che usano i tuoi " +
      "membri.\n\n```json\n{\n  \"channelsEnabled\": true,\n  \"allowedChannelPlugins\": [\n    { " +
      "\"marketplace\": \"palaia\", \"plugin\": \"palaia-channel\" }\n  ]\n}\n```\n\nPoi i membri lo " +
      "avviano con `claude --channels plugin:palaia-channel@palaia` ([Claude Code " +
      "channels](https://code.claude.com/docs/en/channels#restrict-which-channel-plugins-can-run)).",
  },
});

/**
 * One of the app list's English texts — an entry's name, estimate, plan
 * note or desktop steps, as `clients.ts` has it — in the language of
 * `texts`. A text the catalog does not hold (an app's own name, such as
 * "Codex") is returned as it is.
 */
export function clientText<T extends string | readonly string[]>(english: T, texts: ClientTexts): T {
  return translateClientText(english, texts);
}
