/**
 * Settings › Credentials (SPEC-705), in English, German, Spanish, French and
 * Italian — see `lib/i18n.ts`. What the hub sends (a kind's name and
 * description, a field's label, an API error) stays as it comes; so do
 * example values and HTTP methods.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../lib/i18n";

const OUTCOME_EN: Record<string, string> = {
  not_granted: "not allowed for this caller",
  no_binding: "not an address it may be sent to",
  ambiguous: "more than one credential fits",
  rule_blocked: "blocked by a rule",
  daily_limit: "today's limit is used up",
  paused: "paused",
  too_large: "too large",
  upstream_unreachable: "the service did not answer",
  upstream_tls: "the service's certificate was not valid",
  no_value: "no value entered yet",
  not_found: "no such credential",
  unauthenticated: "the device is not signed in",
};

const OUTCOME_DE: Record<string, string> = {
  not_granted: "für diesen Aufrufer nicht erlaubt",
  no_binding: "keine Adresse, an die es gesendet werden darf",
  ambiguous: "mehrere Zugangsdaten passen",
  rule_blocked: "durch eine Regel blockiert",
  daily_limit: "das heutige Limit ist aufgebraucht",
  paused: "pausiert",
  too_large: "zu groß",
  upstream_unreachable: "der Dienst hat nicht geantwortet",
  upstream_tls: "das Zertifikat des Dienstes war ungültig",
  no_value: "noch kein Wert eingegeben",
  not_found: "keine solchen Zugangsdaten",
  unauthenticated: "das Gerät ist nicht angemeldet",
};

const OUTCOME_ES: Record<string, string> = {
  not_granted: "no permitido para este solicitante",
  no_binding: "no es una dirección a la que se pueda enviar",
  ambiguous: "encaja más de una credencial",
  rule_blocked: "bloqueado por una regla",
  daily_limit: "se agotó el límite de hoy",
  paused: "en pausa",
  too_large: "demasiado grande",
  upstream_unreachable: "el servicio no respondió",
  upstream_tls: "el certificado del servicio no era válido",
  no_value: "aún no se ha introducido ningún valor",
  not_found: "no existe esa credencial",
  unauthenticated: "el dispositivo no ha iniciado sesión",
};

const OUTCOME_FR: Record<string, string> = {
  not_granted: "non autorisé pour cet appelant",
  no_binding: "pas une adresse à laquelle il peut être envoyé",
  ambiguous: "plus d'un identifiant correspond",
  rule_blocked: "bloqué par une règle",
  daily_limit: "la limite du jour est atteinte",
  paused: "en pause",
  too_large: "trop volumineux",
  upstream_unreachable: "le service n'a pas répondu",
  upstream_tls: "le certificat du service n'était pas valide",
  no_value: "aucune valeur saisie pour l'instant",
  not_found: "aucun identifiant de ce nom",
  unauthenticated: "l'appareil n'est pas connecté",
};

const OUTCOME_IT: Record<string, string> = {
  not_granted: "non consentito per questo chiamante",
  no_binding: "non è un indirizzo a cui può essere inviata",
  ambiguous: "corrisponde più di una credenziale",
  rule_blocked: "bloccato da una regola",
  daily_limit: "il limite di oggi è esaurito",
  paused: "in pausa",
  too_large: "troppo grande",
  upstream_unreachable: "il servizio non ha risposto",
  upstream_tls: "il certificato del servizio non era valido",
  no_value: "nessun valore ancora inserito",
  not_found: "nessuna credenziale di questo tipo",
  unauthenticated: "il dispositivo non ha effettuato l'accesso",
};

export const credentialsMessages = defineMessages("credentials", {
  en: {
    title: "Credentials",
    description: "API keys and tokens your AI apps and devices can use without ever seeing them.",
    cancel: "Cancel",
    save: "Save",
    saved: "Saved.",
    remove: "Remove",

    // Relative times (the page's own words; `formatRelative` is English only).
    relLess: "less than a minute",
    relMin: (n: number) => `${n} min`,
    relHour: (n: number) => `${n} h`,
    relDay: (n: number) => `${n} d`,
    relFuture: (amount: string) => `in ${amount}`,
    relPast: (amount: string) => `${amount} ago`,

    // State of a credential
    stateNeedsValue: "Needs its value",
    statePaused: "Paused",
    stateNobody: "Nobody may use it",
    stateReady: "Ready",
    outcome: (reason: string) => OUTCOME_EN[reason] ?? reason,

    // Add a credential
    addCredential: "Add a credential",
    addDescription: "You enter the key itself in the next step. It is never shown again.",
    continue: "Continue",
    kind: "Kind",
    kindAria: "Kind of credential",
    name: "Name",
    nameHint:
      "Lowercase letters, digits and -. Agents use it to pick this credential. Can't be changed later.",
    purpose: "What it is for",
    purposeExample: "Create and read GitHub issues",
    purposeHint: "Shown to your AI apps, so they pick the right one.",
    hosts: "Where it may be sent",
    hostsHint:
      "The exact address of the service, without https://. Several: separate with commas. It is never sent anywhere else.",
    headerName: "Header name",
    headerHint: "The header the service expects the key in, as its documentation names it.",
    queryParam: "Query parameter name",
    queryParamAddHint:
      "The name the service expects the key under in the address, as its documentation names it, like api_key in ?api_key=…",
    envVars: "Environment variables",
    envHint:
      "Where programs on your devices look for this key. They get a stand-in value; palaia puts the real key in on the way out.",

    // The key
    keyTitle: "The key",
    keyDescription: "Write-only: you can replace it, never read it.",
    newValueSaved: "New value saved.",
    valueSaved: "Value saved.",
    enteredAgo: (when: string) =>
      `Entered ${when}. It is never shown again; to change it, enter a new one.`,
    notEntered:
      "Not entered yet. Paste it from the service's settings page; it is stored encrypted and never shown again.",
    replaceValue: "Replace value",
    saveValue: "Save value",

    // Who may use it
    whoTitle: "Who may use it",
    whoSaved: "Saved who may use it.",
    nobodyUntilChosen:
      "Nobody may use a new credential until you choose. Those you pick can use it, but never see it.",
    devices: "Devices",
    devicesHint: "Computers you signed in to palaia, for scripts and command-line tools.",
    noDevices: (link: ReactNode) => <>No device is signed in yet. {link}.</>,
    addDevice: "Add a device",
    connections: "AI app connections",
    connectionsHint: "They get two tools: one to see this credential, one to call the service with it.",
    noConnections: "No AI app connection yet.",

    // Rules
    rulesTitle: "Rules",
    rulesSaved: "Rules saved.",
    rulesIntro:
      "Without rules, every request to its addresses is allowed. The most specific rule decides.",
    noRules: "No rules.",
    ruleWhat: (method: string, path: string) =>
      `${method === "*" ? "Any request" : method} to ${path}`,
    ruleBlocked: (what: string) => `${what}: blocked`,
    ruleLimit: (what: string, perDay: number | null, used: number) =>
      `${what}: up to ${perDay} a day (${used} today)`,
    ruleAllowed: (what: string) => `${what}: allowed`,
    request: "Request",
    anyMethod: "Any",
    pathStartsWith: "Path starts with",
    ruleActionAria: "What the rule does",
    actionBlock: "Block",
    actionLimit: "Limit per day",
    actionAllow: "Allow",
    requestsPerDay: "Requests per day",
    addRule: "Add rule",

    // Where it goes
    whereTitle: "Where it goes",
    pathsLabel: "Only these paths",
    pathsHint: "/ means every path. For example /v1/ allows only addresses below /v1/.",
    hostsExactHint: "Exact addresses, separated by commas. Only over https.",
    ownNetwork: "The service runs on my own network",
    ownNetworkConsequence:
      "Off, palaia never sends this key to an address on a private network (your home or office network, a VPN or tailnet), even if the service's name points there. Turn it on only for a service you run yourself.",
    queryParamHint: "The key goes into this parameter of the address.",
    programsRead: "Programs read it from",
    programsHint: "On your devices these hold a stand-in, never the key.",

    // The credential as a whole
    pausedLabel: "Paused",
    pausedConsequence: "While paused, every request with it is refused. Nothing else changes.",
    removeCredential: "Remove credential",
    removed: (name: string) => `Removed ${name}.`,
    removeTitle: (name: string) => `Remove ${name}?`,
    removeText:
      "Everything that uses it stops working. The key is deleted from palaia; it stays valid at the service until you revoke it there.",

    // The journal
    colWhen: "When",
    colCredential: "Credential",
    colWho: "Who",
    colRequest: "Request",
    colResult: "Result",
    deviceCaller: (name: string) => `Device ${name}`,
    journalEmpty: "Nothing used a credential yet.",
    journalCaption: "Recent uses of your credentials",
    recentUses: "Recent uses",
    recentDescription: "Who used which credential, for what. Never what was sent or received.",

    // The screen
    needsSignInTitle: "Credentials need dashboard sign-in",
    needsSignInReason:
      "Who may use your API keys is decided here, so palaia only offers this after you sign in. Otherwise anyone on your network could change it.",
    loadFailed: "Could not load your credentials",
    backupFirstTitle: "Set a backup password first",
    backupFirstAction: "Set a backup password",
    backupFirstText:
      "Once palaia keeps credentials, every backup is encrypted with this password, so a copied backup cannot give them away.",
    grantAgainTitle: "Grant these credentials again",
    grantAgainText:
      "They were granted to AI-app connections that were deleted or created anew since, so those connections cannot use them. Open each one, choose who may use it and save.",
    emptyText: "No credentials yet. Add the API key of a service once, and every AI app and device you allow can use it.",
    howItWorks: "How it works",
  },
  de: {
    title: "Zugangsdaten",
    description:
      "API-Schlüssel und Tokens, die deine KI-Apps und Geräte nutzen können, ohne sie je zu sehen.",
    cancel: "Abbrechen",
    save: "Speichern",
    saved: "Gespeichert.",
    remove: "Entfernen",

    relLess: "weniger als einer Minute",
    relMin: (n: number) => `${n} Min.`,
    relHour: (n: number) => `${n} Std.`,
    relDay: (n: number) => `${n} ${n === 1 ? "Tag" : "Tagen"}`,
    relFuture: (amount: string) => `in ${amount}`,
    relPast: (amount: string) => `vor ${amount}`,

    stateNeedsValue: "Braucht noch den Wert",
    statePaused: "Pausiert",
    stateNobody: "Niemand darf sie nutzen",
    stateReady: "Bereit",
    outcome: (reason: string) => OUTCOME_DE[reason] ?? reason,

    addCredential: "Zugangsdaten hinzufügen",
    addDescription:
      "Den Schlüssel selbst gibst du im nächsten Schritt ein. Er wird nie wieder angezeigt.",
    continue: "Weiter",
    kind: "Art",
    kindAria: "Art der Zugangsdaten",
    name: "Name",
    nameHint:
      "Kleinbuchstaben, Ziffern und -. Agenten wählen die Zugangsdaten damit aus. Lässt sich später nicht ändern.",
    purpose: "Wofür sie sind",
    purposeExample: "GitHub-Issues anlegen und lesen",
    purposeHint: "Wird deinen KI-Apps angezeigt, damit sie die richtigen auswählen.",
    hosts: "Wohin sie gesendet werden dürfen",
    hostsHint:
      "Die genaue Adresse des Dienstes, ohne https://. Mehrere: mit Kommas trennen. Sie werden nirgendwo sonst hingeschickt.",
    headerName: "Name des Headers",
    headerHint: "Der Header, in dem der Dienst den Schlüssel erwartet, so wie ihn seine Doku nennt.",
    queryParam: "Name des Query-Parameters",
    queryParamAddHint:
      "Der Name, unter dem der Dienst den Schlüssel in der Adresse erwartet, so wie ihn seine Doku nennt, etwa api_key in ?api_key=…",
    envVars: "Umgebungsvariablen",
    envHint:
      "Wo Programme auf deinen Geräten nach diesem Schlüssel suchen. Sie bekommen einen Platzhalter; palaia setzt den echten Schlüssel erst auf dem Weg nach draußen ein.",

    keyTitle: "Der Schlüssel",
    keyDescription: "Nur schreibbar: Du kannst ihn ersetzen, aber nie lesen.",
    newValueSaved: "Neuer Wert gespeichert.",
    valueSaved: "Wert gespeichert.",
    enteredAgo: (when: string) =>
      `Eingegeben ${when}. Er wird nie wieder angezeigt; um ihn zu ändern, gib einen neuen ein.`,
    notEntered:
      "Noch nicht eingegeben. Füge ihn von der Einstellungsseite des Dienstes ein; er wird verschlüsselt gespeichert und nie wieder angezeigt.",
    replaceValue: "Wert ersetzen",
    saveValue: "Wert speichern",

    whoTitle: "Wer sie nutzen darf",
    whoSaved: "Gespeichert, wer sie nutzen darf.",
    nobodyUntilChosen:
      "Niemand darf neue Zugangsdaten nutzen, bis du es festlegst. Wen du auswählst, darf sie nutzen, sieht sie aber nie.",
    devices: "Geräte",
    devicesHint:
      "Computer, die du bei palaia angemeldet hast, für Skripte und Kommandozeilen-Tools.",
    noDevices: (link: ReactNode) => <>Noch kein Gerät angemeldet. {link}.</>,
    addDevice: "Gerät hinzufügen",
    connections: "Verbindungen von KI-Apps",
    connectionsHint:
      "Sie bekommen zwei Tools: eins, um diese Zugangsdaten zu sehen, eins, um den Dienst damit aufzurufen.",
    noConnections: "Noch keine Verbindung einer KI-App.",

    rulesTitle: "Regeln",
    rulesSaved: "Regeln gespeichert.",
    rulesIntro:
      "Ohne Regeln ist jede Anfrage an die Adressen erlaubt. Die genaueste Regel entscheidet.",
    noRules: "Keine Regeln.",
    ruleWhat: (method: string, path: string) =>
      `${method === "*" ? "Jede Anfrage" : method} an ${path}`,
    ruleBlocked: (what: string) => `${what}: blockiert`,
    ruleLimit: (what: string, perDay: number | null, used: number) =>
      `${what}: bis zu ${perDay} pro Tag (${used} heute)`,
    ruleAllowed: (what: string) => `${what}: erlaubt`,
    request: "Anfrage",
    anyMethod: "Beliebig",
    pathStartsWith: "Pfad beginnt mit",
    ruleActionAria: "Was die Regel tut",
    actionBlock: "Blockieren",
    actionLimit: "Pro Tag begrenzen",
    actionAllow: "Erlauben",
    requestsPerDay: "Anfragen pro Tag",
    addRule: "Regel hinzufügen",

    whereTitle: "Wohin sie geht",
    pathsLabel: "Nur diese Pfade",
    pathsHint: "/ steht für jeden Pfad. Zum Beispiel erlaubt /v1/ nur Adressen unterhalb von /v1/.",
    hostsExactHint: "Genaue Adressen, mit Kommas getrennt. Nur über https.",
    ownNetwork: "Der Dienst läuft in meinem eigenen Netzwerk",
    ownNetworkConsequence:
      "Aus: palaia sendet diesen Schlüssel nie an eine Adresse in einem privaten Netzwerk (dein Heim- oder Firmennetz, ein VPN oder Tailnet), auch wenn der Name des Dienstes dorthin zeigt. Schalte es nur für einen Dienst ein, den du selbst betreibst.",
    queryParamHint: "Der Schlüssel kommt in diesen Parameter der Adresse.",
    programsRead: "Programme lesen ihn aus",
    programsHint: "Auf deinen Geräten steht dort ein Platzhalter, nie der Schlüssel.",

    pausedLabel: "Pausiert",
    pausedConsequence:
      "Solange sie pausiert sind, wird jede Anfrage damit abgelehnt. Sonst ändert sich nichts.",
    removeCredential: "Zugangsdaten entfernen",
    removed: (name: string) => `${name} entfernt.`,
    removeTitle: (name: string) => `${name} entfernen?`,
    removeText:
      "Alles, was sie nutzt, funktioniert nicht mehr. Der Schlüssel wird aus palaia gelöscht; beim Dienst bleibt er gültig, bis du ihn dort widerrufst.",

    colWhen: "Wann",
    colCredential: "Zugangsdaten",
    colWho: "Wer",
    colRequest: "Anfrage",
    colResult: "Ergebnis",
    deviceCaller: (name: string) => `Gerät ${name}`,
    journalEmpty: "Noch hat nichts Zugangsdaten genutzt.",
    journalCaption: "Letzte Nutzungen deiner Zugangsdaten",
    recentUses: "Letzte Nutzungen",
    recentDescription: "Wer welche Zugangsdaten wofür genutzt hat. Nie, was gesendet oder empfangen wurde.",

    needsSignInTitle: "Zugangsdaten brauchen die Dashboard-Anmeldung",
    needsSignInReason:
      "Wer deine API-Schlüssel nutzen darf, wird hier festgelegt, deshalb bietet palaia das erst nach der Anmeldung an. Sonst könnte jeder in deinem Netzwerk es ändern.",
    loadFailed: "Deine Zugangsdaten konnten nicht geladen werden",
    backupFirstTitle: "Lege zuerst ein Backup-Passwort fest",
    backupFirstAction: "Backup-Passwort festlegen",
    backupFirstText:
      "Sobald palaia Zugangsdaten aufbewahrt, wird jedes Backup mit diesem Passwort verschlüsselt, damit ein kopiertes Backup sie nicht verrät.",
    grantAgainTitle: "Erteile diese Zugangsdaten noch einmal",
    grantAgainText:
      "Sie wurden Verbindungen von KI-Apps erteilt, die inzwischen gelöscht oder neu angelegt wurden, deshalb können diese Verbindungen sie nicht nutzen. Öffne jede einzelne, lege fest, wer sie nutzen darf, und speichere.",
    emptyText:
      "Noch keine Zugangsdaten. Füge den API-Schlüssel eines Dienstes einmal hinzu, und jede KI-App und jedes Gerät, das du zulässt, kann ihn nutzen.",
    howItWorks: "So funktioniert es",
  },
  es: {
    title: "Credenciales",
    description:
      "Claves de API y tokens que tus apps de IA y dispositivos pueden usar sin llegar a verlos.",
    cancel: "Cancelar",
    save: "Guardar",
    saved: "Guardado.",
    remove: "Quitar",

    relLess: "menos de un minuto",
    relMin: (n: number) => `${n} min`,
    relHour: (n: number) => `${n} h`,
    relDay: (n: number) => `${n} d`,
    relFuture: (amount: string) => `dentro de ${amount}`,
    relPast: (amount: string) => `hace ${amount}`,

    stateNeedsValue: "Falta su valor",
    statePaused: "En pausa",
    stateNobody: "Nadie puede usarla",
    stateReady: "Lista",
    outcome: (reason: string) => OUTCOME_ES[reason] ?? reason,

    addCredential: "Añadir una credencial",
    addDescription: "La clave en sí la introduces en el siguiente paso. No se vuelve a mostrar.",
    continue: "Continuar",
    kind: "Tipo",
    kindAria: "Tipo de credencial",
    name: "Nombre",
    nameHint:
      "Letras minúsculas, dígitos y -. Los agentes lo usan para elegir esta credencial. No se puede cambiar después.",
    purpose: "Para qué sirve",
    purposeExample: "Crear y leer issues de GitHub",
    purposeHint: "Se muestra a tus apps de IA, para que elijan la correcta.",
    hosts: "A dónde se puede enviar",
    hostsHint:
      "La dirección exacta del servicio, sin https://. Varias: sepáralas con comas. Nunca se envía a ningún otro sitio.",
    headerName: "Nombre de la cabecera",
    headerHint: "La cabecera en la que el servicio espera la clave, tal como la llama su documentación.",
    queryParam: "Nombre del parámetro de consulta",
    queryParamAddHint:
      "El nombre con el que el servicio espera la clave en la dirección, tal como lo llama su documentación, como api_key en ?api_key=…",
    envVars: "Variables de entorno",
    envHint:
      "Dónde buscan esta clave los programas de tus dispositivos. Reciben un valor de relleno; palaia pone la clave real al enviarla.",

    keyTitle: "La clave",
    keyDescription: "Solo escritura: puedes reemplazarla, nunca leerla.",
    newValueSaved: "Nuevo valor guardado.",
    valueSaved: "Valor guardado.",
    enteredAgo: (when: string) =>
      `Introducida ${when}. No se vuelve a mostrar; para cambiarla, introduce una nueva.`,
    notEntered:
      "Aún no introducida. Pégala desde la página de ajustes del servicio; se guarda cifrada y no se vuelve a mostrar.",
    replaceValue: "Reemplazar valor",
    saveValue: "Guardar valor",

    whoTitle: "Quién puede usarla",
    whoSaved: "Guardado quién puede usarla.",
    nobodyUntilChosen:
      "Nadie puede usar una credencial nueva hasta que elijas. Los que elijas pueden usarla, pero nunca verla.",
    devices: "Dispositivos",
    devicesHint:
      "Ordenadores en los que iniciaste sesión en palaia, para scripts y herramientas de línea de comandos.",
    noDevices: (link: ReactNode) => <>Aún no hay ningún dispositivo con sesión iniciada. {link}.</>,
    addDevice: "Añadir un dispositivo",
    connections: "Conexiones de apps de IA",
    connectionsHint:
      "Reciben dos herramientas: una para ver esta credencial y otra para llamar al servicio con ella.",
    noConnections: "Aún no hay ninguna conexión de app de IA.",

    rulesTitle: "Reglas",
    rulesSaved: "Reglas guardadas.",
    rulesIntro:
      "Sin reglas, se permite cualquier solicitud a sus direcciones. Decide la regla más específica.",
    noRules: "Sin reglas.",
    ruleWhat: (method: string, path: string) =>
      `${method === "*" ? "Cualquier solicitud" : method} a ${path}`,
    ruleBlocked: (what: string) => `${what}: bloqueada`,
    ruleLimit: (what: string, perDay: number | null, used: number) =>
      `${what}: hasta ${perDay} al día (${used} hoy)`,
    ruleAllowed: (what: string) => `${what}: permitida`,
    request: "Solicitud",
    anyMethod: "Cualquiera",
    pathStartsWith: "La ruta empieza por",
    ruleActionAria: "Qué hace la regla",
    actionBlock: "Bloquear",
    actionLimit: "Limitar por día",
    actionAllow: "Permitir",
    requestsPerDay: "Solicitudes por día",
    addRule: "Añadir regla",

    whereTitle: "A dónde va",
    pathsLabel: "Solo estas rutas",
    pathsHint: "/ significa todas las rutas. Por ejemplo, /v1/ solo permite direcciones por debajo de /v1/.",
    hostsExactHint: "Direcciones exactas, separadas por comas. Solo por https.",
    ownNetwork: "El servicio funciona en mi propia red",
    ownNetworkConsequence:
      "Desactivado, palaia nunca envía esta clave a una dirección de una red privada (la red de tu casa u oficina, una VPN o una tailnet), aunque el nombre del servicio apunte allí. Actívalo solo para un servicio que ejecutes tú.",
    queryParamHint: "La clave va en este parámetro de la dirección.",
    programsRead: "Los programas la leen de",
    programsHint: "En tus dispositivos contienen un valor de relleno, nunca la clave.",

    pausedLabel: "En pausa",
    pausedConsequence:
      "Mientras esté en pausa, se rechaza toda solicitud con ella. Nada más cambia.",
    removeCredential: "Quitar credencial",
    removed: (name: string) => `${name} quitada.`,
    removeTitle: (name: string) => `¿Quitar ${name}?`,
    removeText:
      "Todo lo que la usa deja de funcionar. La clave se borra de palaia; sigue siendo válida en el servicio hasta que la revoques allí.",

    colWhen: "Cuándo",
    colCredential: "Credencial",
    colWho: "Quién",
    colRequest: "Solicitud",
    colResult: "Resultado",
    deviceCaller: (name: string) => `Dispositivo ${name}`,
    journalEmpty: "Nada ha usado todavía una credencial.",
    journalCaption: "Usos recientes de tus credenciales",
    recentUses: "Usos recientes",
    recentDescription: "Quién usó qué credencial y para qué. Nunca lo que se envió o recibió.",

    needsSignInTitle: "Las credenciales necesitan el inicio de sesión del panel",
    needsSignInReason:
      "Aquí se decide quién puede usar tus claves de API, así que palaia solo ofrece esto después de iniciar sesión. Si no, cualquiera de tu red podría cambiarlo.",
    loadFailed: "No se pudieron cargar tus credenciales",
    backupFirstTitle: "Establece primero una contraseña de copia de seguridad",
    backupFirstAction: "Establecer contraseña de copia de seguridad",
    backupFirstText:
      "Cuando palaia guarde credenciales, cada copia de seguridad se cifrará con esta contraseña, para que una copia copiada no las revele.",
    grantAgainTitle: "Concede de nuevo estas credenciales",
    grantAgainText:
      "Se concedieron a conexiones de apps de IA que se han borrado o creado de nuevo desde entonces, así que esas conexiones no pueden usarlas. Abre cada una, elige quién puede usarla y guarda.",
    emptyText:
      "Aún no hay credenciales. Añade una vez la clave de API de un servicio y cada app de IA y dispositivo que permitas podrá usarla.",
    howItWorks: "Cómo funciona",
  },
  fr: {
    title: "Identifiants",
    description:
      "Clés d'API et jetons que tes apps d'IA et tes appareils peuvent utiliser sans jamais les voir.",
    cancel: "Annuler",
    save: "Enregistrer",
    saved: "Enregistré.",
    remove: "Retirer",

    relLess: "moins d'une minute",
    relMin: (n: number) => `${n} min`,
    relHour: (n: number) => `${n} h`,
    relDay: (n: number) => `${n} j`,
    relFuture: (amount: string) => `dans ${amount}`,
    relPast: (amount: string) => `il y a ${amount}`,

    stateNeedsValue: "Il manque sa valeur",
    statePaused: "En pause",
    stateNobody: "Personne ne peut l'utiliser",
    stateReady: "Prêt",
    outcome: (reason: string) => OUTCOME_FR[reason] ?? reason,

    addCredential: "Ajouter un identifiant",
    addDescription: "Tu saisis la clé elle-même à l'étape suivante. Elle n'est plus jamais affichée.",
    continue: "Continuer",
    kind: "Type",
    kindAria: "Type d'identifiant",
    name: "Nom",
    nameHint:
      "Lettres minuscules, chiffres et -. Les agents s'en servent pour choisir cet identifiant. Impossible à changer ensuite.",
    purpose: "À quoi il sert",
    purposeExample: "Créer et lire des issues GitHub",
    purposeHint: "Montré à tes apps d'IA, pour qu'elles choisissent le bon.",
    hosts: "Où il peut être envoyé",
    hostsHint:
      "L'adresse exacte du service, sans https://. Plusieurs : sépare-les par des virgules. Il n'est jamais envoyé ailleurs.",
    headerName: "Nom de l'en-tête",
    headerHint: "L'en-tête dans lequel le service attend la clé, tel que sa documentation le nomme.",
    queryParam: "Nom du paramètre d'URL",
    queryParamAddHint:
      "Le nom sous lequel le service attend la clé dans l'adresse, tel que sa documentation le nomme, comme api_key dans ?api_key=…",
    envVars: "Variables d'environnement",
    envHint:
      "Où les programmes de tes appareils cherchent cette clé. Ils reçoivent une valeur de remplacement ; palaia met la vraie clé au moment de l'envoi.",

    keyTitle: "La clé",
    keyDescription: "En écriture seule : tu peux la remplacer, jamais la lire.",
    newValueSaved: "Nouvelle valeur enregistrée.",
    valueSaved: "Valeur enregistrée.",
    enteredAgo: (when: string) =>
      `Saisie ${when}. Elle n'est plus jamais affichée ; pour la changer, saisis-en une nouvelle.`,
    notEntered:
      "Pas encore saisie. Colle-la depuis la page de réglages du service ; elle est stockée chiffrée et n'est plus jamais affichée.",
    replaceValue: "Remplacer la valeur",
    saveValue: "Enregistrer la valeur",

    whoTitle: "Qui peut l'utiliser",
    whoSaved: "Enregistré : qui peut l'utiliser.",
    nobodyUntilChosen:
      "Personne ne peut utiliser un nouvel identifiant tant que tu n'as pas choisi. Ceux que tu choisis peuvent l'utiliser, mais ne le voient jamais.",
    devices: "Appareils",
    devicesHint:
      "Les ordinateurs sur lesquels tu t'es connecté à palaia, pour les scripts et les outils en ligne de commande.",
    noDevices: (link: ReactNode) => <>Aucun appareil n'est encore connecté. {link}.</>,
    addDevice: "Ajouter un appareil",
    connections: "Connexions d'apps d'IA",
    connectionsHint:
      "Elles reçoivent deux outils : un pour voir cet identifiant, un pour appeler le service avec lui.",
    noConnections: "Aucune connexion d'app d'IA pour l'instant.",

    rulesTitle: "Règles",
    rulesSaved: "Règles enregistrées.",
    rulesIntro:
      "Sans règles, toute requête vers ses adresses est autorisée. La règle la plus précise décide.",
    noRules: "Aucune règle.",
    ruleWhat: (method: string, path: string) =>
      `${method === "*" ? "Toute requête" : method} vers ${path}`,
    ruleBlocked: (what: string) => `${what} : bloquée`,
    ruleLimit: (what: string, perDay: number | null, used: number) =>
      `${what} : jusqu'à ${perDay} par jour (${used} aujourd'hui)`,
    ruleAllowed: (what: string) => `${what} : autorisée`,
    request: "Requête",
    anyMethod: "Toutes",
    pathStartsWith: "Le chemin commence par",
    ruleActionAria: "Ce que fait la règle",
    actionBlock: "Bloquer",
    actionLimit: "Limiter par jour",
    actionAllow: "Autoriser",
    requestsPerDay: "Requêtes par jour",
    addRule: "Ajouter la règle",

    whereTitle: "Où il va",
    pathsLabel: "Uniquement ces chemins",
    pathsHint: "/ signifie tous les chemins. Par exemple, /v1/ n'autorise que les adresses sous /v1/.",
    hostsExactHint: "Adresses exactes, séparées par des virgules. Uniquement en https.",
    ownNetwork: "Le service tourne sur mon propre réseau",
    ownNetworkConsequence:
      "Désactivé, palaia n'envoie jamais cette clé vers une adresse d'un réseau privé (ton réseau domestique ou de bureau, un VPN ou un tailnet), même si le nom du service y mène. Active-le uniquement pour un service que tu héberges toi-même.",
    queryParamHint: "La clé est placée dans ce paramètre de l'adresse.",
    programsRead: "Les programmes la lisent dans",
    programsHint: "Sur tes appareils, elles contiennent une valeur de remplacement, jamais la clé.",

    pausedLabel: "En pause",
    pausedConsequence:
      "Tant qu'il est en pause, toute requête avec lui est refusée. Rien d'autre ne change.",
    removeCredential: "Retirer l'identifiant",
    removed: (name: string) => `${name} retiré.`,
    removeTitle: (name: string) => `Retirer ${name} ?`,
    removeText:
      "Tout ce qui l'utilise cesse de fonctionner. La clé est supprimée de palaia ; elle reste valable chez le service jusqu'à ce que tu la révoques là-bas.",

    colWhen: "Quand",
    colCredential: "Identifiant",
    colWho: "Qui",
    colRequest: "Requête",
    colResult: "Résultat",
    deviceCaller: (name: string) => `Appareil ${name}`,
    journalEmpty: "Rien n'a encore utilisé d'identifiant.",
    journalCaption: "Utilisations récentes de tes identifiants",
    recentUses: "Utilisations récentes",
    recentDescription: "Qui a utilisé quel identifiant, et pourquoi. Jamais ce qui a été envoyé ou reçu.",

    needsSignInTitle: "Les identifiants demandent la connexion au tableau de bord",
    needsSignInReason:
      "Qui peut utiliser tes clés d'API se décide ici, donc palaia ne le propose qu'une fois que tu es connecté. Sinon, n'importe qui sur ton réseau pourrait le modifier.",
    loadFailed: "Impossible de charger tes identifiants",
    backupFirstTitle: "Définis d'abord un mot de passe de sauvegarde",
    backupFirstAction: "Définir un mot de passe de sauvegarde",
    backupFirstText:
      "Dès que palaia garde des identifiants, chaque sauvegarde est chiffrée avec ce mot de passe, pour qu'une sauvegarde copiée ne les livre pas.",
    grantAgainTitle: "Accorde de nouveau ces identifiants",
    grantAgainText:
      "Ils avaient été accordés à des connexions d'apps d'IA qui ont été supprimées ou recréées depuis, donc ces connexions ne peuvent pas les utiliser. Ouvre chacun, choisis qui peut l'utiliser et enregistre.",
    emptyText:
      "Pas encore d'identifiants. Ajoute une fois la clé d'API d'un service, et chaque app d'IA et chaque appareil que tu autorises pourra l'utiliser.",
    howItWorks: "Comment ça marche",
  },
  it: {
    title: "Credenziali",
    description:
      "Chiavi API e token che le tue app di AI e i tuoi dispositivi possono usare senza mai vederli.",
    cancel: "Annulla",
    save: "Salva",
    saved: "Salvato.",
    remove: "Rimuovi",

    relLess: "meno di un minuto",
    relMin: (n: number) => `${n} min`,
    relHour: (n: number) => `${n} h`,
    relDay: (n: number) => `${n} g`,
    relFuture: (amount: string) => `tra ${amount}`,
    relPast: (amount: string) => `${amount} fa`,

    stateNeedsValue: "Manca il suo valore",
    statePaused: "In pausa",
    stateNobody: "Nessuno può usarla",
    stateReady: "Pronta",
    outcome: (reason: string) => OUTCOME_IT[reason] ?? reason,

    addCredential: "Aggiungi una credenziale",
    addDescription: "La chiave vera e propria la inserisci nel passaggio successivo. Non viene più mostrata.",
    continue: "Continua",
    kind: "Tipo",
    kindAria: "Tipo di credenziale",
    name: "Nome",
    nameHint:
      "Lettere minuscole, cifre e -. Gli agenti lo usano per scegliere questa credenziale. Non si può cambiare dopo.",
    purpose: "A cosa serve",
    purposeExample: "Creare e leggere issue di GitHub",
    purposeHint: "Viene mostrato alle tue app di AI, così scelgono quella giusta.",
    hosts: "Dove può essere inviata",
    hostsHint:
      "L'indirizzo esatto del servizio, senza https://. Più indirizzi: separali con virgole. Non viene mai inviata altrove.",
    headerName: "Nome dell'header",
    headerHint: "L'header in cui il servizio si aspetta la chiave, come lo chiama la sua documentazione.",
    queryParam: "Nome del parametro di query",
    queryParamAddHint:
      "Il nome con cui il servizio si aspetta la chiave nell'indirizzo, come lo chiama la sua documentazione, per esempio api_key in ?api_key=…",
    envVars: "Variabili d'ambiente",
    envHint:
      "Dove i programmi sui tuoi dispositivi cercano questa chiave. Ricevono un valore segnaposto; palaia inserisce la chiave vera all'invio.",

    keyTitle: "La chiave",
    keyDescription: "Solo scrittura: puoi sostituirla, mai leggerla.",
    newValueSaved: "Nuovo valore salvato.",
    valueSaved: "Valore salvato.",
    enteredAgo: (when: string) =>
      `Inserita ${when}. Non viene più mostrata; per cambiarla, inseriscine una nuova.`,
    notEntered:
      "Non ancora inserita. Incollala dalla pagina delle impostazioni del servizio; viene salvata cifrata e non viene più mostrata.",
    replaceValue: "Sostituisci il valore",
    saveValue: "Salva il valore",

    whoTitle: "Chi può usarla",
    whoSaved: "Salvato chi può usarla.",
    nobodyUntilChosen:
      "Nessuno può usare una nuova credenziale finché non scegli. Chi scegli può usarla, ma non la vede mai.",
    devices: "Dispositivi",
    devicesHint:
      "Computer su cui hai effettuato l'accesso a palaia, per script e strumenti da riga di comando.",
    noDevices: (link: ReactNode) => <>Nessun dispositivo ha ancora effettuato l'accesso. {link}.</>,
    addDevice: "Aggiungi un dispositivo",
    connections: "Connessioni delle app di AI",
    connectionsHint:
      "Ricevono due strumenti: uno per vedere questa credenziale, uno per chiamare il servizio con essa.",
    noConnections: "Ancora nessuna connessione di app di AI.",

    rulesTitle: "Regole",
    rulesSaved: "Regole salvate.",
    rulesIntro:
      "Senza regole, ogni richiesta ai suoi indirizzi è consentita. Decide la regola più specifica.",
    noRules: "Nessuna regola.",
    ruleWhat: (method: string, path: string) =>
      `${method === "*" ? "Qualsiasi richiesta" : method} a ${path}`,
    ruleBlocked: (what: string) => `${what}: bloccata`,
    ruleLimit: (what: string, perDay: number | null, used: number) =>
      `${what}: fino a ${perDay} al giorno (${used} oggi)`,
    ruleAllowed: (what: string) => `${what}: consentita`,
    request: "Richiesta",
    anyMethod: "Qualsiasi",
    pathStartsWith: "Il percorso inizia con",
    ruleActionAria: "Cosa fa la regola",
    actionBlock: "Blocca",
    actionLimit: "Limita al giorno",
    actionAllow: "Consenti",
    requestsPerDay: "Richieste al giorno",
    addRule: "Aggiungi regola",

    whereTitle: "Dove va",
    pathsLabel: "Solo questi percorsi",
    pathsHint: "/ significa ogni percorso. Per esempio, /v1/ consente solo gli indirizzi sotto /v1/.",
    hostsExactHint: "Indirizzi esatti, separati da virgole. Solo tramite https.",
    ownNetwork: "Il servizio gira sulla mia rete",
    ownNetworkConsequence:
      "Se disattivato, palaia non invia mai questa chiave a un indirizzo di una rete privata (la rete di casa o dell'ufficio, una VPN o una tailnet), anche se il nome del servizio punta lì. Attivalo solo per un servizio che gestisci tu.",
    queryParamHint: "La chiave va in questo parametro dell'indirizzo.",
    programsRead: "I programmi la leggono da",
    programsHint: "Sui tuoi dispositivi contengono un segnaposto, mai la chiave.",

    pausedLabel: "In pausa",
    pausedConsequence:
      "Finché è in pausa, ogni richiesta con essa viene rifiutata. Nient'altro cambia.",
    removeCredential: "Rimuovi la credenziale",
    removed: (name: string) => `${name} rimossa.`,
    removeTitle: (name: string) => `Rimuovere ${name}?`,
    removeText:
      "Tutto ciò che la usa smette di funzionare. La chiave viene eliminata da palaia; resta valida presso il servizio finché non la revochi lì.",

    colWhen: "Quando",
    colCredential: "Credenziale",
    colWho: "Chi",
    colRequest: "Richiesta",
    colResult: "Risultato",
    deviceCaller: (name: string) => `Dispositivo ${name}`,
    journalEmpty: "Nessuno ha ancora usato una credenziale.",
    journalCaption: "Usi recenti delle tue credenziali",
    recentUses: "Usi recenti",
    recentDescription: "Chi ha usato quale credenziale, e per cosa. Mai cosa è stato inviato o ricevuto.",

    needsSignInTitle: "Le credenziali richiedono l'accesso al dashboard",
    needsSignInReason:
      "Chi può usare le tue chiavi API si decide qui, quindi palaia lo offre solo dopo che hai effettuato l'accesso. Altrimenti chiunque sulla tua rete potrebbe cambiarlo.",
    loadFailed: "Impossibile caricare le tue credenziali",
    backupFirstTitle: "Imposta prima una password del backup",
    backupFirstAction: "Imposta una password del backup",
    backupFirstText:
      "Da quando palaia conserva credenziali, ogni backup è cifrato con questa password, così un backup copiato non può rivelarle.",
    grantAgainTitle: "Concedi di nuovo queste credenziali",
    grantAgainText:
      "Erano state concesse a connessioni di app di AI che nel frattempo sono state eliminate o ricreate, quindi quelle connessioni non possono usarle. Apri ognuna, scegli chi può usarla e salva.",
    emptyText:
      "Ancora nessuna credenziale. Aggiungi una volta la chiave API di un servizio, e ogni app di AI e dispositivo che consenti potrà usarla.",
    howItWorks: "Come funziona",
  },
});
