/**
 * Settings › Telegram (`Telegram.tsx`) — see `lib/i18n.ts`. What the hub
 * sends (a refused save's `detail`, a bot's last error, a delivery's reason,
 * the setup warnings) stays as it comes. Bot tokens, `config.yaml`, key
 * names and the like stay literal.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../lib/i18n";

export const telegramMessages = defineMessages("telegram", {
  en: {
    // Shared
    cancel: "Cancel",
    edit: "Edit",
    remove: "Remove",
    saving: "Saving…",
    save: "Save",
    everyChat: "every chat",
    keepIt: "Keep it",

    // Bot state
    stateDisabled: "Disabled",
    stateDisabledTitle: "Switched off; its rules are kept.",
    stateTokenMissing: "Token missing",
    stateTokenMissingTitle: "palaia holds no bot token for this bot yet.",
    stateFailing: "Failing",
    stateFailingTitle: (n: number) =>
      `${n} failed ${n === 1 ? "attempt" : "attempts"} in a row — palaia keeps retrying.`,
    stateCheckFailedTitle: "The last connection check failed.",
    stateConnected: "Connected",
    stateConnectedTitle: "Telegram answered this bot recently.",
    stateNotChecked: "Not checked yet",
    stateNotCheckedTitle: "Nothing has reached Telegram for this bot since palaia started.",
    receiveWebhook: "Telegram delivers this bot's messages to palaia's public address.",
    receivePolling: "palaia asks Telegram for this bot's messages, so it works behind a firewall.",

    // Destinations
    destNowhere: "nowhere",
    destMessenger: (to: string) => `Messenger → ${to}`,
    destInbox: (vault: string) => `To file in ${vault}`,
    destEvent: "Event for automations",
    destEventTitle: "Sent to palaia's event stream, text included — automations can react to it.",

    // Bot editor
    removeBotConfirm: "Yes, remove the bot",
    savedWithToken:
      "Saved, and the token stored. Check the connection to confirm Telegram accepts it.",
    savedWithSecret:
      "Saved, and the delivery secret stored. Check the connection to confirm Telegram accepts it.",
    savedWithBoth:
      "Saved, and the token and delivery secret stored. Check the connection to confirm Telegram accepts it.",
    savedPlain: "Saved. palaia uses it now.",
    botNameLabel: "Name",
    botNamePlaceholder: "support",
    botNameHint:
      "Lowercase letters, digits, - or _. Rules use it to pick this bot. Can't be changed later.",
    botNameTaken: "A bot with this name already exists.",
    displayNameLabel: "Display name",
    displayNameHint: "Only shown here.",
    transportLabel: "How messages reach palaia",
    transportPollingHint:
      "palaia asks Telegram for new messages. Works behind a firewall and in Private mode.",
    transportWebhookHint:
      "Telegram delivers each message to palaia's public address. Needs Cloud or Public mode.",
    transportPollingOption: "palaia fetches them",
    transportWebhookOption: "Telegram sends them",
    switchedOn: "Switched on",
    switchedOnConsequence: "Switched off, the bot receives and sends nothing; its rules are kept.",
    tokenLabel: "Bot token",
    tokenStoredPlaceholder: "Stored — type a new one to replace it",
    tokenHint: (secretName: string | null, stored: boolean) =>
      `From @BotFather. palaia stores it encrypted${
        secretName ? ` as ${secretName}` : ""
      }, never in config.yaml.${stored ? " Leave empty to keep the stored one." : ""}`,
    deliverySecretLabel: "Delivery secret",
    deliverySecretHint:
      "A random value Telegram sends with every message, so palaia can tell it apart from anyone else. Use the same value as secret_token when you point the bot at palaia (setWebhook).",
    addBotSubmit: "Add bot",

    // Bot row
    botRemoved: (label: string) => `${label} removed.`,
    lastReceived: (age: string) => `Last message received ${age}`,
    noneReceived: "No message received since palaia started",
    editToStoreToken: "Edit the bot to store its token, then check the connection.",
    storeTokenOnServer: "Store this bot's token on the server, then check again.",
    cantReceiveYet:
      "Can't receive yet: the delivery secret Telegram sends with each message isn't stored in palaia.",
    checkedAt: (age: string, username: string | null) =>
      `Checked ${age}${username ? ` — Telegram knows it as @${username}` : ""}`,
    checking: "Checking…",
    checkConnection: "Check connection",

    // Routes
    typeInform: "For information",
    typeRequest: "A request",
    typeQuestion: "A question",
    typeHandoff: "A handoff",
    typeBroadcast: "A broadcast",
    urgencyLow: "Low",
    urgencyNormal: "Normal",
    urgencyHigh: "High",
    ruleSaved: "Rule saved — the next message follows it.",
    botField: "Bot",
    chatField: "Chat",
    chatHint:
      "A numeric chat id (e.g. -1001234567890), a public @name, or * for every chat this bot hears from that no other rule claims.",
    whereGo: "Where its messages go",
    kindMessenger: "An agent's inbox",
    kindInbox: "A memory, to file",
    kindEvent: "An event for automations",
    kindAgent: "A palaia agent",
    agentsField: "Agents",
    agentsHint:
      "The palaia agent this chat talks to (see Agents). Several, separated by commas: a message then names one with @name. The agent answers in this chat.",
    destAgent: (names: string) => `palaia agent ${names}`,
    kindTarget: "An agent target",
    targetField: "Agent target",
    chooseTarget: "Choose an agent target…",
    noTargetsYet: "There are no agent targets yet. Add one under Automations › Agent targets first.",
    targetCallsField: "Most calls per hour",
    targetCallsHint: "A safety limit against cost and loops. Further messages are not handed over.",
    targetReplies: "Its answer comes back to this chat.",
    targetNoReply:
      "It cannot answer here by itself; it can answer with palaia's Telegram tools if palaia is connected to it.",
    destTarget: (name: string) => `agent target ${name}`,
    toField: "To",
    toHintMessenger: "The agent's handle, or * for everyone — relayed as you, the owner.",
    toHintNoMessenger: "palaia runs without its messenger here, so this rule can't deliver.",
    typeField: "Type",
    priorityField: "Priority",
    memoryField: "Memory",
    memoryHint: "The message lands in the memory as a note to file.",
    noMemoryYet: "There is no memory yet. Create one first.",
    labelField: "Label",
    labelHint:
      "Tells this rule's events apart, so an automation can react to just these. The event carries the message text.",
    saveRule: "Save rule",
    tableCaption: "Where each bot's messages go",
    colBot: "Bot",
    colChat: "Chat",
    colGoesTo: "Goes to",
    removeRuleConfirm: "Yes, remove the rule",
    ruleRemoved: "Rule removed.",

    // Grants
    grantSaved: "Saved. The tool set's next message follows it.",
    toolSetNamed: (profile: string): ReactNode => (
      <>
        Tool set <span className="t-mono">{profile}</span>
      </>
    ),
    toolSetField: "Tool set",
    toolSetNoTelegram:
      "This tool set doesn't include the Telegram tools yet. Switch them on in Settings › Advanced, or it has nothing to send with.",
    toolSetHint: "AI apps on this tool set can send only where this says.",
    loadingShort: "Loading…",
    everyToolSetCan: "Every tool set can already send.",
    throughEveryBot: "Through every bot",
    throughEveryBotConsequence: "Including bots added later.",
    noBotChosen: "No bot chosen: this tool set can send nothing.",
    toTheseChats: "To these chats",
    toTheseChatsHint:
      "* for every chat, or chat ids and @names separated by commas. Leave empty for none.",
    listEveryBot: "every bot",
    listNoBot: "no bot",
    listNoChat: "no chat",
    throughTo: (bots: string, chats: string) => `Through ${bots}, to ${chats}`,
    stopSendingConfirm: "Yes, stop it sending",
    grantRemoved: (profile: string) => `${profile} can no longer send.`,

    // Recent messages
    chatType: (type: string) => `Chat type: ${type}`,
    characters: (n: number) => `${n} ${n === 1 ? "character" : "characters"}`,
    deliveredTo: (destination: ReactNode): ReactNode => <>Delivered to {destination}</>,
    notDelivered: (detail: string) => `Not delivered — ${detail}`,
    noRuleMatched: (editable: boolean) =>
      `No rule matched. A rule for any of these chats would catch the next one${
        editable ? " — pick one to write it:" : ":"
      }`,
    createRuleFor: (chat: string) => `Create a rule for ${chat}`,

    // Screen
    pageDescription: "Let AI apps read and send Telegram messages through your bots.",
    backToSettings: "Settings",
    setupGuide: "Setup guide",
    loadErrorTitle: "Couldn't load your Telegram setup",
    warningsTitle: "palaia can't serve everything this setup asks for",
    readOnlyTitle: "Changes are made in config.yaml on the server",
    readOnlyText:
      "This palaia runs without a config.yaml it can write, so the lists below only show what it runs.",
    botsTitle: "Bots",
    addABot: "Add a bot",
    loadingBots: "Loading your bots…",
    noBotsYet: "No bots yet.",
    noBotsCreate: "Create one with @BotFather in Telegram, then add it here.",
    noBotsConfig: "Add one under telegram.bots in config.yaml and restart palaia.",
    rulesTitle: "Where messages go",
    rulesDescription:
      "A rule sends a bot's messages from a chat to a memory, an agent, an automation or a Claude Code session.",
    addARule: "Add a rule",
    loadingRules: "Loading the rules…",
    noRules: "No rules",
    noRulesEditable:
      "Incoming messages are dropped. Add a rule, or write one from a message under Recent messages.",
    noRulesReadOnly:
      "Incoming messages are dropped. Rules are set under telegram.routes in config.yaml.",
    messagesDropped: "Messages dropped",
    whoTitle: "Who can send",
    whoDescription:
      "Choose which tool sets may send messages. None can by default; the curator never can.",
    letToolSetSend: "Let a tool set send",
    loadingWho: "Loading who can send…",
    noToolSetSends: "No tool set can send yet. Messages still arrive.",
    recentTitle: "Recent messages",
    recentDescription: "Newest first. Updates by itself.",
    loadingRecent: "Loading recent messages…",
    noRecent: "No messages yet. Send one to a bot to see where it goes.",
    whatStores: "What palaia stores",
    whatStoresText:
      "Which chat a message came from and where it went — never what it said. The list of recent messages starts over when palaia restarts.",
  },
  de: {
    cancel: "Abbrechen",
    edit: "Bearbeiten",
    remove: "Entfernen",
    saving: "Wird gespeichert …",
    save: "Speichern",
    everyChat: "jeder Chat",
    keepIt: "Behalten",

    stateDisabled: "Ausgeschaltet",
    stateDisabledTitle: "Ausgeschaltet; die Regeln bleiben erhalten.",
    stateTokenMissing: "Token fehlt",
    stateTokenMissingTitle: "palaia hat für diesen Bot noch keinen Bot-Token.",
    stateFailing: "Fehlerhaft",
    stateFailingTitle: (n: number) =>
      `${n} ${n === 1 ? "Versuch" : "Versuche"} in Folge fehlgeschlagen — palaia versucht es weiter.`,
    stateCheckFailedTitle: "Die letzte Verbindungsprüfung ist fehlgeschlagen.",
    stateConnected: "Verbunden",
    stateConnectedTitle: "Telegram hat diesen Bot kürzlich beantwortet.",
    stateNotChecked: "Noch nicht geprüft",
    stateNotCheckedTitle: "Seit dem Start von palaia hat für diesen Bot nichts Telegram erreicht.",
    receiveWebhook:
      "Telegram liefert die Nachrichten dieses Bots an die öffentliche Adresse von palaia.",
    receivePolling:
      "palaia holt die Nachrichten dieses Bots bei Telegram ab und funktioniert deshalb hinter einer Firewall.",

    destNowhere: "nirgendwohin",
    destMessenger: (to: string) => `Messenger → ${to}`,
    destInbox: (vault: string) => `Zum Ablegen in ${vault}`,
    destEvent: "Ereignis für Automationen",
    destEventTitle:
      "Geht an den Ereignisstrom von palaia, samt Text — Automationen können darauf reagieren.",

    removeBotConfirm: "Ja, Bot entfernen",
    savedWithToken:
      "Gespeichert, und der Token ist abgelegt. Prüfe die Verbindung, um zu sehen, ob Telegram ihn akzeptiert.",
    savedWithSecret:
      "Gespeichert, und das Zustellgeheimnis ist abgelegt. Prüfe die Verbindung, um zu sehen, ob Telegram es akzeptiert.",
    savedWithBoth:
      "Gespeichert, und Token und Zustellgeheimnis sind abgelegt. Prüfe die Verbindung, um zu sehen, ob Telegram sie akzeptiert.",
    savedPlain: "Gespeichert. palaia nutzt es jetzt.",
    botNameLabel: "Name",
    botNamePlaceholder: "support",
    botNameHint:
      "Kleinbuchstaben, Ziffern, - oder _. Regeln wählen den Bot über diesen Namen aus. Lässt sich später nicht ändern.",
    botNameTaken: "Einen Bot mit diesem Namen gibt es schon.",
    displayNameLabel: "Anzeigename",
    displayNameHint: "Wird nur hier angezeigt.",
    transportLabel: "Wie Nachrichten zu palaia kommen",
    transportPollingHint:
      "palaia fragt Telegram nach neuen Nachrichten. Funktioniert hinter einer Firewall und im Modus Private.",
    transportWebhookHint:
      "Telegram liefert jede Nachricht an die öffentliche Adresse von palaia. Braucht den Modus Cloud oder Public.",
    transportPollingOption: "palaia holt sie ab",
    transportWebhookOption: "Telegram schickt sie",
    switchedOn: "Eingeschaltet",
    switchedOnConsequence:
      "Ausgeschaltet empfängt und sendet der Bot nichts; seine Regeln bleiben erhalten.",
    tokenLabel: "Bot-Token",
    tokenStoredPlaceholder: "Gespeichert — gib einen neuen ein, um ihn zu ersetzen",
    tokenHint: (secretName: string | null, stored: boolean) =>
      `Von @BotFather. palaia speichert ihn verschlüsselt${
        secretName ? ` als ${secretName}` : ""
      }, nie in config.yaml.${stored ? " Lass das Feld leer, um den gespeicherten zu behalten." : ""}`,
    deliverySecretLabel: "Zustellgeheimnis",
    deliverySecretHint:
      "Ein Zufallswert, den Telegram mit jeder Nachricht mitschickt, damit palaia sie von anderen unterscheiden kann. Nimm denselben Wert wie bei secret_token, wenn du den Bot auf palaia ausrichtest (setWebhook).",
    addBotSubmit: "Bot hinzufügen",

    botRemoved: (label: string) => `${label} entfernt.`,
    lastReceived: (age: string) => `Letzte Nachricht empfangen ${age}`,
    noneReceived: "Seit dem Start von palaia keine Nachricht empfangen",
    editToStoreToken:
      "Bearbeite den Bot, um seinen Token abzulegen, und prüfe dann die Verbindung.",
    storeTokenOnServer: "Lege den Token dieses Bots auf dem Server ab und prüfe dann noch einmal.",
    cantReceiveYet:
      "Kann noch nicht empfangen: Das Zustellgeheimnis, das Telegram mit jeder Nachricht schickt, ist in palaia nicht abgelegt.",
    checkedAt: (age: string, username: string | null) =>
      `Geprüft ${age}${username ? ` — Telegram kennt ihn als @${username}` : ""}`,
    checking: "Wird geprüft …",
    checkConnection: "Verbindung prüfen",

    typeInform: "Zur Information",
    typeRequest: "Eine Bitte",
    typeQuestion: "Eine Frage",
    typeHandoff: "Eine Übergabe",
    typeBroadcast: "Eine Rundmeldung",
    urgencyLow: "Niedrig",
    urgencyNormal: "Normal",
    urgencyHigh: "Hoch",
    ruleSaved: "Regel gespeichert — die nächste Nachricht folgt ihr.",
    botField: "Bot",
    chatField: "Chat",
    chatHint:
      "Eine numerische Chat-ID (z. B. -1001234567890), ein öffentlicher @Name oder * für jeden Chat, von dem dieser Bot hört und den keine andere Regel beansprucht.",
    whereGo: "Wohin seine Nachrichten gehen",
    kindMessenger: "Der Posteingang eines Agenten",
    kindInbox: "Ein Gedächtnis, zum Ablegen",
    kindEvent: "Ein Ereignis für Automationen",
    kindAgent: "Ein palaia Agent",
    agentsField: "Agenten",
    agentsHint:
      "Der palaia Agent, mit dem dieser Chat spricht (siehe Agenten). Mehrere, durch Kommas getrennt: eine Nachricht nennt dann einen mit @name. Der Agent antwortet in diesem Chat.",
    destAgent: (names: string) => `palaia Agent ${names}`,
    kindTarget: "Ein Agenten-Ziel",
    targetField: "Agenten-Ziel",
    chooseTarget: "Agenten-Ziel wählen …",
    noTargetsYet: "Es gibt noch keine Agenten-Ziele. Leg zuerst eins unter Automationen › Agenten-Ziele an.",
    targetCallsField: "Höchstens Aufrufe pro Stunde",
    targetCallsHint: "Eine Sicherung gegen Kosten und Endlosschleifen. Weitere Nachrichten werden nicht übergeben.",
    targetReplies: "Seine Antwort kommt in diesen Chat zurück.",
    targetNoReply:
      "Es kann hier nicht von selbst antworten; es kann mit den Telegram-Werkzeugen von palaia antworten, wenn palaia mit ihm verbunden ist.",
    destTarget: (name: string) => `Agenten-Ziel ${name}`,
    toField: "An",
    toHintMessenger:
      "Der Name des Agenten oder * für alle — weitergeleitet in deinem Namen, als Eigentümer.",
    toHintNoMessenger:
      "palaia läuft hier ohne seinen Messenger, deshalb kann diese Regel nicht zustellen.",
    typeField: "Art",
    priorityField: "Priorität",
    memoryField: "Gedächtnis",
    memoryHint: "Die Nachricht landet im Gedächtnis als Notiz zum Ablegen.",
    noMemoryYet: "Es gibt noch kein Gedächtnis. Leg zuerst eins an.",
    labelField: "Bezeichnung",
    labelHint:
      "Unterscheidet die Ereignisse dieser Regel, damit eine Automation nur auf diese reagieren kann. Das Ereignis enthält den Nachrichtentext.",
    saveRule: "Regel speichern",
    tableCaption: "Wohin die Nachrichten der einzelnen Bots gehen",
    colBot: "Bot",
    colChat: "Chat",
    colGoesTo: "Geht an",
    removeRuleConfirm: "Ja, Regel entfernen",
    ruleRemoved: "Regel entfernt.",

    grantSaved: "Gespeichert. Die nächste Nachricht des Tool-Sets folgt dem.",
    toolSetNamed: (profile: string): ReactNode => (
      <>
        Tool-Set <span className="t-mono">{profile}</span>
      </>
    ),
    toolSetField: "Tool-Set",
    toolSetNoTelegram:
      "Dieses Tool-Set enthält die Telegram-Tools noch nicht. Schalte sie unter Einstellungen › Erweitert ein, sonst hat es nichts zum Senden.",
    toolSetHint: "KI-Apps mit diesem Tool-Set können nur dorthin senden, wo es hier steht.",
    loadingShort: "Lädt …",
    everyToolSetCan: "Jedes Tool-Set kann schon senden.",
    throughEveryBot: "Über jeden Bot",
    throughEveryBotConsequence: "Auch über später hinzugefügte Bots.",
    noBotChosen: "Kein Bot gewählt: Dieses Tool-Set kann nichts senden.",
    toTheseChats: "An diese Chats",
    toTheseChatsHint:
      "* für jeden Chat, oder Chat-IDs und @Namen, durch Kommas getrennt. Leer lassen für keinen.",
    listEveryBot: "jeden Bot",
    listNoBot: "keinen Bot",
    listNoChat: "keinen Chat",
    throughTo: (bots: string, chats: string) => `Über ${bots}, an ${chats}`,
    stopSendingConfirm: "Ja, Senden beenden",
    grantRemoved: (profile: string) => `${profile} kann nicht mehr senden.`,

    chatType: (type: string) => `Chat-Typ: ${type}`,
    characters: (n: number) => `${n} Zeichen`,
    deliveredTo: (destination: ReactNode): ReactNode => <>Zugestellt an {destination}</>,
    notDelivered: (detail: string) => `Nicht zugestellt — ${detail}`,
    noRuleMatched: (editable: boolean) =>
      `Keine Regel hat gepasst. Eine Regel für einen dieser Chats würde die nächste Nachricht abfangen${
        editable ? " — wähle einen, um sie zu schreiben:" : ":"
      }`,
    createRuleFor: (chat: string) => `Regel für ${chat} anlegen`,

    pageDescription: "Lass KI-Apps über deine Bots Telegram-Nachrichten lesen und senden.",
    backToSettings: "Einstellungen",
    setupGuide: "Einrichtungsanleitung",
    loadErrorTitle: "Deine Telegram-Einrichtung konnte nicht geladen werden",
    warningsTitle: "palaia kann nicht alles umsetzen, was diese Einrichtung verlangt",
    readOnlyTitle: "Änderungen machst du in config.yaml auf dem Server",
    readOnlyText:
      "Dieses palaia läuft ohne eine config.yaml, die es beschreiben kann; die Listen unten zeigen deshalb nur, was gerade läuft.",
    botsTitle: "Bots",
    addABot: "Bot hinzufügen",
    loadingBots: "Deine Bots werden geladen …",
    noBotsYet: "Noch keine Bots.",
    noBotsCreate: "Leg in Telegram mit @BotFather einen an und füge ihn dann hier hinzu.",
    noBotsConfig: "Trag einen unter telegram.bots in config.yaml ein und starte palaia neu.",
    rulesTitle: "Wohin Nachrichten gehen",
    rulesDescription:
      "Eine Regel schickt die Nachrichten eines Bots aus einem Chat an ein Gedächtnis, einen Agenten, eine Automation oder eine Claude-Code-Sitzung.",
    addARule: "Regel hinzufügen",
    loadingRules: "Die Regeln werden geladen …",
    noRules: "Keine Regeln",
    noRulesEditable:
      "Eingehende Nachrichten werden verworfen. Füge eine Regel hinzu oder schreibe eine aus einer Nachricht unter „Letzte Nachrichten“.",
    noRulesReadOnly:
      "Eingehende Nachrichten werden verworfen. Regeln stehen unter telegram.routes in config.yaml.",
    messagesDropped: "Nachrichten verworfen",
    whoTitle: "Wer senden darf",
    whoDescription:
      "Wähle, welche Tool-Sets Nachrichten senden dürfen. Standardmäßig keins; der Kurator nie.",
    letToolSetSend: "Ein Tool-Set senden lassen",
    loadingWho: "Wer senden darf, wird geladen …",
    noToolSetSends: "Noch kann kein Tool-Set senden. Nachrichten kommen trotzdem an.",
    recentTitle: "Letzte Nachrichten",
    recentDescription: "Neueste zuerst. Aktualisiert sich von selbst.",
    loadingRecent: "Letzte Nachrichten werden geladen …",
    noRecent: "Noch keine Nachrichten. Schick einem Bot eine, um zu sehen, wohin sie geht.",
    whatStores: "Was palaia speichert",
    whatStoresText:
      "Aus welchem Chat eine Nachricht kam und wohin sie ging — nie, was darin stand. Die Liste der letzten Nachrichten beginnt neu, wenn palaia neu startet.",
  },
  es: {
    cancel: "Cancelar",
    edit: "Editar",
    remove: "Quitar",
    saving: "Guardando…",
    save: "Guardar",
    everyChat: "todos los chats",
    keepIt: "Conservarlo",

    stateDisabled: "Desactivado",
    stateDisabledTitle: "Desactivado; sus reglas se conservan.",
    stateTokenMissing: "Falta el token",
    stateTokenMissingTitle: "palaia aún no tiene un token para este bot.",
    stateFailing: "Con errores",
    stateFailingTitle: (n: number) =>
      `${n} ${n === 1 ? "intento fallido" : "intentos fallidos"} seguidos — palaia sigue reintentando.`,
    stateCheckFailedTitle: "La última comprobación de la conexión falló.",
    stateConnected: "Conectado",
    stateConnectedTitle: "Telegram respondió a este bot hace poco.",
    stateNotChecked: "Sin comprobar",
    stateNotCheckedTitle: "Desde que arrancó palaia, nada ha llegado a Telegram para este bot.",
    receiveWebhook: "Telegram entrega los mensajes de este bot a la dirección pública de palaia.",
    receivePolling:
      "palaia pide a Telegram los mensajes de este bot, así que funciona detrás de un cortafuegos.",

    destNowhere: "a ninguna parte",
    destMessenger: (to: string) => `Messenger → ${to}`,
    destInbox: (vault: string) => `Para archivar en ${vault}`,
    destEvent: "Evento para automatizaciones",
    destEventTitle:
      "Se envía al flujo de eventos de palaia, con el texto incluido — las automatizaciones pueden reaccionar a él.",

    removeBotConfirm: "Sí, quitar el bot",
    savedWithToken:
      "Guardado, y el token almacenado. Comprueba la conexión para confirmar que Telegram lo acepta.",
    savedWithSecret:
      "Guardado, y el secreto de entrega almacenado. Comprueba la conexión para confirmar que Telegram lo acepta.",
    savedWithBoth:
      "Guardado, y el token y el secreto de entrega almacenados. Comprueba la conexión para confirmar que Telegram los acepta.",
    savedPlain: "Guardado. palaia ya lo usa.",
    botNameLabel: "Nombre",
    botNamePlaceholder: "support",
    botNameHint:
      "Letras minúsculas, dígitos, - o _. Las reglas lo usan para elegir este bot. No se puede cambiar después.",
    botNameTaken: "Ya existe un bot con este nombre.",
    displayNameLabel: "Nombre visible",
    displayNameHint: "Solo se muestra aquí.",
    transportLabel: "Cómo llegan los mensajes a palaia",
    transportPollingHint:
      "palaia pide a Telegram los mensajes nuevos. Funciona detrás de un cortafuegos y en modo Private.",
    transportWebhookHint:
      "Telegram entrega cada mensaje a la dirección pública de palaia. Necesita el modo Cloud o Public.",
    transportPollingOption: "palaia los recoge",
    transportWebhookOption: "Telegram los envía",
    switchedOn: "Activado",
    switchedOnConsequence: "Desactivado, el bot no recibe ni envía nada; sus reglas se conservan.",
    tokenLabel: "Token del bot",
    tokenStoredPlaceholder: "Guardado — escribe uno nuevo para reemplazarlo",
    tokenHint: (secretName: string | null, stored: boolean) =>
      `De @BotFather. palaia lo guarda cifrado${
        secretName ? ` como ${secretName}` : ""
      }, nunca en config.yaml.${stored ? " Déjalo vacío para conservar el guardado." : ""}`,
    deliverySecretLabel: "Secreto de entrega",
    deliverySecretHint:
      "Un valor aleatorio que Telegram envía con cada mensaje para que palaia lo distinga de cualquier otro. Usa el mismo valor que secret_token cuando apuntes el bot a palaia (setWebhook).",
    addBotSubmit: "Añadir bot",

    botRemoved: (label: string) => `${label} quitado.`,
    lastReceived: (age: string) => `Último mensaje recibido ${age}`,
    noneReceived: "Ningún mensaje recibido desde que arrancó palaia",
    editToStoreToken: "Edita el bot para guardar su token y luego comprueba la conexión.",
    storeTokenOnServer: "Guarda el token de este bot en el servidor y vuelve a comprobar.",
    cantReceiveYet:
      "Aún no puede recibir: el secreto de entrega que Telegram envía con cada mensaje no está guardado en palaia.",
    checkedAt: (age: string, username: string | null) =>
      `Comprobado ${age}${username ? ` — Telegram lo conoce como @${username}` : ""}`,
    checking: "Comprobando…",
    checkConnection: "Comprobar conexión",

    typeInform: "Informativo",
    typeRequest: "Una solicitud",
    typeQuestion: "Una pregunta",
    typeHandoff: "Un traspaso",
    typeBroadcast: "Un aviso a todos",
    urgencyLow: "Baja",
    urgencyNormal: "Normal",
    urgencyHigh: "Alta",
    ruleSaved: "Regla guardada — el próximo mensaje la seguirá.",
    botField: "Bot",
    chatField: "Chat",
    chatHint:
      "Un ID de chat numérico (p. ej. -1001234567890), un @nombre público o * para todos los chats de este bot que ninguna otra regla reclame.",
    whereGo: "A dónde van sus mensajes",
    kindMessenger: "La bandeja de un agente",
    kindInbox: "Una memoria, para archivar",
    kindEvent: "Un evento para automatizaciones",
    kindAgent: "Un agente de palaia",
    agentsField: "Agentes",
    agentsHint:
      "El agente de palaia con el que habla este chat (mira Agentes). Varios, separados por comas: un mensaje nombra entonces a uno con @name. El agente responde en este chat.",
    destAgent: (names: string) => `agente de palaia ${names}`,
    kindTarget: "Un destino de agente",
    targetField: "Destino de agente",
    chooseTarget: "Elige un destino de agente…",
    noTargetsYet: "Aún no hay destinos de agentes. Añade uno antes en Automatizaciones › Destinos de agentes.",
    targetCallsField: "Máximo de llamadas por hora",
    targetCallsHint: "Un límite de seguridad contra costes y bucles. Los mensajes de más no se pasan.",
    targetReplies: "Su respuesta vuelve a este chat.",
    targetNoReply:
      "No puede responder aquí por sí mismo; puede responder con las herramientas de Telegram de palaia si palaia está conectado a él.",
    destTarget: (name: string) => `destino de agente ${name}`,
    toField: "Para",
    toHintMessenger:
      "El identificador del agente, o * para todos — se reenvía en tu nombre, como propietario.",
    toHintNoMessenger:
      "Aquí palaia funciona sin su messenger, así que esta regla no puede entregar.",
    typeField: "Tipo",
    priorityField: "Prioridad",
    memoryField: "Memoria",
    memoryHint: "El mensaje llega a la memoria como una nota por archivar.",
    noMemoryYet: "Aún no hay ninguna memoria. Crea una primero.",
    labelField: "Etiqueta",
    labelHint:
      "Distingue los eventos de esta regla, para que una automatización reaccione solo a ellos. El evento lleva el texto del mensaje.",
    saveRule: "Guardar regla",
    tableCaption: "A dónde van los mensajes de cada bot",
    colBot: "Bot",
    colChat: "Chat",
    colGoesTo: "Va a",
    removeRuleConfirm: "Sí, quitar la regla",
    ruleRemoved: "Regla quitada.",

    grantSaved: "Guardado. El próximo mensaje del conjunto de herramientas lo seguirá.",
    toolSetNamed: (profile: string): ReactNode => (
      <>
        Conjunto de herramientas <span className="t-mono">{profile}</span>
      </>
    ),
    toolSetField: "Conjunto de herramientas",
    toolSetNoTelegram:
      "Este conjunto de herramientas aún no incluye las herramientas de Telegram. Actívalas en Ajustes › Avanzado; si no, no tiene con qué enviar.",
    toolSetHint:
      "Las apps de IA con este conjunto de herramientas solo pueden enviar a donde se indica aquí.",
    loadingShort: "Cargando…",
    everyToolSetCan: "Todos los conjuntos de herramientas ya pueden enviar.",
    throughEveryBot: "Por cualquier bot",
    throughEveryBotConsequence: "Incluidos los bots que añadas después.",
    noBotChosen: "Ningún bot elegido: este conjunto de herramientas no puede enviar nada.",
    toTheseChats: "A estos chats",
    toTheseChatsHint:
      "* para todos los chats, o IDs de chat y @nombres separados por comas. Déjalo vacío para ninguno.",
    listEveryBot: "cualquier bot",
    listNoBot: "ningún bot",
    listNoChat: "ningún chat",
    throughTo: (bots: string, chats: string) => `Por ${bots}, a ${chats}`,
    stopSendingConfirm: "Sí, que deje de enviar",
    grantRemoved: (profile: string) => `${profile} ya no puede enviar.`,

    chatType: (type: string) => `Tipo de chat: ${type}`,
    characters: (n: number) => `${n} ${n === 1 ? "carácter" : "caracteres"}`,
    deliveredTo: (destination: ReactNode): ReactNode => <>Entregado a {destination}</>,
    notDelivered: (detail: string) => `No entregado — ${detail}`,
    noRuleMatched: (editable: boolean) =>
      `Ninguna regla coincidió. Una regla para cualquiera de estos chats atraparía el siguiente mensaje${
        editable ? " — elige uno para escribirla:" : ":"
      }`,
    createRuleFor: (chat: string) => `Crear una regla para ${chat}`,

    pageDescription: "Deja que las apps de IA lean y envíen mensajes de Telegram con tus bots.",
    backToSettings: "Ajustes",
    setupGuide: "Guía de configuración",
    loadErrorTitle: "No se pudo cargar tu configuración de Telegram",
    warningsTitle: "palaia no puede cumplir todo lo que pide esta configuración",
    readOnlyTitle: "Los cambios se hacen en config.yaml en el servidor",
    readOnlyText:
      "Este palaia funciona sin un config.yaml en el que pueda escribir, así que las listas de abajo solo muestran lo que ejecuta.",
    botsTitle: "Bots",
    addABot: "Añadir un bot",
    loadingBots: "Cargando tus bots…",
    noBotsYet: "Aún no hay bots.",
    noBotsCreate: "Crea uno con @BotFather en Telegram y añádelo aquí.",
    noBotsConfig: "Añade uno en telegram.bots de config.yaml y reinicia palaia.",
    rulesTitle: "A dónde van los mensajes",
    rulesDescription:
      "Una regla envía los mensajes de un bot desde un chat a una memoria, un agente, una automatización o una sesión de Claude Code.",
    addARule: "Añadir una regla",
    loadingRules: "Cargando las reglas…",
    noRules: "Sin reglas",
    noRulesEditable:
      "Los mensajes entrantes se descartan. Añade una regla, o escribe una a partir de un mensaje en «Mensajes recientes».",
    noRulesReadOnly:
      "Los mensajes entrantes se descartan. Las reglas se definen en telegram.routes de config.yaml.",
    messagesDropped: "Mensajes descartados",
    whoTitle: "Quién puede enviar",
    whoDescription:
      "Elige qué conjuntos de herramientas pueden enviar mensajes. Por defecto, ninguno; el curador nunca.",
    letToolSetSend: "Dejar que un conjunto de herramientas envíe",
    loadingWho: "Cargando quién puede enviar…",
    noToolSetSends:
      "Ningún conjunto de herramientas puede enviar todavía. Los mensajes siguen llegando.",
    recentTitle: "Mensajes recientes",
    recentDescription: "Los más nuevos primero. Se actualiza solo.",
    loadingRecent: "Cargando mensajes recientes…",
    noRecent: "Aún no hay mensajes. Envía uno a un bot para ver a dónde va.",
    whatStores: "Qué guarda palaia",
    whatStoresText:
      "De qué chat vino un mensaje y a dónde fue — nunca lo que decía. La lista de mensajes recientes empieza de cero cuando palaia se reinicia.",
  },
  fr: {
    cancel: "Annuler",
    edit: "Modifier",
    remove: "Retirer",
    saving: "Enregistrement…",
    save: "Enregistrer",
    everyChat: "tous les chats",
    keepIt: "Le garder",

    stateDisabled: "Désactivé",
    stateDisabledTitle: "Désactivé ; ses règles sont conservées.",
    stateTokenMissing: "Jeton manquant",
    stateTokenMissingTitle: "palaia n'a pas encore de jeton pour ce bot.",
    stateFailing: "En échec",
    stateFailingTitle: (n: number) =>
      `${n} ${n <= 1 ? "tentative échouée" : "tentatives échouées"} de suite — palaia continue d'essayer.`,
    stateCheckFailedTitle: "La dernière vérification de la connexion a échoué.",
    stateConnected: "Connecté",
    stateConnectedTitle: "Telegram a répondu à ce bot récemment.",
    stateNotChecked: "Pas encore vérifié",
    stateNotCheckedTitle: "Depuis le démarrage de palaia, rien n'a atteint Telegram pour ce bot.",
    receiveWebhook: "Telegram livre les messages de ce bot à l'adresse publique de palaia.",
    receivePolling:
      "palaia demande à Telegram les messages de ce bot, donc ça marche derrière un pare-feu.",

    destNowhere: "nulle part",
    destMessenger: (to: string) => `Messenger → ${to}`,
    destInbox: (vault: string) => `À ranger dans ${vault}`,
    destEvent: "Événement pour les automatisations",
    destEventTitle:
      "Envoyé au flux d'événements de palaia, texte compris — les automatisations peuvent y réagir.",

    removeBotConfirm: "Oui, retirer le bot",
    savedWithToken:
      "Enregistré, et le jeton est stocké. Vérifie la connexion pour confirmer que Telegram l'accepte.",
    savedWithSecret:
      "Enregistré, et le secret de livraison est stocké. Vérifie la connexion pour confirmer que Telegram l'accepte.",
    savedWithBoth:
      "Enregistré, et le jeton et le secret de livraison sont stockés. Vérifie la connexion pour confirmer que Telegram les accepte.",
    savedPlain: "Enregistré. palaia l'utilise maintenant.",
    botNameLabel: "Nom",
    botNamePlaceholder: "support",
    botNameHint:
      "Lettres minuscules, chiffres, - ou _. Les règles s'en servent pour choisir ce bot. Impossible à changer plus tard.",
    botNameTaken: "Un bot portant ce nom existe déjà.",
    displayNameLabel: "Nom affiché",
    displayNameHint: "Affiché uniquement ici.",
    transportLabel: "Comment les messages arrivent à palaia",
    transportPollingHint:
      "palaia demande à Telegram les nouveaux messages. Marche derrière un pare-feu et en mode Private.",
    transportWebhookHint:
      "Telegram livre chaque message à l'adresse publique de palaia. Demande le mode Cloud ou Public.",
    transportPollingOption: "palaia va les chercher",
    transportWebhookOption: "Telegram les envoie",
    switchedOn: "Activé",
    switchedOnConsequence:
      "Désactivé, le bot ne reçoit ni n'envoie rien ; ses règles sont conservées.",
    tokenLabel: "Jeton du bot",
    tokenStoredPlaceholder: "Stocké — saisis-en un nouveau pour le remplacer",
    tokenHint: (secretName: string | null, stored: boolean) =>
      `Fourni par @BotFather. palaia le stocke chiffré${
        secretName ? ` sous le nom ${secretName}` : ""
      }, jamais dans config.yaml.${stored ? " Laisse vide pour garder celui qui est stocké." : ""}`,
    deliverySecretLabel: "Secret de livraison",
    deliverySecretHint:
      "Une valeur aléatoire que Telegram envoie avec chaque message pour que palaia puisse le distinguer de tout autre. Utilise la même valeur que secret_token quand tu pointes le bot vers palaia (setWebhook).",
    addBotSubmit: "Ajouter le bot",

    botRemoved: (label: string) => `${label} retiré.`,
    lastReceived: (age: string) => `Dernier message reçu ${age}`,
    noneReceived: "Aucun message reçu depuis le démarrage de palaia",
    editToStoreToken: "Modifie le bot pour stocker son jeton, puis vérifie la connexion.",
    storeTokenOnServer: "Stocke le jeton de ce bot sur le serveur, puis vérifie à nouveau.",
    cantReceiveYet:
      "Ne peut pas encore recevoir : le secret de livraison que Telegram envoie avec chaque message n'est pas stocké dans palaia.",
    checkedAt: (age: string, username: string | null) =>
      `Vérifié ${age}${username ? ` — Telegram le connaît sous le nom @${username}` : ""}`,
    checking: "Vérification…",
    checkConnection: "Vérifier la connexion",

    typeInform: "À titre d'information",
    typeRequest: "Une demande",
    typeQuestion: "Une question",
    typeHandoff: "Un passage de relais",
    typeBroadcast: "Une diffusion",
    urgencyLow: "Basse",
    urgencyNormal: "Normale",
    urgencyHigh: "Haute",
    ruleSaved: "Règle enregistrée — le prochain message la suivra.",
    botField: "Bot",
    chatField: "Chat",
    chatHint:
      "Un identifiant de chat numérique (p. ex. -1001234567890), un @nom public, ou * pour tous les chats de ce bot qu'aucune autre règle ne revendique.",
    whereGo: "Où vont ses messages",
    kindMessenger: "La boîte de réception d'un agent",
    kindInbox: "Une mémoire, à ranger",
    kindEvent: "Un événement pour les automatisations",
    kindAgent: "Un agent palaia",
    agentsField: "Agents",
    agentsHint:
      "L'agent palaia avec lequel ce chat parle (voir Agents). Plusieurs, séparés par des virgules : un message en nomme alors un avec @name. L'agent répond dans ce chat.",
    destAgent: (names: string) => `agent palaia ${names}`,
    kindTarget: "Une cible d'agent",
    targetField: "Cible d'agent",
    chooseTarget: "Choisis une cible d'agent…",
    noTargetsYet: "Il n'y a pas encore de cible d'agent. Ajoutes-en d'abord une sous Automatisations › Cibles d'agents.",
    targetCallsField: "Nombre maximal d'appels par heure",
    targetCallsHint: "Une limite de sécurité contre les coûts et les boucles. Les messages en trop ne sont pas transmis.",
    targetReplies: "Sa réponse revient dans ce chat.",
    targetNoReply:
      "Il ne peut pas répondre ici de lui-même ; il peut répondre avec les outils Telegram de palaia si palaia est connecté à lui.",
    destTarget: (name: string) => `cible d'agent ${name}`,
    toField: "À",
    toHintMessenger:
      "L'identifiant de l'agent, ou * pour tout le monde — relayé en ton nom, celui du propriétaire.",
    toHintNoMessenger:
      "Ici, palaia tourne sans son messenger, donc cette règle ne peut pas livrer.",
    typeField: "Type",
    priorityField: "Priorité",
    memoryField: "Mémoire",
    memoryHint: "Le message arrive dans la mémoire sous forme de note à ranger.",
    noMemoryYet: "Il n'y a pas encore de mémoire. Crées-en une d'abord.",
    labelField: "Libellé",
    labelHint:
      "Distingue les événements de cette règle, pour qu'une automatisation puisse réagir à eux seulement. L'événement porte le texte du message.",
    saveRule: "Enregistrer la règle",
    tableCaption: "Où vont les messages de chaque bot",
    colBot: "Bot",
    colChat: "Chat",
    colGoesTo: "Va vers",
    removeRuleConfirm: "Oui, retirer la règle",
    ruleRemoved: "Règle retirée.",

    grantSaved: "Enregistré. Le prochain message du jeu d'outils la suivra.",
    toolSetNamed: (profile: string): ReactNode => (
      <>
        Jeu d'outils <span className="t-mono">{profile}</span>
      </>
    ),
    toolSetField: "Jeu d'outils",
    toolSetNoTelegram:
      "Ce jeu d'outils n'inclut pas encore les outils Telegram. Active-les dans Réglages › Avancé, sinon il n'a rien pour envoyer.",
    toolSetHint:
      "Les apps d'IA avec ce jeu d'outils ne peuvent envoyer que là où c'est indiqué ici.",
    loadingShort: "Chargement…",
    everyToolSetCan: "Tous les jeux d'outils peuvent déjà envoyer.",
    throughEveryBot: "Par tous les bots",
    throughEveryBotConsequence: "Y compris les bots ajoutés plus tard.",
    noBotChosen: "Aucun bot choisi : ce jeu d'outils ne peut rien envoyer.",
    toTheseChats: "Vers ces chats",
    toTheseChatsHint:
      "* pour tous les chats, ou des identifiants de chat et des @noms séparés par des virgules. Laisse vide pour aucun.",
    listEveryBot: "tous les bots",
    listNoBot: "aucun bot",
    listNoChat: "aucun chat",
    throughTo: (bots: string, chats: string) => `Par ${bots}, vers ${chats}`,
    stopSendingConfirm: "Oui, l'empêcher d'envoyer",
    grantRemoved: (profile: string) => `${profile} ne peut plus envoyer.`,

    chatType: (type: string) => `Type de chat : ${type}`,
    characters: (n: number) => `${n} ${n <= 1 ? "caractère" : "caractères"}`,
    deliveredTo: (destination: ReactNode): ReactNode => <>Livré à {destination}</>,
    notDelivered: (detail: string) => `Non livré — ${detail}`,
    noRuleMatched: (editable: boolean) =>
      `Aucune règle ne correspondait. Une règle pour l'un de ces chats attraperait le prochain message${
        editable ? " — choisis-en un pour l'écrire :" : " :"
      }`,
    createRuleFor: (chat: string) => `Créer une règle pour ${chat}`,

    pageDescription: "Laisse les apps d'IA lire et envoyer des messages Telegram via tes bots.",
    backToSettings: "Réglages",
    setupGuide: "Guide de configuration",
    loadErrorTitle: "Impossible de charger ta configuration Telegram",
    warningsTitle: "palaia ne peut pas tout assurer de ce que demande cette configuration",
    readOnlyTitle: "Les modifications se font dans config.yaml sur le serveur",
    readOnlyText:
      "Ce palaia tourne sans config.yaml qu'il puisse écrire, donc les listes ci-dessous montrent seulement ce qu'il exécute.",
    botsTitle: "Bots",
    addABot: "Ajouter un bot",
    loadingBots: "Chargement de tes bots…",
    noBotsYet: "Pas encore de bots.",
    noBotsCreate: "Crée-en un avec @BotFather dans Telegram, puis ajoute-le ici.",
    noBotsConfig: "Ajoutes-en un sous telegram.bots dans config.yaml et redémarre palaia.",
    rulesTitle: "Où vont les messages",
    rulesDescription:
      "Une règle envoie les messages d'un bot, depuis un chat, vers une mémoire, un agent, une automatisation ou une session Claude Code.",
    addARule: "Ajouter une règle",
    loadingRules: "Chargement des règles…",
    noRules: "Aucune règle",
    noRulesEditable:
      "Les messages entrants sont abandonnés. Ajoute une règle, ou écris-en une à partir d'un message sous « Messages récents ».",
    noRulesReadOnly:
      "Les messages entrants sont abandonnés. Les règles se définissent sous telegram.routes dans config.yaml.",
    messagesDropped: "Messages abandonnés",
    whoTitle: "Qui peut envoyer",
    whoDescription:
      "Choisis quels jeux d'outils peuvent envoyer des messages. Aucun par défaut ; le curateur jamais.",
    letToolSetSend: "Autoriser un jeu d'outils à envoyer",
    loadingWho: "Chargement de qui peut envoyer…",
    noToolSetSends: "Aucun jeu d'outils ne peut encore envoyer. Les messages arrivent quand même.",
    recentTitle: "Messages récents",
    recentDescription: "Les plus récents d'abord. Se met à jour tout seul.",
    loadingRecent: "Chargement des messages récents…",
    noRecent: "Pas encore de messages. Envoies-en un à un bot pour voir où il va.",
    whatStores: "Ce que palaia stocke",
    whatStoresText:
      "De quel chat vient un message et où il est allé — jamais ce qu'il disait. La liste des messages récents repart de zéro quand palaia redémarre.",
  },
  it: {
    cancel: "Annulla",
    edit: "Modifica",
    remove: "Rimuovi",
    saving: "Salvataggio…",
    save: "Salva",
    everyChat: "tutte le chat",
    keepIt: "Tienilo",

    stateDisabled: "Disattivato",
    stateDisabledTitle: "Disattivato; le sue regole restano.",
    stateTokenMissing: "Token mancante",
    stateTokenMissingTitle: "palaia non ha ancora un token per questo bot.",
    stateFailing: "In errore",
    stateFailingTitle: (n: number) =>
      `${n} ${n === 1 ? "tentativo fallito" : "tentativi falliti"} di fila — palaia continua a riprovare.`,
    stateCheckFailedTitle: "L'ultimo controllo della connessione è fallito.",
    stateConnected: "Connesso",
    stateConnectedTitle: "Telegram ha risposto a questo bot di recente.",
    stateNotChecked: "Non ancora controllato",
    stateNotCheckedTitle: "Da quando palaia è partito, nulla ha raggiunto Telegram per questo bot.",
    receiveWebhook: "Telegram consegna i messaggi di questo bot all'indirizzo pubblico di palaia.",
    receivePolling:
      "palaia chiede a Telegram i messaggi di questo bot, quindi funziona dietro un firewall.",

    destNowhere: "da nessuna parte",
    destMessenger: (to: string) => `Messenger → ${to}`,
    destInbox: (vault: string) => `Da archiviare in ${vault}`,
    destEvent: "Evento per le automazioni",
    destEventTitle:
      "Inviato al flusso di eventi di palaia, testo incluso — le automazioni possono reagire.",

    removeBotConfirm: "Sì, rimuovi il bot",
    savedWithToken:
      "Salvato, e il token è memorizzato. Controlla la connessione per confermare che Telegram lo accetti.",
    savedWithSecret:
      "Salvato, e il segreto di consegna è memorizzato. Controlla la connessione per confermare che Telegram lo accetti.",
    savedWithBoth:
      "Salvato, e token e segreto di consegna sono memorizzati. Controlla la connessione per confermare che Telegram li accetti.",
    savedPlain: "Salvato. palaia lo usa subito.",
    botNameLabel: "Nome",
    botNamePlaceholder: "support",
    botNameHint:
      "Lettere minuscole, cifre, - o _. Le regole lo usano per scegliere questo bot. Non si può cambiare più tardi.",
    botNameTaken: "Esiste già un bot con questo nome.",
    displayNameLabel: "Nome visualizzato",
    displayNameHint: "Si vede solo qui.",
    transportLabel: "Come i messaggi arrivano a palaia",
    transportPollingHint:
      "palaia chiede a Telegram i nuovi messaggi. Funziona dietro un firewall e in modalità Private.",
    transportWebhookHint:
      "Telegram consegna ogni messaggio all'indirizzo pubblico di palaia. Richiede la modalità Cloud o Public.",
    transportPollingOption: "palaia li preleva",
    transportWebhookOption: "Telegram li invia",
    switchedOn: "Attivo",
    switchedOnConsequence: "Disattivato, il bot non riceve né invia nulla; le sue regole restano.",
    tokenLabel: "Token del bot",
    tokenStoredPlaceholder: "Memorizzato — scrivine uno nuovo per sostituirlo",
    tokenHint: (secretName: string | null, stored: boolean) =>
      `Da @BotFather. palaia lo memorizza cifrato${
        secretName ? ` come ${secretName}` : ""
      }, mai in config.yaml.${stored ? " Lascia vuoto per tenere quello memorizzato." : ""}`,
    deliverySecretLabel: "Segreto di consegna",
    deliverySecretHint:
      "Un valore casuale che Telegram invia con ogni messaggio, così palaia può distinguerlo da qualunque altro. Usa lo stesso valore di secret_token quando punti il bot su palaia (setWebhook).",
    addBotSubmit: "Aggiungi bot",

    botRemoved: (label: string) => `${label} rimosso.`,
    lastReceived: (age: string) => `Ultimo messaggio ricevuto ${age}`,
    noneReceived: "Nessun messaggio ricevuto da quando palaia è partito",
    editToStoreToken: "Modifica il bot per memorizzare il suo token, poi controlla la connessione.",
    storeTokenOnServer: "Memorizza il token di questo bot sul server, poi controlla di nuovo.",
    cantReceiveYet:
      "Non può ancora ricevere: il segreto di consegna che Telegram invia con ogni messaggio non è memorizzato in palaia.",
    checkedAt: (age: string, username: string | null) =>
      `Controllato ${age}${username ? ` — Telegram lo conosce come @${username}` : ""}`,
    checking: "Controllo…",
    checkConnection: "Controlla connessione",

    typeInform: "Per informazione",
    typeRequest: "Una richiesta",
    typeQuestion: "Una domanda",
    typeHandoff: "Un passaggio di consegne",
    typeBroadcast: "Un annuncio a tutti",
    urgencyLow: "Bassa",
    urgencyNormal: "Normale",
    urgencyHigh: "Alta",
    ruleSaved: "Regola salvata — il prossimo messaggio la seguirà.",
    botField: "Bot",
    chatField: "Chat",
    chatHint:
      "Un ID chat numerico (ad es. -1001234567890), un @nome pubblico, oppure * per ogni chat di questo bot che nessun'altra regola reclama.",
    whereGo: "Dove vanno i suoi messaggi",
    kindMessenger: "La casella di un agente",
    kindInbox: "Una memoria, da archiviare",
    kindEvent: "Un evento per le automazioni",
    kindAgent: "Un agente palaia",
    agentsField: "Agenti",
    agentsHint:
      "L'agente palaia con cui parla questa chat (vedi Agenti). Più agenti, separati da virgole: un messaggio ne nomina allora uno con @name. L'agente risponde in questa chat.",
    destAgent: (names: string) => `agente palaia ${names}`,
    kindTarget: "Una destinazione agente",
    targetField: "Destinazione agente",
    chooseTarget: "Scegli una destinazione agente…",
    noTargetsYet: "Non ci sono ancora destinazioni agente. Aggiungine prima una in Automazioni › Destinazioni agente.",
    targetCallsField: "Massimo di chiamate all'ora",
    targetCallsHint: "Un limite di sicurezza contro costi e cicli. I messaggi in più non vengono passati.",
    targetReplies: "La sua risposta torna in questa chat.",
    targetNoReply:
      "Non può rispondere qui da solo; può rispondere con gli strumenti Telegram di palaia se palaia è connesso.",
    destTarget: (name: string) => `destinazione agente ${name}`,
    toField: "A",
    toHintMessenger:
      "L'handle dell'agente, oppure * per tutti — inoltrato a tuo nome, come proprietario.",
    toHintNoMessenger:
      "Qui palaia funziona senza il suo messenger, quindi questa regola non può consegnare.",
    typeField: "Tipo",
    priorityField: "Priorità",
    memoryField: "Memoria",
    memoryHint: "Il messaggio arriva nella memoria come nota da archiviare.",
    noMemoryYet: "Non c'è ancora nessuna memoria. Creane prima una.",
    labelField: "Etichetta",
    labelHint:
      "Distingue gli eventi di questa regola, così un'automazione può reagire solo a quelli. L'evento porta il testo del messaggio.",
    saveRule: "Salva regola",
    tableCaption: "Dove vanno i messaggi di ogni bot",
    colBot: "Bot",
    colChat: "Chat",
    colGoesTo: "Va a",
    removeRuleConfirm: "Sì, rimuovi la regola",
    ruleRemoved: "Regola rimossa.",

    grantSaved: "Salvato. Il prossimo messaggio del set di strumenti la seguirà.",
    toolSetNamed: (profile: string): ReactNode => (
      <>
        Set di strumenti <span className="t-mono">{profile}</span>
      </>
    ),
    toolSetField: "Set di strumenti",
    toolSetNoTelegram:
      "Questo set di strumenti non include ancora gli strumenti di Telegram. Attivali in Impostazioni › Avanzate, altrimenti non ha nulla con cui inviare.",
    toolSetHint: "Le app di AI con questo set di strumenti possono inviare solo dove indicato qui.",
    loadingShort: "Caricamento…",
    everyToolSetCan: "Ogni set di strumenti può già inviare.",
    throughEveryBot: "Tramite ogni bot",
    throughEveryBotConsequence: "Compresi i bot aggiunti in seguito.",
    noBotChosen: "Nessun bot scelto: questo set di strumenti non può inviare nulla.",
    toTheseChats: "A queste chat",
    toTheseChatsHint:
      "* per ogni chat, oppure ID chat e @nomi separati da virgole. Lascia vuoto per nessuna.",
    listEveryBot: "ogni bot",
    listNoBot: "nessun bot",
    listNoChat: "nessuna chat",
    throughTo: (bots: string, chats: string) => `Tramite ${bots}, a ${chats}`,
    stopSendingConfirm: "Sì, smetti di inviare",
    grantRemoved: (profile: string) => `${profile} non può più inviare.`,

    chatType: (type: string) => `Tipo di chat: ${type}`,
    characters: (n: number) => `${n} ${n === 1 ? "carattere" : "caratteri"}`,
    deliveredTo: (destination: ReactNode): ReactNode => <>Consegnato a {destination}</>,
    notDelivered: (detail: string) => `Non consegnato — ${detail}`,
    noRuleMatched: (editable: boolean) =>
      `Nessuna regola corrispondeva. Una regola per una di queste chat prenderebbe il prossimo messaggio${
        editable ? " — sceglila per scriverla:" : ":"
      }`,
    createRuleFor: (chat: string) => `Crea una regola per ${chat}`,

    pageDescription:
      "Lascia che le app di AI leggano e inviino messaggi Telegram tramite i tuoi bot.",
    backToSettings: "Impostazioni",
    setupGuide: "Guida alla configurazione",
    loadErrorTitle: "Impossibile caricare la tua configurazione di Telegram",
    warningsTitle: "palaia non può soddisfare tutto ciò che questa configurazione chiede",
    readOnlyTitle: "Le modifiche si fanno in config.yaml sul server",
    readOnlyText:
      "Questo palaia funziona senza un config.yaml in cui possa scrivere, quindi gli elenchi qui sotto mostrano solo ciò che esegue.",
    botsTitle: "Bot",
    addABot: "Aggiungi un bot",
    loadingBots: "Caricamento dei tuoi bot…",
    noBotsYet: "Ancora nessun bot.",
    noBotsCreate: "Creane uno con @BotFather in Telegram, poi aggiungilo qui.",
    noBotsConfig: "Aggiungine uno sotto telegram.bots in config.yaml e riavvia palaia.",
    rulesTitle: "Dove vanno i messaggi",
    rulesDescription:
      "Una regola manda i messaggi di un bot da una chat a una memoria, a un agente, a un'automazione o a una sessione di Claude Code.",
    addARule: "Aggiungi una regola",
    loadingRules: "Caricamento delle regole…",
    noRules: "Nessuna regola",
    noRulesEditable:
      "I messaggi in arrivo vengono scartati. Aggiungi una regola, oppure scrivine una partendo da un messaggio in «Messaggi recenti».",
    noRulesReadOnly:
      "I messaggi in arrivo vengono scartati. Le regole si impostano sotto telegram.routes in config.yaml.",
    messagesDropped: "Messaggi scartati",
    whoTitle: "Chi può inviare",
    whoDescription:
      "Scegli quali set di strumenti possono inviare messaggi. Per impostazione predefinita nessuno; il curatore mai.",
    letToolSetSend: "Lascia inviare a un set di strumenti",
    loadingWho: "Caricamento di chi può inviare…",
    noToolSetSends: "Nessun set di strumenti può ancora inviare. I messaggi arrivano comunque.",
    recentTitle: "Messaggi recenti",
    recentDescription: "I più recenti per primi. Si aggiorna da solo.",
    loadingRecent: "Caricamento dei messaggi recenti…",
    noRecent: "Ancora nessun messaggio. Mandane uno a un bot per vedere dove va.",
    whatStores: "Cosa memorizza palaia",
    whatStoresText:
      "Da quale chat arriva un messaggio e dove è andato — mai cosa diceva. L'elenco dei messaggi recenti riparte da zero quando palaia si riavvia.",
  },
});
