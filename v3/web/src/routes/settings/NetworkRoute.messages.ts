import { defineMessages } from "../../lib/i18n";

/** Settings › Network route (SPEC-709, issue 1242). The route words match
 * the add-on rows of Add-ons (`Marketplace.messages.ts`): "this server's own
 * connection", "proxy", "exit node", "reachable"/"unreachable". */
export const networkRouteMessages = defineMessages("networkRoute", {
  en: {
    title: "Network route",
    description: "How palaia and everything it runs reach the internet.",
    settings: "Settings",
    loading: "Loading the network route…",
    loadFailed: "Couldn't load the network route",
    docsLink: "How the network route works",

    statusTitle: "Route status",
    allDirect: "Everything uses this server's own connection.",
    checkNow: "Check now",
    checking: "Checking…",
    checkFailed: "Couldn't check the route",
    statusUnavailable: "Couldn't read the route's state. Check now to try again.",
    gatewayStarting: "The route is starting",
    gatewayStartingText: "This takes a few seconds. The state below follows by itself.",
    gatewayUnavailable: "Can't start the route",
    gatewayUnavailableText:
      "Everything set to the proxy or the exit node stays offline until it runs. Nothing falls back to this server's own connection.",
    proxyTarget: (url: string) => `Proxy ${url}`,
    exitNodeTarget: (name: string) => `Exit node ${name}`,
    stateReachable: "Reachable",
    stateStarting: "Being checked",
    stateUnreachable: "Unreachable",
    stateNotChecked: "Not checked yet",
    leavesThrough: (address: string) => `Leaves through ${address}`,
    checkedAgo: (ago: string) => `checked ${ago}`,
    lastWorked: (ago: string) => `last worked ${ago}`,

    serverWideTitle: "Server-wide route",
    serverWideDescription:
      "What palaia and everything it runs use, unless you pick another route for one of them below.",
    whyText:
      "Most servers need nothing here. Change it for a company network that only lets traffic out through a proxy, for services that refuse or limit requests from data centres, or to leave from a fixed, known address.",
    routeDirectName: "This server's own connection",
    routeDirectText: "palaia connects the way this server does. Right for most setups.",
    routeProxyName: "Proxy",
    routeProxyText: "Through a proxy server you name, for networks that only let traffic out through one.",
    routeTailscaleName: "Tailscale exit node",
    routeTailscaleText:
      "Through a device in your Tailscale network that forwards the traffic, for example a router at home or in the office. palaia then leaves from that device's address.",

    proxyTitle: "Proxy",
    proxyDescription: "One proxy for everything that uses this route.",
    proxyUrlLabel: "Proxy address",
    proxyUrlHint:
      "Starts with http:// or socks5://, then the host and port. No user name or password in the address.",
    proxyUsernameLabel: "User name",
    proxyPasswordLabel: "Password",
    proxyPasswordHintSet: "A password is saved. palaia never shows it. Type a new one to replace it.",
    proxyPasswordHintUnset: "Only if the proxy asks for one.",
    removePassword: "Remove password",
    removePasswordTitle: "Remove the proxy password?",
    removePasswordText: "From now on palaia connects to the proxy without a password.",

    tailscaleTitle: "Tailscale exit node",
    tailscaleDescription:
      "palaia joins your Tailscale network as a device of its own and sends the traffic through the exit node.",
    exitNodeLabel: "Exit node",
    exitNodeHint:
      "The device's name or its Tailscale IP address. It has to be allowed as an exit node in your Tailscale admin console.",
    authKeyLabel: "Tailscale auth key",
    authKeyHintSet: "A key is saved. palaia never shows it. Paste a new one to replace it.",
    authKeyHintUnset:
      "Create one in the Tailscale admin console under Settings › Keys. palaia needs it once, to join your network.",
    removeAuthKey: "Remove auth key",
    removeAuthKeyTitle: "Remove the Tailscale auth key?",
    removeAuthKeyText:
      "palaia stays in your Tailscale network. It needs a new key only if it has to join again.",

    secretSaved: "Saved",
    secretNotSet: "Not set",
    remove: "Remove",
    removeFailed: "Couldn't remove it",

    componentsTitle: "Route per component",
    componentsDescription:
      "Each part uses the server-wide route unless you pick another one here.",
    componentsCaption: "The route of each component and whether it works",
    colComponent: "Component",
    colRoute: "Route",
    colState: "Status",
    colChecked: "Last check",
    groupPalaia: "palaia",
    groupAiTools: "AI tools",
    groupAddons: "Add-ons",
    hubDescription: "Updates, add-on catalogue, messengers, webhooks and agent targets",
    aiToolDescription: "Including its sign-in and installer",
    notInstalled: "Not installed",
    hiddenToolsNote:
      "AI tools that aren't installed use the server-wide route once you install them.",
    overrideLabel: (name: string) => `Route for ${name}`,
    overrideDefault: (route: string) => `Server-wide (${route})`,
    optionDirect: "Own connection",
    optionProxy: "Proxy",
    optionTailscale: "Exit node",
    shortDirect: "own connection",
    shortProxy: "proxy",
    shortTailscale: "exit node",
    inEffect: (route: string) => `In effect: ${route}`,

    stateOk: "Works",
    stateFailing: "Failing",
    stateUnverified: "Not checked yet",
    stateIgnores: "Ignores the route",
    stateNotEnforced: "Not enforced on this server",
    stateNoTraffic: "No traffic through the route yet",
    ignoresHint: "It ran since the route was set, but none of its traffic went through it.",
    notEnforcedHint:
      "This server can't hold it to the route, so it could still connect directly.",
    lastTraffic: (ago: string) => `Last traffic through the route ${ago}`,
    pendingSave: "Takes effect when you save",

    save: "Save",
    saving: "Saving…",
    saved: "Network route saved.",
    saveFailed: "Couldn't save the network route",
    decidePassword:
      "The saved password belongs to the previous proxy address and user name and isn't sent to another one. Enter the password for the new ones, or choose to go on without one.",
    noPassword: "Go on without a password (the saved one is removed)",
    decideAuthKey:
      "The saved auth key belongs to the previous exit node. Enter one for the new exit node, or choose to go on without one.",
    noAuthKey: "Go on without an auth key (the saved one is removed)",
    askedPasswordTitle: "Enter the proxy password again",
    askedPasswordText:
      "A password was saved with an earlier version or a test version of palaia, and palaia can't tell which proxy address it belongs to. It isn't used. Enter the password for the address shown here, or choose to go on without one.",
    withoutPassword: "Go on without a password",
    askedAuthKeyTitle: "Enter the Tailscale auth key again",
    askedAuthKeyText:
      "A key was saved with an earlier version or a test version of palaia, and palaia can't tell which exit node it belongs to. It isn't used. Enter a key for the exit node shown here, or choose to go on without one.",
    withoutAuthKey: "Go on without an auth key",
    staleTitle: "The network route was changed elsewhere",
    staleText:
      "Nothing was saved. The form now shows the current settings. Make your change again.",
  },
  de: {
    title: "Netzwerkroute",
    description: "Wie palaia und alles, was palaia betreibt, ins Internet kommt.",
    settings: "Einstellungen",
    loading: "Netzwerkroute wird geladen…",
    loadFailed: "Die Netzwerkroute konnte nicht geladen werden",
    docsLink: "So funktioniert die Netzwerkroute",

    statusTitle: "Zustand der Route",
    allDirect: "Alles nutzt die eigene Verbindung dieses Servers.",
    checkNow: "Jetzt prüfen",
    checking: "Wird geprüft…",
    checkFailed: "Die Route konnte nicht geprüft werden",
    statusUnavailable:
      "Der Zustand der Route ließ sich nicht lesen. Mit „Jetzt prüfen“ versuchst du es erneut.",
    gatewayStarting: "Die Route startet",
    gatewayStartingText: "Das dauert ein paar Sekunden. Der Zustand unten aktualisiert sich von selbst.",
    gatewayUnavailable: "Die Route kann nicht starten",
    gatewayUnavailableText:
      "Alles, was über den Proxy oder den Exit-Node läuft, bleibt offline, bis sie läuft. Nichts weicht auf die eigene Verbindung dieses Servers aus.",
    proxyTarget: (url: string) => `Proxy ${url}`,
    exitNodeTarget: (name: string) => `Exit-Node ${name}`,
    stateReachable: "Erreichbar",
    stateStarting: "Wird geprüft",
    stateUnreachable: "Nicht erreichbar",
    stateNotChecked: "Noch nicht geprüft",
    leavesThrough: (address: string) => `Geht über ${address} ins Internet`,
    checkedAgo: (ago: string) => `geprüft ${ago}`,
    lastWorked: (ago: string) => `zuletzt erreichbar ${ago}`,

    serverWideTitle: "Route für den ganzen Server",
    serverWideDescription:
      "Gilt für palaia und alles, was palaia betreibt, außer du wählst unten für einen Teil eine andere Route.",
    whyText:
      "Die meisten Server brauchen hier nichts. Ändere es für ein Firmennetz, das nur über einen Proxy nach draußen lässt, für Dienste, die Anfragen aus Rechenzentren ablehnen oder drosseln, oder für eine feste, bekannte Absenderadresse.",
    routeDirectName: "Die eigene Verbindung dieses Servers",
    routeDirectText: "palaia verbindet sich so wie der Server selbst. Passt für die meisten.",
    routeProxyName: "Proxy",
    routeProxyText:
      "Über einen Proxy-Server, den du angibst – für Netze, die nur über einen Proxy nach draußen lassen.",
    routeTailscaleName: "Tailscale-Exit-Node",
    routeTailscaleText:
      "Über ein Gerät in deinem Tailscale-Netz, das den Verkehr weiterleitet, etwa einen Router zu Hause oder im Büro. palaia geht dann mit dessen Adresse ins Internet.",

    proxyTitle: "Proxy",
    proxyDescription: "Ein Proxy für alles, was diese Route nutzt.",
    proxyUrlLabel: "Proxy-Adresse",
    proxyUrlHint:
      "Beginnt mit http:// oder socks5://, danach Host und Port. Kein Benutzername und kein Passwort in der Adresse.",
    proxyUsernameLabel: "Benutzername",
    proxyPasswordLabel: "Passwort",
    proxyPasswordHintSet:
      "Ein Passwort ist gespeichert. palaia zeigt es nie an. Gib ein neues ein, um es zu ersetzen.",
    proxyPasswordHintUnset: "Nur, wenn der Proxy eins verlangt.",
    removePassword: "Passwort entfernen",
    removePasswordTitle: "Proxy-Passwort entfernen?",
    removePasswordText: "palaia verbindet sich ab jetzt ohne Passwort mit dem Proxy.",

    tailscaleTitle: "Tailscale-Exit-Node",
    tailscaleDescription:
      "palaia tritt deinem Tailscale-Netz als eigenes Gerät bei und schickt den Verkehr über den Exit-Node.",
    exitNodeLabel: "Exit-Node",
    exitNodeHint:
      "Der Name des Geräts oder seine Tailscale-IP-Adresse. In der Tailscale-Admin-Konsole muss es als Exit-Node freigegeben sein.",
    authKeyLabel: "Tailscale-Auth-Key",
    authKeyHintSet:
      "Ein Schlüssel ist gespeichert. palaia zeigt ihn nie an. Füge einen neuen ein, um ihn zu ersetzen.",
    authKeyHintUnset:
      "Erstelle einen in der Tailscale-Admin-Konsole unter Settings › Keys. palaia braucht ihn einmal, um deinem Netz beizutreten.",
    removeAuthKey: "Auth-Key entfernen",
    removeAuthKeyTitle: "Tailscale-Auth-Key entfernen?",
    removeAuthKeyText:
      "palaia bleibt in deinem Tailscale-Netz. Einen neuen Schlüssel braucht es nur, wenn es neu beitreten muss.",

    secretSaved: "Gespeichert",
    secretNotSet: "Nicht gesetzt",
    remove: "Entfernen",
    removeFailed: "Konnte nicht entfernt werden",

    componentsTitle: "Route je Komponente",
    componentsDescription:
      "Jeder Teil nutzt die Route für den ganzen Server, außer du wählst hier eine andere.",
    componentsCaption: "Die Route jeder Komponente und ob sie funktioniert",
    colComponent: "Komponente",
    colRoute: "Route",
    colState: "Zustand",
    colChecked: "Zuletzt geprüft",
    groupPalaia: "palaia",
    groupAiTools: "KI-Werkzeuge",
    groupAddons: "Add-ons",
    hubDescription: "Updates, Add-on-Katalog, Messenger, Webhooks und Agenten-Ziele",
    aiToolDescription: "Einschließlich Anmeldung und Installation",
    notInstalled: "Nicht installiert",
    hiddenToolsNote:
      "KI-Werkzeuge, die nicht installiert sind, nutzen nach der Installation die Route für den ganzen Server.",
    overrideLabel: (name: string) => `Route für ${name}`,
    overrideDefault: (route: string) => `Wie der Server (${route})`,
    optionDirect: "Eigene Verbindung",
    optionProxy: "Proxy",
    optionTailscale: "Exit-Node",
    shortDirect: "eigene Verbindung",
    shortProxy: "Proxy",
    shortTailscale: "Exit-Node",
    inEffect: (route: string) => `Aktiv: ${route}`,

    stateOk: "Funktioniert",
    stateFailing: "Fehlgeschlagen",
    stateUnverified: "Noch nicht geprüft",
    stateIgnores: "Ignoriert die Route",
    stateNotEnforced: "Auf diesem Server nicht erzwungen",
    stateNoTraffic: "Noch kein Verkehr über die Route",
    ignoresHint:
      "Es lief, seit die Route gesetzt ist, aber nichts von seinem Verkehr ging über sie.",
    notEnforcedHint:
      "Dieser Server kann es nicht an die Route binden. Es könnte sich weiterhin direkt verbinden.",
    lastTraffic: (ago: string) => `Zuletzt Verkehr über die Route ${ago}`,
    pendingSave: "Gilt nach dem Speichern",

    save: "Speichern",
    saving: "Wird gespeichert…",
    saved: "Netzwerkroute gespeichert.",
    saveFailed: "Die Netzwerkroute konnte nicht gespeichert werden",
    decidePassword:
      "Das gespeicherte Passwort gehört zur bisherigen Proxy-Adresse mit ihrem Benutzernamen und wird an keine andere geschickt. Gib das Passwort für die neuen Angaben ein oder wähle, ohne eins weiterzumachen.",
    noPassword: "Ohne Passwort weitermachen (das gespeicherte wird entfernt)",
    decideAuthKey:
      "Der gespeicherte Auth-Key gehört zum bisherigen Exit-Node. Gib einen für den neuen Exit-Node ein oder wähle, ohne einen weiterzumachen.",
    noAuthKey: "Ohne Auth-Key weitermachen (der gespeicherte wird entfernt)",
    askedPasswordTitle: "Gib das Proxy-Passwort noch einmal ein",
    askedPasswordText:
      "Ein Passwort wurde mit einer früheren Version oder einer Testversion von palaia gespeichert, und palaia kann nicht erkennen, zu welcher Proxy-Adresse es gehört. Es wird nicht benutzt. Gib das Passwort für die hier gezeigte Adresse ein oder wähle, ohne eins weiterzumachen.",
    withoutPassword: "Ohne Passwort weitermachen",
    askedAuthKeyTitle: "Gib den Tailscale-Auth-Key noch einmal ein",
    askedAuthKeyText:
      "Ein Auth-Key wurde mit einer früheren Version oder einer Testversion von palaia gespeichert, und palaia kann nicht erkennen, zu welchem Exit-Node er gehört. Er wird nicht benutzt. Gib einen für den hier gezeigten Exit-Node ein oder wähle, ohne einen weiterzumachen.",
    withoutAuthKey: "Ohne Auth-Key weitermachen",
    staleTitle: "Die Netzwerkroute wurde anderswo geändert",
    staleText:
      "Es wurde nichts gespeichert. Das Formular zeigt jetzt die aktuellen Einstellungen. Nimm deine Änderung noch einmal vor.",
  },
  es: {
    title: "Ruta de red",
    description: "Cómo llegan a internet palaia y todo lo que palaia ejecuta.",
    settings: "Ajustes",
    loading: "Cargando la ruta de red…",
    loadFailed: "No se pudo cargar la ruta de red",
    docsLink: "Cómo funciona la ruta de red",

    statusTitle: "Estado de la ruta",
    allDirect: "Todo usa la conexión propia de este servidor.",
    checkNow: "Comprobar ahora",
    checking: "Comprobando…",
    checkFailed: "No se pudo comprobar la ruta",
    statusUnavailable:
      "No se pudo leer el estado de la ruta. Pulsa «Comprobar ahora» para volver a intentarlo.",
    gatewayStarting: "La ruta se está iniciando",
    gatewayStartingText: "Tarda unos segundos. El estado de abajo se actualiza solo.",
    gatewayUnavailable: "La ruta no puede iniciarse",
    gatewayUnavailableText:
      "Todo lo que va por el proxy o el nodo de salida se queda sin conexión hasta que funcione. Nada recurre a la conexión propia de este servidor.",
    proxyTarget: (url: string) => `Proxy ${url}`,
    exitNodeTarget: (name: string) => `Nodo de salida ${name}`,
    stateReachable: "Accesible",
    stateStarting: "Comprobándose",
    stateUnreachable: "No accesible",
    stateNotChecked: "Sin comprobar todavía",
    leavesThrough: (address: string) => `Sale por ${address}`,
    checkedAgo: (ago: string) => `comprobado ${ago}`,
    lastWorked: (ago: string) => `accesible por última vez ${ago}`,

    serverWideTitle: "Ruta de todo el servidor",
    serverWideDescription:
      "La usan palaia y todo lo que ejecuta, salvo que elijas otra ruta para alguna parte más abajo.",
    whyText:
      "La mayoría de los servidores no necesitan nada aquí. Cámbiala para una red de empresa que solo deja salir el tráfico por un proxy, para servicios que rechazan o limitan peticiones desde centros de datos, o para salir siempre desde una dirección fija y conocida.",
    routeDirectName: "La conexión propia de este servidor",
    routeDirectText: "palaia se conecta como lo hace el propio servidor. Lo adecuado en la mayoría de los casos.",
    routeProxyName: "Proxy",
    routeProxyText:
      "A través de un servidor proxy que tú indicas, para redes que solo dejan salir el tráfico por uno.",
    routeTailscaleName: "Nodo de salida de Tailscale",
    routeTailscaleText:
      "A través de un dispositivo de tu red de Tailscale que reenvía el tráfico, por ejemplo un router en casa o en la oficina. palaia sale entonces con la dirección de ese dispositivo.",

    proxyTitle: "Proxy",
    proxyDescription: "Un único proxy para todo lo que usa esta ruta.",
    proxyUrlLabel: "Dirección del proxy",
    proxyUrlHint:
      "Empieza por http:// o socks5://, seguido del host y el puerto. Sin usuario ni contraseña en la dirección.",
    proxyUsernameLabel: "Usuario",
    proxyPasswordLabel: "Contraseña",
    proxyPasswordHintSet:
      "Hay una contraseña guardada. palaia nunca la muestra. Escribe otra para reemplazarla.",
    proxyPasswordHintUnset: "Solo si el proxy la pide.",
    removePassword: "Quitar contraseña",
    removePasswordTitle: "¿Quitar la contraseña del proxy?",
    removePasswordText: "A partir de ahora palaia se conecta al proxy sin contraseña.",

    tailscaleTitle: "Nodo de salida de Tailscale",
    tailscaleDescription:
      "palaia se une a tu red de Tailscale como un dispositivo propio y envía el tráfico por el nodo de salida.",
    exitNodeLabel: "Nodo de salida",
    exitNodeHint:
      "El nombre del dispositivo o su dirección IP de Tailscale. Tiene que estar permitido como nodo de salida en la consola de administración de Tailscale.",
    authKeyLabel: "Clave de autenticación de Tailscale",
    authKeyHintSet:
      "Hay una clave guardada. palaia nunca la muestra. Pega otra para reemplazarla.",
    authKeyHintUnset:
      "Créala en la consola de administración de Tailscale, en Settings › Keys. palaia la necesita una vez, para unirse a tu red.",
    removeAuthKey: "Quitar clave",
    removeAuthKeyTitle: "¿Quitar la clave de autenticación de Tailscale?",
    removeAuthKeyText:
      "palaia sigue en tu red de Tailscale. Solo necesita una clave nueva si tiene que volver a unirse.",

    secretSaved: "Guardado",
    secretNotSet: "Sin definir",
    remove: "Quitar",
    removeFailed: "No se pudo quitar",

    componentsTitle: "Ruta por componente",
    componentsDescription:
      "Cada parte usa la ruta de todo el servidor, salvo que aquí elijas otra.",
    componentsCaption: "La ruta de cada componente y si funciona",
    colComponent: "Componente",
    colRoute: "Ruta",
    colState: "Estado",
    colChecked: "Última comprobación",
    groupPalaia: "palaia",
    groupAiTools: "Herramientas de IA",
    groupAddons: "Complementos",
    hubDescription: "Actualizaciones, catálogo de complementos, mensajería, webhooks y destinos de agentes",
    aiToolDescription: "Incluidos su inicio de sesión y su instalación",
    notInstalled: "No instalada",
    hiddenToolsNote:
      "Las herramientas de IA que no están instaladas usarán la ruta de todo el servidor cuando las instales.",
    overrideLabel: (name: string) => `Ruta de ${name}`,
    overrideDefault: (route: string) => `Como el servidor (${route})`,
    optionDirect: "Conexión propia",
    optionProxy: "Proxy",
    optionTailscale: "Nodo de salida",
    shortDirect: "conexión propia",
    shortProxy: "proxy",
    shortTailscale: "nodo de salida",
    inEffect: (route: string) => `En uso: ${route}`,

    stateOk: "Funciona",
    stateFailing: "Falla",
    stateUnverified: "Sin comprobar todavía",
    stateIgnores: "Ignora la ruta",
    stateNotEnforced: "No se impone en este servidor",
    stateNoTraffic: "Aún sin tráfico por la ruta",
    ignoresHint:
      "Se ha ejecutado desde que se fijó la ruta, pero nada de su tráfico pasó por ella.",
    notEnforcedHint:
      "Este servidor no puede obligarlo a usar la ruta, así que aún podría conectarse directamente.",
    lastTraffic: (ago: string) => `Último tráfico por la ruta ${ago}`,
    pendingSave: "Se aplica al guardar",

    save: "Guardar",
    saving: "Guardando…",
    saved: "Ruta de red guardada.",
    saveFailed: "No se pudo guardar la ruta de red",
    decidePassword:
      "La contraseña guardada pertenece a la dirección del proxy y al usuario anteriores y no se envía a otros. Escribe la contraseña de los nuevos o elige seguir sin ninguna.",
    noPassword: "Seguir sin contraseña (se elimina la guardada)",
    decideAuthKey:
      "La clave guardada pertenece al nodo de salida anterior. Escribe una para el nuevo o elige seguir sin ninguna.",
    noAuthKey: "Seguir sin clave de autenticación (se elimina la guardada)",
    askedPasswordTitle: "Escribe de nuevo la contraseña del proxy",
    askedPasswordText:
      "Se guardó una contraseña con una versión anterior o de prueba de palaia, y palaia no puede saber a qué dirección de proxy pertenece. No se usa. Escribe la contraseña de la dirección que se muestra aquí o elige seguir sin ninguna.",
    withoutPassword: "Seguir sin contraseña",
    askedAuthKeyTitle: "Escribe de nuevo la clave de autenticación de Tailscale",
    askedAuthKeyText:
      "Se guardó una clave con una versión anterior o de prueba de palaia, y palaia no puede saber a qué nodo de salida pertenece. No se usa. Escribe una para el nodo de salida que se muestra aquí o elige seguir sin ninguna.",
    withoutAuthKey: "Seguir sin clave de autenticación",
    staleTitle: "La ruta de red se cambió en otro lugar",
    staleText:
      "No se guardó nada. El formulario muestra ahora los ajustes actuales. Vuelve a hacer tu cambio.",
  },
  fr: {
    title: "Route réseau",
    description: "Comment palaia et tout ce que palaia fait tourner accèdent à internet.",
    settings: "Réglages",
    loading: "Chargement de la route réseau…",
    loadFailed: "Impossible de charger la route réseau",
    docsLink: "Comment fonctionne la route réseau",

    statusTitle: "État de la route",
    allDirect: "Tout passe par la connexion propre à ce serveur.",
    checkNow: "Vérifier maintenant",
    checking: "Vérification…",
    checkFailed: "Impossible de vérifier la route",
    statusUnavailable:
      "Impossible de lire l'état de la route. Clique sur « Vérifier maintenant » pour réessayer.",
    gatewayStarting: "La route démarre",
    gatewayStartingText: "Cela prend quelques secondes. L'état ci-dessous se met à jour tout seul.",
    gatewayUnavailable: "Impossible de démarrer la route",
    gatewayUnavailableText:
      "Tout ce qui passe par le proxy ou le nœud de sortie reste hors ligne tant qu'elle ne tourne pas. Rien ne se rabat sur la connexion propre à ce serveur.",
    proxyTarget: (url: string) => `Proxy ${url}`,
    exitNodeTarget: (name: string) => `Nœud de sortie ${name}`,
    stateReachable: "Joignable",
    stateStarting: "En cours de vérification",
    stateUnreachable: "Injoignable",
    stateNotChecked: "Pas encore vérifié",
    leavesThrough: (address: string) => `Sort par ${address}`,
    checkedAgo: (ago: string) => `vérifié ${ago}`,
    lastWorked: (ago: string) => `joignable pour la dernière fois ${ago}`,

    serverWideTitle: "Route de tout le serveur",
    serverWideDescription:
      "Celle qu'utilisent palaia et tout ce qu'il fait tourner, sauf si tu choisis une autre route pour l'un d'eux plus bas.",
    whyText:
      "La plupart des serveurs n'ont besoin de rien ici. Change-la pour un réseau d'entreprise qui ne laisse sortir le trafic que par un proxy, pour des services qui refusent ou limitent les requêtes venant de centres de données, ou pour sortir toujours depuis une adresse fixe et connue.",
    routeDirectName: "La connexion propre à ce serveur",
    routeDirectText: "palaia se connecte comme le serveur lui-même. Convient dans la plupart des cas.",
    routeProxyName: "Proxy",
    routeProxyText:
      "Par un serveur proxy que tu indiques, pour les réseaux qui ne laissent sortir le trafic que par là.",
    routeTailscaleName: "Nœud de sortie Tailscale",
    routeTailscaleText:
      "Par un appareil de ton réseau Tailscale qui relaie le trafic, par exemple un routeur à la maison ou au bureau. palaia sort alors avec l'adresse de cet appareil.",

    proxyTitle: "Proxy",
    proxyDescription: "Un seul proxy pour tout ce qui utilise cette route.",
    proxyUrlLabel: "Adresse du proxy",
    proxyUrlHint:
      "Commence par http:// ou socks5://, suivi de l'hôte et du port. Pas de nom d'utilisateur ni de mot de passe dans l'adresse.",
    proxyUsernameLabel: "Nom d'utilisateur",
    proxyPasswordLabel: "Mot de passe",
    proxyPasswordHintSet:
      "Un mot de passe est enregistré. palaia ne l'affiche jamais. Saisis-en un nouveau pour le remplacer.",
    proxyPasswordHintUnset: "Seulement si le proxy en demande un.",
    removePassword: "Supprimer le mot de passe",
    removePasswordTitle: "Supprimer le mot de passe du proxy ?",
    removePasswordText: "Désormais, palaia se connecte au proxy sans mot de passe.",

    tailscaleTitle: "Nœud de sortie Tailscale",
    tailscaleDescription:
      "palaia rejoint ton réseau Tailscale comme un appareil à part entière et fait passer le trafic par le nœud de sortie.",
    exitNodeLabel: "Nœud de sortie",
    exitNodeHint:
      "Le nom de l'appareil ou son adresse IP Tailscale. Il doit être autorisé comme nœud de sortie dans la console d'administration Tailscale.",
    authKeyLabel: "Clé d'authentification Tailscale",
    authKeyHintSet:
      "Une clé est enregistrée. palaia ne l'affiche jamais. Colle-en une nouvelle pour la remplacer.",
    authKeyHintUnset:
      "Crée-la dans la console d'administration Tailscale, sous Settings › Keys. palaia en a besoin une fois, pour rejoindre ton réseau.",
    removeAuthKey: "Supprimer la clé",
    removeAuthKeyTitle: "Supprimer la clé d'authentification Tailscale ?",
    removeAuthKeyText:
      "palaia reste dans ton réseau Tailscale. Il n'a besoin d'une nouvelle clé que s'il doit le rejoindre à nouveau.",

    secretSaved: "Enregistré",
    secretNotSet: "Non défini",
    remove: "Supprimer",
    removeFailed: "La suppression a échoué",

    componentsTitle: "Route par composant",
    componentsDescription:
      "Chaque partie utilise la route de tout le serveur, sauf si tu en choisis une autre ici.",
    componentsCaption: "La route de chaque composant et si elle fonctionne",
    colComponent: "Composant",
    colRoute: "Route",
    colState: "État",
    colChecked: "Dernière vérification",
    groupPalaia: "palaia",
    groupAiTools: "Outils d'IA",
    groupAddons: "Modules",
    hubDescription: "Mises à jour, catalogue de modules, messageries, webhooks et cibles d'agents",
    aiToolDescription: "Y compris sa connexion et son installation",
    notInstalled: "Non installé",
    hiddenToolsNote:
      "Les outils d'IA non installés utiliseront la route de tout le serveur une fois installés.",
    overrideLabel: (name: string) => `Route pour ${name}`,
    overrideDefault: (route: string) => `Comme le serveur (${route})`,
    optionDirect: "Connexion propre",
    optionProxy: "Proxy",
    optionTailscale: "Nœud de sortie",
    shortDirect: "connexion propre",
    shortProxy: "proxy",
    shortTailscale: "nœud de sortie",
    inEffect: (route: string) => `En vigueur : ${route}`,

    stateOk: "Fonctionne",
    stateFailing: "Échoue",
    stateUnverified: "Pas encore vérifié",
    stateIgnores: "Ignore la route",
    stateNotEnforced: "Non imposée sur ce serveur",
    stateNoTraffic: "Pas encore de trafic par la route",
    ignoresHint:
      "Il a tourné depuis que la route est définie, mais aucun de ses échanges n'est passé par elle.",
    notEnforcedHint:
      "Ce serveur ne peut pas le contraindre à la route. Il pourrait encore se connecter directement.",
    lastTraffic: (ago: string) => `Dernier trafic par la route ${ago}`,
    pendingSave: "S'applique à l'enregistrement",

    save: "Enregistrer",
    saving: "Enregistrement…",
    saved: "Route réseau enregistrée.",
    saveFailed: "Impossible d'enregistrer la route réseau",
    decidePassword:
      "Le mot de passe enregistré appartient à l'adresse du proxy et au nom d'utilisateur précédents et n'est envoyé à aucun autre. Saisis le mot de passe des nouveaux, ou choisis de continuer sans.",
    noPassword: "Continuer sans mot de passe (celui qui est enregistré est supprimé)",
    decideAuthKey:
      "La clé enregistrée appartient au nœud de sortie précédent. Saisis-en une pour le nouveau, ou choisis de continuer sans.",
    noAuthKey: "Continuer sans clé d'authentification (celle qui est enregistrée est supprimée)",
    askedPasswordTitle: "Saisis à nouveau le mot de passe du proxy",
    askedPasswordText:
      "Un mot de passe a été enregistré avec une version antérieure ou une version de test de palaia, et palaia ne peut pas savoir à quelle adresse de proxy il appartient. Il n'est pas utilisé. Saisis le mot de passe de l'adresse affichée ici, ou choisis de continuer sans.",
    withoutPassword: "Continuer sans mot de passe",
    askedAuthKeyTitle: "Saisis à nouveau la clé d'authentification Tailscale",
    askedAuthKeyText:
      "Une clé a été enregistrée avec une version antérieure ou une version de test de palaia, et palaia ne peut pas savoir à quel nœud de sortie elle appartient. Elle n'est pas utilisée. Saisis-en une pour le nœud de sortie affiché ici, ou choisis de continuer sans.",
    withoutAuthKey: "Continuer sans clé d'authentification",
    staleTitle: "La route réseau a été modifiée ailleurs",
    staleText:
      "Rien n'a été enregistré. Le formulaire montre maintenant les réglages actuels. Refais ta modification.",
  },
  it: {
    title: "Percorso di rete",
    description: "Come palaia e tutto ciò che palaia esegue raggiungono internet.",
    settings: "Impostazioni",
    loading: "Caricamento del percorso di rete…",
    loadFailed: "Impossibile caricare il percorso di rete",
    docsLink: "Come funziona il percorso di rete",

    statusTitle: "Stato del percorso",
    allDirect: "Tutto usa la connessione propria di questo server.",
    checkNow: "Verifica ora",
    checking: "Verifica in corso…",
    checkFailed: "Impossibile verificare il percorso",
    statusUnavailable:
      "Impossibile leggere lo stato del percorso. Premi «Verifica ora» per riprovare.",
    gatewayStarting: "Il percorso si sta avviando",
    gatewayStartingText: "Ci vogliono pochi secondi. Lo stato qui sotto si aggiorna da solo.",
    gatewayUnavailable: "Impossibile avviare il percorso",
    gatewayUnavailableText:
      "Tutto ciò che passa dal proxy o dal nodo di uscita resta offline finché non funziona. Niente ripiega sulla connessione propria di questo server.",
    proxyTarget: (url: string) => `Proxy ${url}`,
    exitNodeTarget: (name: string) => `Nodo di uscita ${name}`,
    stateReachable: "Raggiungibile",
    stateStarting: "In verifica",
    stateUnreachable: "Non raggiungibile",
    stateNotChecked: "Non ancora verificato",
    leavesThrough: (address: string) => `Esce da ${address}`,
    checkedAgo: (ago: string) => `verificato ${ago}`,
    lastWorked: (ago: string) => `raggiungibile l'ultima volta ${ago}`,

    serverWideTitle: "Percorso di tutto il server",
    serverWideDescription:
      "Quello che usano palaia e tutto ciò che esegue, a meno che tu non scelga un altro percorso per una parte qui sotto.",
    whyText:
      "Alla maggior parte dei server qui non serve nulla. Cambialo per una rete aziendale che fa uscire il traffico solo tramite un proxy, per servizi che rifiutano o limitano le richieste dai data center, o per uscire sempre da un indirizzo fisso e noto.",
    routeDirectName: "La connessione propria di questo server",
    routeDirectText: "palaia si collega come fa il server stesso. Va bene nella maggior parte dei casi.",
    routeProxyName: "Proxy",
    routeProxyText:
      "Tramite un server proxy che indichi tu, per le reti che fanno uscire il traffico solo da lì.",
    routeTailscaleName: "Nodo di uscita Tailscale",
    routeTailscaleText:
      "Tramite un dispositivo della tua rete Tailscale che inoltra il traffico, per esempio un router a casa o in ufficio. palaia esce allora con l'indirizzo di quel dispositivo.",

    proxyTitle: "Proxy",
    proxyDescription: "Un solo proxy per tutto ciò che usa questo percorso.",
    proxyUrlLabel: "Indirizzo del proxy",
    proxyUrlHint:
      "Inizia con http:// o socks5://, seguito da host e porta. Niente nome utente né password nell'indirizzo.",
    proxyUsernameLabel: "Nome utente",
    proxyPasswordLabel: "Password",
    proxyPasswordHintSet:
      "C'è una password salvata. palaia non la mostra mai. Scrivine una nuova per sostituirla.",
    proxyPasswordHintUnset: "Solo se il proxy la chiede.",
    removePassword: "Rimuovi password",
    removePasswordTitle: "Rimuovere la password del proxy?",
    removePasswordText: "Da ora palaia si collega al proxy senza password.",

    tailscaleTitle: "Nodo di uscita Tailscale",
    tailscaleDescription:
      "palaia entra nella tua rete Tailscale come dispositivo a sé e fa passare il traffico dal nodo di uscita.",
    exitNodeLabel: "Nodo di uscita",
    exitNodeHint:
      "Il nome del dispositivo o il suo indirizzo IP Tailscale. Deve essere consentito come nodo di uscita nella console di amministrazione di Tailscale.",
    authKeyLabel: "Chiave di autenticazione Tailscale",
    authKeyHintSet:
      "C'è una chiave salvata. palaia non la mostra mai. Incollane una nuova per sostituirla.",
    authKeyHintUnset:
      "Creala nella console di amministrazione di Tailscale, in Settings › Keys. A palaia serve una volta, per entrare nella tua rete.",
    removeAuthKey: "Rimuovi chiave",
    removeAuthKeyTitle: "Rimuovere la chiave di autenticazione Tailscale?",
    removeAuthKeyText:
      "palaia resta nella tua rete Tailscale. Gli serve una nuova chiave solo se deve rientrarvi.",

    secretSaved: "Salvato",
    secretNotSet: "Non impostato",
    remove: "Rimuovi",
    removeFailed: "Rimozione non riuscita",

    componentsTitle: "Percorso per componente",
    componentsDescription:
      "Ogni parte usa il percorso di tutto il server, a meno che qui tu non ne scelga un altro.",
    componentsCaption: "Il percorso di ogni componente e se funziona",
    colComponent: "Componente",
    colRoute: "Percorso",
    colState: "Stato",
    colChecked: "Ultima verifica",
    groupPalaia: "palaia",
    groupAiTools: "Strumenti di AI",
    groupAddons: "Componenti aggiuntivi",
    hubDescription:
      "Aggiornamenti, catalogo dei componenti aggiuntivi, messaggistica, webhook e destinazioni agente",
    aiToolDescription: "Compresi l'accesso e l'installazione",
    notInstalled: "Non installato",
    hiddenToolsNote:
      "Gli strumenti di AI non installati useranno il percorso di tutto il server una volta installati.",
    overrideLabel: (name: string) => `Percorso per ${name}`,
    overrideDefault: (route: string) => `Come il server (${route})`,
    optionDirect: "Connessione propria",
    optionProxy: "Proxy",
    optionTailscale: "Nodo di uscita",
    shortDirect: "connessione propria",
    shortProxy: "proxy",
    shortTailscale: "nodo di uscita",
    inEffect: (route: string) => `In uso: ${route}`,

    stateOk: "Funziona",
    stateFailing: "Non funziona",
    stateUnverified: "Non ancora verificato",
    stateIgnores: "Ignora il percorso",
    stateNotEnforced: "Non imposto su questo server",
    stateNoTraffic: "Ancora nessun traffico sul percorso",
    ignoresHint:
      "È stato eseguito da quando il percorso è impostato, ma niente del suo traffico è passato da lì.",
    notEnforcedHint:
      "Questo server non può vincolarlo al percorso, quindi potrebbe ancora collegarsi direttamente.",
    lastTraffic: (ago: string) => `Ultimo traffico sul percorso ${ago}`,
    pendingSave: "Vale dopo il salvataggio",

    save: "Salva",
    saving: "Salvataggio…",
    saved: "Percorso di rete salvato.",
    saveFailed: "Impossibile salvare il percorso di rete",
    decidePassword:
      "La password salvata appartiene all'indirizzo del proxy e al nome utente precedenti e non viene inviata ad altri. Scrivi la password dei nuovi, oppure scegli di continuare senza.",
    noPassword: "Continua senza password (quella salvata viene rimossa)",
    decideAuthKey:
      "La chiave salvata appartiene al nodo di uscita precedente. Scrivine una per quello nuovo, oppure scegli di continuare senza.",
    noAuthKey: "Continua senza chiave di autenticazione (quella salvata viene rimossa)",
    askedPasswordTitle: "Scrivi di nuovo la password del proxy",
    askedPasswordText:
      "Una password è stata salvata con una versione precedente o di prova di palaia, e palaia non può sapere a quale indirizzo del proxy appartiene. Non viene usata. Scrivi la password dell'indirizzo mostrato qui, oppure scegli di continuare senza.",
    withoutPassword: "Continua senza password",
    askedAuthKeyTitle: "Scrivi di nuovo la chiave di autenticazione Tailscale",
    askedAuthKeyText:
      "Una chiave è stata salvata con una versione precedente o di prova di palaia, e palaia non può sapere a quale nodo di uscita appartiene. Non viene usata. Scrivine una per il nodo di uscita mostrato qui, oppure scegli di continuare senza.",
    withoutAuthKey: "Continua senza chiave di autenticazione",
    staleTitle: "Il percorso di rete è stato modificato altrove",
    staleText:
      "Non è stato salvato nulla. Il modulo mostra ora le impostazioni attuali. Rifai la tua modifica.",
  },
});
