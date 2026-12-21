/**
 * Agent targets (`Targets.tsx`, issue 1103) in English, German, Spanish,
 * French and Italian — see `lib/i18n.ts`. What the hub sends (errors, a test
 * call's detail and reply) stays as it comes. Words that are values the hub
 * stores (`trig_…`, `Bearer `) are not language and live in the component.
 */
import { defineMessages } from "../lib/i18n";

/** A text for a stored value; a value it does not know shows as it is. */
const lookup =
  (table: Record<string, string>) =>
  (key: string): string =>
    table[key] ?? key;

export const targetsMessages = defineMessages("targets", {
  en: {
    // Words for stored values
    kindWord: lookup({
      http: "Web service",
      claude_routine: "Claude routine",
      claude_managed_agent: "Claude Managed Agent",
      chatgpt_workspace_agent: "ChatGPT workspace agent",
    }),
    kindHelp: lookup({
      http: "Any service that takes a web request: your own server, Zapier, n8n and similar.",
      claude_routine: "A saved Claude Code routine that palaia starts through its API trigger.",
      claude_managed_agent: "An agent you host with Claude Managed Agents. It can answer back.",
      chatgpt_workspace_agent: "A ChatGPT workspace agent that palaia starts through its API channel.",
    }),
    methodOption: lookup({
      POST: "Send the text (POST)",
      PUT: "Replace with the text (PUT)",
      PATCH: "Update with the text (PATCH)",
      GET: "Only call the address, send nothing (GET)",
    }),
    sessionOption: lookup({
      per_conversation: "One session per conversation",
      new: "A new session for every call",
      fixed: "One fixed session",
    }),
    chatOption: lookup({
      per_conversation: "One chat per conversation",
      new: "A new chat for every call",
      fixed: "One fixed chat",
    }),
    retryNote: lookup({
      http: "palaia retries a failed call with the same request id (the Idempotency-Key header). Switch retries off if the service would act twice.",
      claude_routine:
        "palaia retries only when the call certainly did not arrive. A retry would start a second run.",
      claude_managed_agent:
        "palaia retries only when the call certainly did not arrive. A retry would start a second run.",
      chatgpt_workspace_agent:
        "palaia retries safely: the call carries an id, so the agent does not run twice.",
    }),

    // The tab
    intro:
      "Agent targets are the outside agents and services palaia can hand work to. Add one here once, then pick it in an automation or a Telegram rule.",
    featureOff: "Agent targets are turned off on this palaia",
    errorTitle: "Couldn't load your agent targets",
    errorBody: "palaia didn't answer with the list of agent targets.",
    loading: "Loading your agent targets…",
    emptyTitle: "No agent targets yet",
    emptyBody:
      "Add the agent or service palaia should hand work to, for example a Claude routine or a ChatGPT agent.",
    add: "Add agent target",

    // A row
    on: "On",
    off: "Off",
    callsLimit: (count: number) => `Up to ${count} calls per hour`,
    testIt: "Test it",
    testing: "Testing…",
    edit: "Edit",
    delete: "Delete",
    invalidTitle: "This target is not valid as it is saved",
    invalidBody: (problem: string) =>
      `palaia switched it off and does not call it until you edit it and save it again. ${problem}`,
    missingTitle: "A stored secret is missing",
    missingBody: (names: string) =>
      `palaia has no value stored for ${names}, so calls to this target fail. Edit it and type the value again.`,
    testOk: "It worked.",
    testFailed: "It did not work.",
    openRun: "Open it",
    theAnswer: "Its answer:",

    // Delete
    deleteTitle: (name: string) => `Delete ${name}?`,
    deleteConfirm: "Delete agent target",
    deleteBody: "palaia stops handing work to it. You can add it again later.",

    // Dialog
    dialogNew: "Add an agent target",
    dialogEdit: (name: string) => `Edit ${name}`,
    dialogDescription: "Say where palaia sends the work and how it signs in.",
    needsSignInTitle: "Adding or changing a target needs dashboard sign-in",
    needsSignInReason:
      "A target decides where your stored keys are sent, so palaia only lets you add or change one after you sign in. Otherwise anyone on your network could send them to an address of their own.",
    cancel: "Cancel",
    saveNew: "Add agent target",
    saveEdit: "Save changes",
    saving: "Saving…",
    kind: "What kind of agent",
    name: "Name",
    nameHint:
      "What automations and Telegram rules call it. Lowercase letters, digits, - and _. It can't be changed later.",
    label: "Display name",
    labelHint: "A friendlier name to show in lists.",
    maxCalls: "Most calls per hour",
    maxCallsHint:
      "A safety limit against cost and loops. Calls over the limit are dropped.",
    nameRequired: "Give this agent target a name.",
    nameInvalid:
      "Use 1 to 64 lowercase letters, digits, - or _, starting with a letter or digit.",
    callsInvalid: "Most calls per hour must be a whole number from 1 to 1000.",
    required: (what: string) => `Fill in: ${what}.`,
    secretRequired: (what: string) => `Type the value for: ${what}.`,
    numberInvalid: (what: string) => `${what} must be a whole number.`,

    // A secret
    secretStored: "A value is stored. Leave empty to keep it.",
    secretName: "Stored under the name",
    secretNameHint:
      "palaia keeps the value in its encrypted secret store under this name and never shows it again.",

    // Web service
    address: "Address",
    addressHint: "The full address palaia sends to, starting with https://.",
    addressIsSecret: "The address itself is a secret",
    addressIsSecretHint:
      "Use this when the address contains a key. palaia stores it and never shows it again.",
    addressSecret: "Secret address",
    method: "How to send",
    headers: "Extra headers",
    headersHint:
      "Optional lines sent with every call. A header that carries a key, such as Authorization, must be stored as a secret.",
    addHeader: "Add a header",
    removeHeader: "Remove header",
    headerName: "Header name",
    headerKind: "Value is",
    headerPlain: "Plain text",
    headerSecret: "A secret",
    headerValue: "Value",
    headerSecretValue: "Secret value",
    headerPrefix: "Text before the secret",
    headerPrefixHint: "For example “Bearer ” with the space at the end.",
    body: "What to send",
    bodyHint:
      "{{text}} is the forwarded text, {{source}} where it came from and {{id}} a unique id. Leave empty for a call that sends nothing.",
    contentType: "Type of the content",
    contentTypeHint: "Usually application/json.",
    privateNetwork: "Allow addresses inside my own network",
    privateNetworkHint:
      "Off by default, so palaia can't be pointed at your internal systems by mistake.",
    retry: "Try again when a call fails",
    timeout: "Wait at most (seconds)",
    timeoutHint: "From 1 to 120.",

    // Claude routine
    routine: "Routine",
    routineHint: "Paste the routine's id (trig_…) or the full address of its API trigger.",
    routineToken: "Routine token",
    routineTokenHint: "The token that goes with the routine's API trigger.",
    routineNote:
      "Every call starts a new session of the routine. The routine's saved prompt must tell it to act on the forwarded text.",

    // Claude Managed Agent
    apiKey: "Anthropic API key",
    apiKeyHint: "Used to start the agent.",
    agentId: "Agent",
    agentIdHint: "The agent's id (agent_…).",
    agentVersion: "Agent version",
    agentVersionHint: "Leave empty to use the latest version.",
    environmentId: "Environment",
    environmentIdHint: "The id (env_…) of the environment the agent runs in.",
    sessions: "Sessions",
    sessionId: "Session",
    sessionIdHint: "The id (sesn_…) of the session to send to.",
    replyTimeout: "Wait for the answer (seconds)",
    replyTimeoutHint: "How long palaia waits for the agent's answer. From 30 to 3600.",

    // ChatGPT workspace agent
    trigger: "Agent trigger",
    triggerHint: "Paste the trigger id (agtch_…) or the full trigger address from the agent's API channel.",
    triggerToken: "Trigger token",
    triggerTokenHint: "The token that goes with the trigger.",
    chats: "Chats",
    chatKey: "Chat key",
    chatKeyHint: "Up to 200 letters, digits or . _ : / @ -",
  },
  de: {
    kindWord: lookup({
      http: "Webdienst",
      claude_routine: "Claude-Routine",
      claude_managed_agent: "Claude Managed Agent",
      chatgpt_workspace_agent: "ChatGPT-Workspace-Agent",
    }),
    kindHelp: lookup({
      http: "Jeder Dienst, der eine Web-Anfrage annimmt: dein eigener Server, Zapier, n8n und Ähnliches.",
      claude_routine: "Eine gespeicherte Claude-Code-Routine, die palaia über ihren API-Trigger startet.",
      claude_managed_agent: "Ein Agent, den du mit Claude Managed Agents betreibst. Er kann antworten.",
      chatgpt_workspace_agent:
        "Ein ChatGPT-Workspace-Agent, den palaia über seinen API-Kanal startet.",
    }),
    methodOption: lookup({
      POST: "Den Text senden (POST)",
      PUT: "Mit dem Text ersetzen (PUT)",
      PATCH: "Mit dem Text aktualisieren (PATCH)",
      GET: "Nur die Adresse aufrufen, nichts senden (GET)",
    }),
    sessionOption: lookup({
      per_conversation: "Eine Sitzung pro Gespräch",
      new: "Eine neue Sitzung für jeden Aufruf",
      fixed: "Eine feste Sitzung",
    }),
    chatOption: lookup({
      per_conversation: "Ein Chat pro Gespräch",
      new: "Ein neuer Chat für jeden Aufruf",
      fixed: "Ein fester Chat",
    }),
    retryNote: lookup({
      http: "palaia wiederholt einen fehlgeschlagenen Aufruf mit derselben Anfrage-ID (dem Header Idempotency-Key). Schalte Wiederholungen aus, wenn der Dienst sonst doppelt handeln würde.",
      claude_routine:
        "palaia wiederholt nur, wenn der Aufruf sicher nicht angekommen ist. Eine Wiederholung würde einen zweiten Lauf starten.",
      claude_managed_agent:
        "palaia wiederholt nur, wenn der Aufruf sicher nicht angekommen ist. Eine Wiederholung würde einen zweiten Lauf starten.",
      chatgpt_workspace_agent:
        "palaia wiederholt gefahrlos: Der Aufruf trägt eine ID, darum läuft der Agent nicht doppelt.",
    }),

    intro:
      "Agenten-Ziele sind die externen Agenten und Dienste, an die palaia Arbeit übergeben kann. Leg eins einmal hier an und wähl es dann in einer Automation oder einer Telegram-Regel.",
    featureOff: "Agenten-Ziele sind in diesem palaia ausgeschaltet",
    errorTitle: "Deine Agenten-Ziele konnten nicht geladen werden",
    errorBody: "palaia hat nicht mit der Liste der Agenten-Ziele geantwortet.",
    loading: "Deine Agenten-Ziele werden geladen …",
    emptyTitle: "Noch keine Agenten-Ziele",
    emptyBody:
      "Füg den Agenten oder Dienst hinzu, an den palaia Arbeit übergeben soll, zum Beispiel eine Claude-Routine oder einen ChatGPT-Agenten.",
    add: "Agenten-Ziel hinzufügen",

    on: "An",
    off: "Aus",
    callsLimit: (count: number) => `Höchstens ${count} Aufrufe pro Stunde`,
    testIt: "Testen",
    testing: "Wird getestet …",
    edit: "Bearbeiten",
    delete: "Löschen",
    invalidTitle: "Dieses Ziel ist so, wie es gespeichert ist, nicht gültig",
    invalidBody: (problem: string) =>
      `palaia hat es ausgeschaltet und ruft es erst wieder auf, wenn du es bearbeitest und erneut speicherst. ${problem}`,
    missingTitle: "Ein gespeichertes Geheimnis fehlt",
    missingBody: (names: string) =>
      `palaia hat keinen gespeicherten Wert für ${names}, darum schlagen Aufrufe an dieses Ziel fehl. Bearbeite es und gib den Wert noch einmal ein.`,
    testOk: "Es hat geklappt.",
    testFailed: "Es hat nicht geklappt.",
    openRun: "Öffnen",
    theAnswer: "Seine Antwort:",

    deleteTitle: (name: string) => `${name} löschen?`,
    deleteConfirm: "Agenten-Ziel löschen",
    deleteBody: "palaia übergibt ihm dann keine Arbeit mehr. Du kannst es später wieder anlegen.",

    dialogNew: "Agenten-Ziel hinzufügen",
    dialogEdit: (name: string) => `${name} bearbeiten`,
    dialogDescription: "Sag, wohin palaia die Arbeit schickt und wie es sich anmeldet.",
    needsSignInTitle: "Ziele anlegen oder ändern braucht die Dashboard-Anmeldung",
    needsSignInReason:
      "Ein Ziel bestimmt, wohin deine gespeicherten Schlüssel gehen, deshalb lässt palaia dich eines erst nach der Anmeldung anlegen oder ändern. Sonst könnte jeder in deinem Netzwerk sie an eine eigene Adresse schicken.",
    cancel: "Abbrechen",
    saveNew: "Agenten-Ziel hinzufügen",
    saveEdit: "Änderungen speichern",
    saving: "Wird gespeichert …",
    kind: "Welche Art von Agent",
    name: "Name",
    nameHint:
      "So nennen es Automationen und Telegram-Regeln. Kleinbuchstaben, Ziffern, - und _. Er lässt sich später nicht ändern.",
    label: "Anzeigename",
    labelHint: "Ein freundlicherer Name für Listen.",
    maxCalls: "Höchstens Aufrufe pro Stunde",
    maxCallsHint:
      "Eine Sicherung gegen Kosten und Endlosschleifen. Aufrufe über dem Limit werden verworfen.",
    nameRequired: "Gib diesem Agenten-Ziel einen Namen.",
    nameInvalid:
      "Nimm 1 bis 64 Kleinbuchstaben, Ziffern, - oder _, beginnend mit einem Buchstaben oder einer Ziffer.",
    callsInvalid: "Höchstens Aufrufe pro Stunde muss eine ganze Zahl von 1 bis 1000 sein.",
    required: (what: string) => `Füll aus: ${what}.`,
    secretRequired: (what: string) => `Gib den Wert ein für: ${what}.`,
    numberInvalid: (what: string) => `${what} muss eine ganze Zahl sein.`,

    secretStored: "Ein Wert ist gespeichert. Leer lassen, um ihn zu behalten.",
    secretName: "Gespeichert unter dem Namen",
    secretNameHint:
      "palaia legt den Wert unter diesem Namen im verschlüsselten Geheimnisspeicher ab und zeigt ihn nie wieder.",

    address: "Adresse",
    addressHint: "Die vollständige Adresse, an die palaia sendet, beginnend mit https://.",
    addressIsSecret: "Die Adresse selbst ist ein Geheimnis",
    addressIsSecretHint:
      "Nimm das, wenn die Adresse einen Schlüssel enthält. palaia speichert sie und zeigt sie nie wieder.",
    addressSecret: "Geheime Adresse",
    method: "Wie senden",
    headers: "Zusätzliche Header",
    headersHint:
      "Optionale Zeilen, die bei jedem Aufruf mitgehen. Ein Header mit einem Schlüssel, etwa Authorization, muss als Geheimnis gespeichert sein.",
    addHeader: "Header hinzufügen",
    removeHeader: "Header entfernen",
    headerName: "Header-Name",
    headerKind: "Der Wert ist",
    headerPlain: "Klartext",
    headerSecret: "Ein Geheimnis",
    headerValue: "Wert",
    headerSecretValue: "Geheimer Wert",
    headerPrefix: "Text vor dem Geheimnis",
    headerPrefixHint: "Zum Beispiel „Bearer “ mit dem Leerzeichen am Ende.",
    body: "Was gesendet wird",
    bodyHint:
      "{{text}} ist der weitergeleitete Text, {{source}} woher er kam und {{id}} eine eindeutige ID. Leer lassen für einen Aufruf, der nichts sendet.",
    contentType: "Art des Inhalts",
    contentTypeHint: "Meist application/json.",
    privateNetwork: "Adressen im eigenen Netzwerk erlauben",
    privateNetworkHint:
      "Standardmäßig aus, damit palaia nicht versehentlich auf deine internen Systeme gerichtet wird.",
    retry: "Bei einem Fehler erneut versuchen",
    timeout: "Höchstens warten (Sekunden)",
    timeoutHint: "Von 1 bis 120.",

    routine: "Routine",
    routineHint: "Füg die ID der Routine (trig_…) oder die vollständige Adresse ihres API-Triggers ein.",
    routineToken: "Routinen-Token",
    routineTokenHint: "Das Token, das zum API-Trigger der Routine gehört.",
    routineNote:
      "Jeder Aufruf startet eine neue Sitzung der Routine. Der gespeicherte Prompt der Routine muss ihr sagen, dass sie auf den weitergeleiteten Text reagieren soll.",

    apiKey: "Anthropic-API-Schlüssel",
    apiKeyHint: "Damit wird der Agent gestartet.",
    agentId: "Agent",
    agentIdHint: "Die ID des Agenten (agent_…).",
    agentVersion: "Version des Agenten",
    agentVersionHint: "Leer lassen für die neueste Version.",
    environmentId: "Umgebung",
    environmentIdHint: "Die ID (env_…) der Umgebung, in der der Agent läuft.",
    sessions: "Sitzungen",
    sessionId: "Sitzung",
    sessionIdHint: "Die ID (sesn_…) der Sitzung, an die gesendet wird.",
    replyTimeout: "Auf die Antwort warten (Sekunden)",
    replyTimeoutHint: "Wie lange palaia auf die Antwort des Agenten wartet. Von 30 bis 3600.",

    trigger: "Trigger des Agenten",
    triggerHint:
      "Füg die Trigger-ID (agtch_…) oder die vollständige Trigger-Adresse aus dem API-Kanal des Agenten ein.",
    triggerToken: "Trigger-Token",
    triggerTokenHint: "Das Token, das zum Trigger gehört.",
    chats: "Chats",
    chatKey: "Chat-Schlüssel",
    chatKeyHint: "Bis zu 200 Buchstaben, Ziffern oder . _ : / @ -",
  },
  es: {
    kindWord: lookup({
      http: "Servicio web",
      claude_routine: "Rutina de Claude",
      claude_managed_agent: "Claude Managed Agent",
      chatgpt_workspace_agent: "Agente de espacio de trabajo de ChatGPT",
    }),
    kindHelp: lookup({
      http: "Cualquier servicio que acepte una petición web: tu propio servidor, Zapier, n8n y similares.",
      claude_routine: "Una rutina guardada de Claude Code que palaia inicia con su disparador de API.",
      claude_managed_agent: "Un agente que alojas con Claude Managed Agents. Puede responder.",
      chatgpt_workspace_agent:
        "Un agente de espacio de trabajo de ChatGPT que palaia inicia por su canal de API.",
    }),
    methodOption: lookup({
      POST: "Enviar el texto (POST)",
      PUT: "Reemplazar con el texto (PUT)",
      PATCH: "Actualizar con el texto (PATCH)",
      GET: "Solo llamar a la dirección, sin enviar nada (GET)",
    }),
    sessionOption: lookup({
      per_conversation: "Una sesión por conversación",
      new: "Una sesión nueva en cada llamada",
      fixed: "Una sesión fija",
    }),
    chatOption: lookup({
      per_conversation: "Un chat por conversación",
      new: "Un chat nuevo en cada llamada",
      fixed: "Un chat fijo",
    }),
    retryNote: lookup({
      http: "palaia reintenta una llamada fallida con el mismo id de petición (la cabecera Idempotency-Key). Desactiva los reintentos si el servicio actuaría dos veces.",
      claude_routine:
        "palaia solo reintenta cuando la llamada seguro no llegó. Un reintento iniciaría una segunda ejecución.",
      claude_managed_agent:
        "palaia solo reintenta cuando la llamada seguro no llegó. Un reintento iniciaría una segunda ejecución.",
      chatgpt_workspace_agent:
        "palaia reintenta sin riesgo: la llamada lleva un id, así que el agente no se ejecuta dos veces.",
    }),

    intro:
      "Los destinos de agentes son los agentes y servicios externos a los que palaia puede pasar trabajo. Añade uno aquí una vez y elígelo en una automatización o una regla de Telegram.",
    featureOff: "Los destinos de agentes están desactivados en este palaia",
    errorTitle: "No se pudieron cargar tus destinos de agentes",
    errorBody: "palaia no respondió con la lista de destinos de agentes.",
    loading: "Cargando tus destinos de agentes…",
    emptyTitle: "Aún no hay destinos de agentes",
    emptyBody:
      "Añade el agente o servicio al que palaia debe pasar trabajo, por ejemplo una rutina de Claude o un agente de ChatGPT.",
    add: "Añadir destino de agente",

    on: "Activado",
    off: "Desactivado",
    callsLimit: (count: number) => `Hasta ${count} llamadas por hora`,
    testIt: "Probar",
    testing: "Probando…",
    edit: "Editar",
    delete: "Eliminar",
    invalidTitle: "Este destino no es válido tal como está guardado",
    invalidBody: (problem: string) =>
      `palaia lo apagó y no lo llama hasta que lo edites y lo vuelvas a guardar. ${problem}`,
    missingTitle: "Falta un secreto guardado",
    missingBody: (names: string) =>
      `palaia no tiene guardado un valor para ${names}, así que las llamadas a este destino fallan. Edítalo y vuelve a escribir el valor.`,
    testOk: "Funcionó.",
    testFailed: "No funcionó.",
    openRun: "Abrir",
    theAnswer: "Su respuesta:",

    deleteTitle: (name: string) => `¿Eliminar ${name}?`,
    deleteConfirm: "Eliminar destino de agente",
    deleteBody: "palaia deja de pasarle trabajo. Puedes añadirlo de nuevo más tarde.",

    dialogNew: "Añadir un destino de agente",
    dialogEdit: (name: string) => `Editar ${name}`,
    dialogDescription: "Indica adónde envía palaia el trabajo y cómo inicia sesión.",
    needsSignInTitle: "Añadir o cambiar un destino necesita el inicio de sesión del panel",
    needsSignInReason:
      "Un destino decide a dónde van tus claves guardadas, así que palaia solo te deja añadir o cambiar uno después de iniciar sesión. Si no, cualquiera de tu red podría enviarlas a una dirección propia.",
    cancel: "Cancelar",
    saveNew: "Añadir destino de agente",
    saveEdit: "Guardar cambios",
    saving: "Guardando…",
    kind: "Qué tipo de agente",
    name: "Nombre",
    nameHint:
      "Cómo lo llaman las automatizaciones y las reglas de Telegram. Minúsculas, dígitos, - y _. No se puede cambiar después.",
    label: "Nombre visible",
    labelHint: "Un nombre más amable para las listas.",
    maxCalls: "Máximo de llamadas por hora",
    maxCallsHint:
      "Un límite de seguridad contra costes y bucles. Las llamadas por encima del límite se descartan.",
    nameRequired: "Ponle un nombre a este destino de agente.",
    nameInvalid:
      "Usa de 1 a 64 minúsculas, dígitos, - o _, empezando por una letra o un dígito.",
    callsInvalid: "El máximo de llamadas por hora debe ser un número entero de 1 a 1000.",
    required: (what: string) => `Rellena: ${what}.`,
    secretRequired: (what: string) => `Escribe el valor de: ${what}.`,
    numberInvalid: (what: string) => `${what} debe ser un número entero.`,

    secretStored: "Hay un valor guardado. Déjalo vacío para conservarlo.",
    secretName: "Guardado con el nombre",
    secretNameHint:
      "palaia guarda el valor en su almacén cifrado de secretos con este nombre y no lo vuelve a mostrar.",

    address: "Dirección",
    addressHint: "La dirección completa a la que envía palaia, empezando por https://.",
    addressIsSecret: "La propia dirección es un secreto",
    addressIsSecretHint:
      "Úsalo cuando la dirección contiene una clave. palaia la guarda y no la vuelve a mostrar.",
    addressSecret: "Dirección secreta",
    method: "Cómo enviar",
    headers: "Cabeceras adicionales",
    headersHint:
      "Líneas opcionales que se envían con cada llamada. Una cabecera que lleva una clave, como Authorization, debe guardarse como secreto.",
    addHeader: "Añadir una cabecera",
    removeHeader: "Quitar cabecera",
    headerName: "Nombre de la cabecera",
    headerKind: "El valor es",
    headerPlain: "Texto normal",
    headerSecret: "Un secreto",
    headerValue: "Valor",
    headerSecretValue: "Valor secreto",
    headerPrefix: "Texto antes del secreto",
    headerPrefixHint: "Por ejemplo «Bearer » con el espacio al final.",
    body: "Qué se envía",
    bodyHint:
      "{{text}} es el texto reenviado, {{source}} de dónde viene y {{id}} un id único. Déjalo vacío para una llamada que no envía nada.",
    contentType: "Tipo de contenido",
    contentTypeHint: "Normalmente application/json.",
    privateNetwork: "Permitir direcciones dentro de mi propia red",
    privateNetworkHint:
      "Desactivado por defecto, para que no se pueda apuntar palaia a tus sistemas internos por error.",
    retry: "Reintentar cuando una llamada falla",
    timeout: "Esperar como máximo (segundos)",
    timeoutHint: "De 1 a 120.",

    routine: "Rutina",
    routineHint: "Pega el id de la rutina (trig_…) o la dirección completa de su disparador de API.",
    routineToken: "Token de la rutina",
    routineTokenHint: "El token que acompaña al disparador de API de la rutina.",
    routineNote:
      "Cada llamada inicia una sesión nueva de la rutina. El prompt guardado de la rutina debe indicarle que actúe sobre el texto reenviado.",

    apiKey: "Clave de API de Anthropic",
    apiKeyHint: "Se usa para iniciar el agente.",
    agentId: "Agente",
    agentIdHint: "El id del agente (agent_…).",
    agentVersion: "Versión del agente",
    agentVersionHint: "Déjalo vacío para usar la última versión.",
    environmentId: "Entorno",
    environmentIdHint: "El id (env_…) del entorno en el que se ejecuta el agente.",
    sessions: "Sesiones",
    sessionId: "Sesión",
    sessionIdHint: "El id (sesn_…) de la sesión a la que enviar.",
    replyTimeout: "Esperar la respuesta (segundos)",
    replyTimeoutHint: "Cuánto espera palaia la respuesta del agente. De 30 a 3600.",

    trigger: "Disparador del agente",
    triggerHint:
      "Pega el id del disparador (agtch_…) o la dirección completa del disparador del canal de API del agente.",
    triggerToken: "Token del disparador",
    triggerTokenHint: "El token que acompaña al disparador.",
    chats: "Chats",
    chatKey: "Clave del chat",
    chatKeyHint: "Hasta 200 letras, dígitos o . _ : / @ -",
  },
  fr: {
    kindWord: lookup({
      http: "Service web",
      claude_routine: "Routine Claude",
      claude_managed_agent: "Claude Managed Agent",
      chatgpt_workspace_agent: "Agent d'espace de travail ChatGPT",
    }),
    kindHelp: lookup({
      http: "Tout service qui accepte une requête web : ton propre serveur, Zapier, n8n et similaires.",
      claude_routine: "Une routine Claude Code enregistrée que palaia lance par son déclencheur API.",
      claude_managed_agent: "Un agent que tu héberges avec Claude Managed Agents. Il peut répondre.",
      chatgpt_workspace_agent:
        "Un agent d'espace de travail ChatGPT que palaia lance par son canal API.",
    }),
    methodOption: lookup({
      POST: "Envoyer le texte (POST)",
      PUT: "Remplacer avec le texte (PUT)",
      PATCH: "Mettre à jour avec le texte (PATCH)",
      GET: "Appeler seulement l'adresse, rien envoyer (GET)",
    }),
    sessionOption: lookup({
      per_conversation: "Une session par conversation",
      new: "Une nouvelle session à chaque appel",
      fixed: "Une session fixe",
    }),
    chatOption: lookup({
      per_conversation: "Un chat par conversation",
      new: "Un nouveau chat à chaque appel",
      fixed: "Un chat fixe",
    }),
    retryNote: lookup({
      http: "palaia relance un appel échoué avec le même identifiant de requête (l'en-tête Idempotency-Key). Désactive les relances si le service agirait deux fois.",
      claude_routine:
        "palaia ne relance que si l'appel n'est certainement pas arrivé. Une relance lancerait une deuxième exécution.",
      claude_managed_agent:
        "palaia ne relance que si l'appel n'est certainement pas arrivé. Une relance lancerait une deuxième exécution.",
      chatgpt_workspace_agent:
        "palaia relance sans risque : l'appel porte un identifiant, l'agent ne s'exécute donc pas deux fois.",
    }),

    intro:
      "Les cibles d'agents sont les agents et services externes auxquels palaia peut confier du travail. Ajoutes-en une ici une fois, puis choisis-la dans une automatisation ou une règle Telegram.",
    featureOff: "Les cibles d'agents sont désactivées sur ce palaia",
    errorTitle: "Impossible de charger tes cibles d'agents",
    errorBody: "palaia n'a pas répondu avec la liste des cibles d'agents.",
    loading: "Chargement de tes cibles d'agents…",
    emptyTitle: "Pas encore de cible d'agent",
    emptyBody:
      "Ajoute l'agent ou le service auquel palaia doit confier du travail, par exemple une routine Claude ou un agent ChatGPT.",
    add: "Ajouter une cible d'agent",

    on: "Activée",
    off: "Désactivée",
    callsLimit: (count: number) => `Jusqu'à ${count} appels par heure`,
    testIt: "Tester",
    testing: "Test en cours…",
    edit: "Modifier",
    delete: "Supprimer",
    invalidTitle: "Cette cible n'est pas valide telle qu'elle est enregistrée",
    invalidBody: (problem: string) =>
      `palaia l'a désactivée et ne l'appelle plus tant que tu ne l'as pas modifiée et enregistrée à nouveau. ${problem}`,
    missingTitle: "Un secret enregistré manque",
    missingBody: (names: string) =>
      `palaia n'a pas de valeur enregistrée pour ${names}, donc les appels vers cette cible échouent. Modifie-la et saisis à nouveau la valeur.`,
    testOk: "Ça a marché.",
    testFailed: "Ça n'a pas marché.",
    openRun: "Ouvrir",
    theAnswer: "Sa réponse :",

    deleteTitle: (name: string) => `Supprimer ${name} ?`,
    deleteConfirm: "Supprimer la cible d'agent",
    deleteBody: "palaia cesse de lui confier du travail. Tu pourras la rajouter plus tard.",

    dialogNew: "Ajouter une cible d'agent",
    dialogEdit: (name: string) => `Modifier ${name}`,
    dialogDescription: "Indique où palaia envoie le travail et comment il s'identifie.",
    needsSignInTitle: "Ajouter ou modifier une cible demande la connexion au tableau de bord",
    needsSignInReason:
      "Une cible décide où vont tes clés enregistrées, donc palaia ne te laisse en ajouter ou en modifier une qu'une fois connecté. Sinon, n'importe qui sur ton réseau pourrait les envoyer à sa propre adresse.",
    cancel: "Annuler",
    saveNew: "Ajouter la cible d'agent",
    saveEdit: "Enregistrer les modifications",
    saving: "Enregistrement…",
    kind: "Quel type d'agent",
    name: "Nom",
    nameHint:
      "Comment les automatisations et les règles Telegram l'appellent. Minuscules, chiffres, - et _. Il ne peut plus être changé ensuite.",
    label: "Nom affiché",
    labelHint: "Un nom plus parlant pour les listes.",
    maxCalls: "Nombre maximal d'appels par heure",
    maxCallsHint:
      "Une limite de sécurité contre les coûts et les boucles. Les appels au-delà de la limite sont abandonnés.",
    nameRequired: "Donne un nom à cette cible d'agent.",
    nameInvalid:
      "Utilise de 1 à 64 minuscules, chiffres, - ou _, en commençant par une lettre ou un chiffre.",
    callsInvalid: "Le nombre maximal d'appels par heure doit être un entier de 1 à 1000.",
    required: (what: string) => `Remplis : ${what}.`,
    secretRequired: (what: string) => `Saisis la valeur de : ${what}.`,
    numberInvalid: (what: string) => `${what} doit être un nombre entier.`,

    secretStored: "Une valeur est enregistrée. Laisse vide pour la garder.",
    secretName: "Enregistré sous le nom",
    secretNameHint:
      "palaia conserve la valeur dans son stock de secrets chiffré sous ce nom et ne la montre plus jamais.",

    address: "Adresse",
    addressHint: "L'adresse complète à laquelle palaia envoie, en commençant par https://.",
    addressIsSecret: "L'adresse elle-même est un secret",
    addressIsSecretHint:
      "À utiliser quand l'adresse contient une clé. palaia l'enregistre et ne la montre plus jamais.",
    addressSecret: "Adresse secrète",
    method: "Comment envoyer",
    headers: "En-têtes supplémentaires",
    headersHint:
      "Lignes facultatives envoyées à chaque appel. Un en-tête qui porte une clé, comme Authorization, doit être enregistré comme secret.",
    addHeader: "Ajouter un en-tête",
    removeHeader: "Retirer l'en-tête",
    headerName: "Nom de l'en-tête",
    headerKind: "La valeur est",
    headerPlain: "Du texte simple",
    headerSecret: "Un secret",
    headerValue: "Valeur",
    headerSecretValue: "Valeur secrète",
    headerPrefix: "Texte avant le secret",
    headerPrefixHint: "Par exemple « Bearer » avec l'espace à la fin.",
    body: "Ce qui est envoyé",
    bodyHint:
      "{{text}} est le texte transmis, {{source}} d'où il vient et {{id}} un identifiant unique. Laisse vide pour un appel qui n'envoie rien.",
    contentType: "Type du contenu",
    contentTypeHint: "Le plus souvent application/json.",
    privateNetwork: "Autoriser les adresses de mon propre réseau",
    privateNetworkHint:
      "Désactivé par défaut, pour que palaia ne soit pas dirigé par erreur vers tes systèmes internes.",
    retry: "Réessayer quand un appel échoue",
    timeout: "Attendre au plus (secondes)",
    timeoutHint: "De 1 à 120.",

    routine: "Routine",
    routineHint:
      "Colle l'identifiant de la routine (trig_…) ou l'adresse complète de son déclencheur API.",
    routineToken: "Jeton de la routine",
    routineTokenHint: "Le jeton qui va avec le déclencheur API de la routine.",
    routineNote:
      "Chaque appel lance une nouvelle session de la routine. Le prompt enregistré de la routine doit lui dire d'agir sur le texte transmis.",

    apiKey: "Clé d'API Anthropic",
    apiKeyHint: "Sert à lancer l'agent.",
    agentId: "Agent",
    agentIdHint: "L'identifiant de l'agent (agent_…).",
    agentVersion: "Version de l'agent",
    agentVersionHint: "Laisse vide pour utiliser la dernière version.",
    environmentId: "Environnement",
    environmentIdHint: "L'identifiant (env_…) de l'environnement dans lequel l'agent s'exécute.",
    sessions: "Sessions",
    sessionId: "Session",
    sessionIdHint: "L'identifiant (sesn_…) de la session visée.",
    replyTimeout: "Attendre la réponse (secondes)",
    replyTimeoutHint: "Combien de temps palaia attend la réponse de l'agent. De 30 à 3600.",

    trigger: "Déclencheur de l'agent",
    triggerHint:
      "Colle l'identifiant du déclencheur (agtch_…) ou l'adresse complète du déclencheur depuis le canal API de l'agent.",
    triggerToken: "Jeton du déclencheur",
    triggerTokenHint: "Le jeton qui va avec le déclencheur.",
    chats: "Chats",
    chatKey: "Clé du chat",
    chatKeyHint: "Jusqu'à 200 lettres, chiffres ou . _ : / @ -",
  },
  it: {
    kindWord: lookup({
      http: "Servizio web",
      claude_routine: "Routine di Claude",
      claude_managed_agent: "Claude Managed Agent",
      chatgpt_workspace_agent: "Agente workspace di ChatGPT",
    }),
    kindHelp: lookup({
      http: "Qualsiasi servizio che accetta una richiesta web: il tuo server, Zapier, n8n e simili.",
      claude_routine: "Una routine di Claude Code salvata che palaia avvia con il suo trigger API.",
      claude_managed_agent: "Un agente che ospiti con Claude Managed Agents. Può rispondere.",
      chatgpt_workspace_agent:
        "Un agente workspace di ChatGPT che palaia avvia tramite il suo canale API.",
    }),
    methodOption: lookup({
      POST: "Invia il testo (POST)",
      PUT: "Sostituisci con il testo (PUT)",
      PATCH: "Aggiorna con il testo (PATCH)",
      GET: "Chiama solo l'indirizzo, non inviare nulla (GET)",
    }),
    sessionOption: lookup({
      per_conversation: "Una sessione per conversazione",
      new: "Una nuova sessione a ogni chiamata",
      fixed: "Una sessione fissa",
    }),
    chatOption: lookup({
      per_conversation: "Una chat per conversazione",
      new: "Una nuova chat a ogni chiamata",
      fixed: "Una chat fissa",
    }),
    retryNote: lookup({
      http: "palaia ritenta una chiamata fallita con lo stesso id di richiesta (l'intestazione Idempotency-Key). Disattiva i tentativi se il servizio agirebbe due volte.",
      claude_routine:
        "palaia ritenta solo quando la chiamata di sicuro non è arrivata. Un nuovo tentativo avvierebbe una seconda esecuzione.",
      claude_managed_agent:
        "palaia ritenta solo quando la chiamata di sicuro non è arrivata. Un nuovo tentativo avvierebbe una seconda esecuzione.",
      chatgpt_workspace_agent:
        "palaia ritenta senza rischi: la chiamata porta un id, quindi l'agente non viene eseguito due volte.",
    }),

    intro:
      "Le destinazioni agente sono gli agenti e i servizi esterni a cui palaia può passare lavoro. Aggiungine una qui una volta, poi sceglila in un'automazione o in una regola di Telegram.",
    featureOff: "Le destinazioni agente sono disattivate su questo palaia",
    errorTitle: "Impossibile caricare le tue destinazioni agente",
    errorBody: "palaia non ha risposto con l'elenco delle destinazioni agente.",
    loading: "Caricamento delle tue destinazioni agente…",
    emptyTitle: "Ancora nessuna destinazione agente",
    emptyBody:
      "Aggiungi l'agente o il servizio a cui palaia deve passare lavoro, per esempio una routine di Claude o un agente ChatGPT.",
    add: "Aggiungi destinazione agente",

    on: "Attiva",
    off: "Disattivata",
    callsLimit: (count: number) => `Fino a ${count} chiamate all'ora`,
    testIt: "Prova",
    testing: "Prova in corso…",
    edit: "Modifica",
    delete: "Elimina",
    invalidTitle: "Questa destinazione non è valida così come è salvata",
    invalidBody: (problem: string) =>
      `palaia l'ha spenta e non la chiama finché non la modifichi e la salvi di nuovo. ${problem}`,
    missingTitle: "Manca un segreto salvato",
    missingBody: (names: string) =>
      `palaia non ha un valore salvato per ${names}, quindi le chiamate a questa destinazione falliscono. Modificala e digita di nuovo il valore.`,
    testOk: "Ha funzionato.",
    testFailed: "Non ha funzionato.",
    openRun: "Apri",
    theAnswer: "La sua risposta:",

    deleteTitle: (name: string) => `Eliminare ${name}?`,
    deleteConfirm: "Elimina destinazione agente",
    deleteBody: "palaia smette di passarle lavoro. Potrai aggiungerla di nuovo più tardi.",

    dialogNew: "Aggiungi una destinazione agente",
    dialogEdit: (name: string) => `Modifica ${name}`,
    dialogDescription: "Indica dove palaia invia il lavoro e come accede.",
    needsSignInTitle: "Aggiungere o modificare una destinazione richiede l'accesso alla dashboard",
    needsSignInReason:
      "Una destinazione decide dove vanno le tue chiavi salvate, quindi palaia ti lascia aggiungerne o modificarne una solo dopo che hai effettuato l'accesso. Altrimenti chiunque sulla tua rete potrebbe inviarle a un proprio indirizzo.",
    cancel: "Annulla",
    saveNew: "Aggiungi destinazione agente",
    saveEdit: "Salva le modifiche",
    saving: "Salvataggio…",
    kind: "Che tipo di agente",
    name: "Nome",
    nameHint:
      "Come la chiamano le automazioni e le regole di Telegram. Lettere minuscole, cifre, - e _. Non si può cambiare dopo.",
    label: "Nome visualizzato",
    labelHint: "Un nome più amichevole per gli elenchi.",
    maxCalls: "Massimo di chiamate all'ora",
    maxCallsHint:
      "Un limite di sicurezza contro costi e cicli. Le chiamate oltre il limite vengono scartate.",
    nameRequired: "Dai un nome a questa destinazione agente.",
    nameInvalid:
      "Usa da 1 a 64 lettere minuscole, cifre, - o _, iniziando con una lettera o una cifra.",
    callsInvalid: "Il massimo di chiamate all'ora deve essere un numero intero da 1 a 1000.",
    required: (what: string) => `Compila: ${what}.`,
    secretRequired: (what: string) => `Digita il valore per: ${what}.`,
    numberInvalid: (what: string) => `${what} deve essere un numero intero.`,

    secretStored: "Un valore è salvato. Lascia vuoto per tenerlo.",
    secretName: "Salvato con il nome",
    secretNameHint:
      "palaia conserva il valore nel suo archivio cifrato dei segreti con questo nome e non lo mostra più.",

    address: "Indirizzo",
    addressHint: "L'indirizzo completo a cui palaia invia, che inizia con https://.",
    addressIsSecret: "L'indirizzo stesso è un segreto",
    addressIsSecretHint:
      "Usalo quando l'indirizzo contiene una chiave. palaia lo salva e non lo mostra più.",
    addressSecret: "Indirizzo segreto",
    method: "Come inviare",
    headers: "Intestazioni aggiuntive",
    headersHint:
      "Righe facoltative inviate a ogni chiamata. Un'intestazione che porta una chiave, come Authorization, va salvata come segreto.",
    addHeader: "Aggiungi un'intestazione",
    removeHeader: "Rimuovi intestazione",
    headerName: "Nome dell'intestazione",
    headerKind: "Il valore è",
    headerPlain: "Testo semplice",
    headerSecret: "Un segreto",
    headerValue: "Valore",
    headerSecretValue: "Valore segreto",
    headerPrefix: "Testo prima del segreto",
    headerPrefixHint: "Per esempio «Bearer » con lo spazio alla fine.",
    body: "Cosa si invia",
    bodyHint:
      "{{text}} è il testo inoltrato, {{source}} da dove viene e {{id}} un id univoco. Lascia vuoto per una chiamata che non invia nulla.",
    contentType: "Tipo di contenuto",
    contentTypeHint: "Di solito application/json.",
    privateNetwork: "Consenti indirizzi nella mia rete",
    privateNetworkHint:
      "Disattivato di default, così palaia non può essere puntato per errore sui tuoi sistemi interni.",
    retry: "Riprova quando una chiamata fallisce",
    timeout: "Attendi al massimo (secondi)",
    timeoutHint: "Da 1 a 120.",

    routine: "Routine",
    routineHint: "Incolla l'id della routine (trig_…) o l'indirizzo completo del suo trigger API.",
    routineToken: "Token della routine",
    routineTokenHint: "Il token che accompagna il trigger API della routine.",
    routineNote:
      "Ogni chiamata avvia una nuova sessione della routine. Il prompt salvato della routine deve dirle di agire sul testo inoltrato.",

    apiKey: "Chiave API di Anthropic",
    apiKeyHint: "Serve per avviare l'agente.",
    agentId: "Agente",
    agentIdHint: "L'id dell'agente (agent_…).",
    agentVersion: "Versione dell'agente",
    agentVersionHint: "Lascia vuoto per usare l'ultima versione.",
    environmentId: "Ambiente",
    environmentIdHint: "L'id (env_…) dell'ambiente in cui gira l'agente.",
    sessions: "Sessioni",
    sessionId: "Sessione",
    sessionIdHint: "L'id (sesn_…) della sessione a cui inviare.",
    replyTimeout: "Attendi la risposta (secondi)",
    replyTimeoutHint: "Quanto palaia attende la risposta dell'agente. Da 30 a 3600.",

    trigger: "Trigger dell'agente",
    triggerHint:
      "Incolla l'id del trigger (agtch_…) o l'indirizzo completo del trigger dal canale API dell'agente.",
    triggerToken: "Token del trigger",
    triggerTokenHint: "Il token che accompagna il trigger.",
    chats: "Chat",
    chatKey: "Chiave della chat",
    chatKeyHint: "Fino a 200 lettere, cifre o . _ : / @ -",
  },
});
