/**
 * The cloud access step's texts (CloudStep.tsx), in every language — see
 * `lib/i18n.ts`. The self-test's results are worded here from the hub's
 * result codes; addresses, status numbers and a connection error's own
 * wording come in as values and stay as the hub sent them. Tailscale's own labels (DNS › Enable HTTPS, Access controls ›
 * Add Funnel to policy) stay in English in both: its admin console says them
 * that way.
 */
import type { ReactNode } from "react";

import { defineMessages } from "../../lib/i18n";

/** `text` with its first letter capitalised, for a sentence that starts
 * with a part named by a value ("the dashboard" → "The dashboard"). */
const sentence = (text: string): string => text.charAt(0).toUpperCase() + text.slice(1);

export const cloudStepMessages = defineMessages("cloudStep", {
  en: {
    checkDiscovery: "Sign-in details",
    checkMcp: "AI connection",
    checkGateway: "Credentials for your devices",
    checkAdminPrivate: "Admin stays private",
    checkDashboardPrivate: "Dashboard stays private",
    addressError: "Use the https:// address only, without a path.",
    turnOnTitle: "Turn on cloud access",
    turnOnText:
      "ChatGPT and Claude connect to palaia over the internet. They reach only palaia's " +
      "AI connection, at a secure web address, and each one signs in with your account. " +
      "This dashboard stays on your private network.",
    notNow: "Not now",
    turnOn: "Turn on cloud access",
    publicAddress: "Public address",
    hintFromInstall: "Set up during installation (Tailscale Funnel).",
    hintManual: "The https address that leads to palaia's cloud entry on the server.",
    addressPlaceholder: "https://palaia.your-tailnet.ts.net",
    noAddressYet: "I don't have an address yet",
    runOnce: (suffix: ReactNode) => (
      <>
        Run this once on the server. Tailscale then shows the address (it ends in {suffix}). If
        it prints a link first, open it and allow Funnel.
      </>
    ),
    noTerminal:
      "No terminal on the server? If palaia was set up with its installer or setup file, " +
      "paste this line into your provider’s web console instead. It keeps your data, opens " +
      "only the AI connection and restarts palaia. Reload this page afterwards and the " +
      "address is filled in.",
    cantOpenLink: (host: ReactNode) => (
      <>
        If it prints a {host} link you can’t open: in Tailscale’s admin console, choose{" "}
        <strong>DNS</strong> → <strong>Enable HTTPS</strong> and{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong>, then run the
        line again.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel works too: point it at {target} on the server.</>
    ),
    portClosedTitle: "Port 8422 is probably closed on this computer",
    portClosedText:
      "The command palaia was started with leaves out the port a tunnel needs. Run these in Terminal or PowerShell, one after the other. The first checks that the port is free. If it reports an error, another program uses port 8422: close that program first. Run the second only once the first worked. It removes the two containers and starts them again with that port. Then reload this page.",
    portClosedCopy: (step: number) => `Copy step ${step}`,
    portClosedAdapt:
      "Your data stays in its volume. If you changed a name, port or volume when you installed palaia, change it here the same way. Otherwise an empty palaia starts.",
    restartsOnce: "palaia then restarts once. If it asks afterwards, sign in with your account.",
    restartTitle: "Restart palaia to turn on cloud access",
    yourPublicAddress: "your public address",
    restartText: (address: ReactNode) => (
      <>
        Cloud access is saved for {address}. After the restart, setup continues here. If palaia
        asks, sign in with your account.
      </>
    ),
    worksTitle: "Cloud access works",
    checkingTitle: "Checking cloud access",
    checkText: (address: ReactNode) => (
      <>palaia checks its public address {address} the way ChatGPT and Claude reach it.</>
    ),
    checking: "Checking…",
    checkAgain: "Check again",
    continue: "Continue",
    passed: "Passed",
    notYet: "Not yet",
    notReachableTitle: "Not reachable yet",
    notReachableText:
      "A new address can take a few minutes to work. palaia checks again by itself every few " +
      "seconds.",
    notWorkingTitle: "Not working yet",
    // What each check found (issue 734), worded from the hub's result code
    // and values (`palaia_hub.modes.selftest.SelfTestCode`).
    adminArea: "the admin area",
    dashboardArea: "the dashboard",
    signinFound: (issuer: string) => `Sign-in details found for ${issuer}.`,
    aiConnectionAnswers: "The AI connection answers and asks for sign-in.",
    gatewayAnswers: "Your devices can reach palaia's credentials here and must sign in.",
    gatewayNotAnswering: (url: string, status: string, port: string) =>
      `${url} answered with HTTP ${status} instead of palaia. Point the tunnel at palaia's ` +
      `cloud entry (port ${port} on the server).`,
    staysPrivate: (what: string) => `${sentence(what)} stays private.`,
    redirected: (url: string, location: string) =>
      `${url} redirects to ${location} instead of answering, so the address does not lead to ` +
      "palaia's cloud entry.",
    cloudAccessOff:
      "The tunnel reaches palaia, but cloud access is off. Turn it on in Settings › Access & " +
      "sign-in and restart palaia.",
    wrongStatus: (url: string, status: string) =>
      `${url} answered with HTTP ${status}, not with palaia's sign-in details.`,
    notSigninDetails: (url: string) => `${url} answered, but not with palaia's sign-in details.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} names the sign-in address ${seen}, but palaia's is ${issuer}. Use the same ` +
      "public address for both.",
    noIssuer: (url: string, issuer: string) =>
      `${url} names no sign-in address, but palaia's is ${issuer}. Use the same public ` +
      "address for both.",
    noSignInRequest: (url: string, status: string) =>
      `${url} answered with HTTP ${status} instead of asking the AI app to sign in.`,
    exposed: (what: string, port: string, hubPort: string) =>
      `${sentence(what)} answers at this public address. Point the tunnel at palaia's cloud ` +
      `entry (port ${port} on the server), not at the dashboard (port ${hubPort}).`,
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (a redirect to ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (a sign-in prompt)`,
    notRefused: (url: string, answer: string, what: string, port: string) =>
      `${url} answered with ${answer} instead of refusing, so palaia can't confirm that ` +
      `${what} stays private. Point the tunnel at palaia's cloud entry (port ${port} on the ` +
      "server), which refuses it.",
    unconfirmed: (what: string, reason: string) =>
      `palaia can't confirm that ${what} stays private: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Nothing answered at ${url} within ${seconds} seconds.`,
    tooSlow: (address: string, seconds: string) =>
      `Checking ${address} took longer than ${seconds} seconds.`,
    connectFailed: (url: string, reason: string) => `Couldn't connect to ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "The address"} is not an https:// address. ChatGPT and Claude connect ` +
      "only over https, so enter your tunnel's public https address.",
    badPort: (address: string) => `${address} has no valid port.`,
    notResolving: (host: string) =>
      `${host} doesn't lead anywhere yet (its name is not known yet). A new public address ` +
      "can take a few minutes. Check again shortly.",
    notPublic: (host: string, addresses: string) =>
      `${host} leads to ${addresses}, which is not a public address. Enter the public https ` +
      "address your tunnel gives palaia.",
    nothingToCheck: "There was nothing to check.",
  },
  de: {
    checkDiscovery: "Anmeldedaten",
    checkMcp: "KI-Verbindung",
    checkGateway: "Zugangsdaten für deine Geräte",
    checkAdminPrivate: "Verwaltung bleibt privat",
    checkDashboardPrivate: "Dashboard bleibt privat",
    addressError: "Nimm nur die https://-Adresse, ohne Pfad.",
    turnOnTitle: "Cloud-Zugang einschalten",
    turnOnText:
      "ChatGPT und Claude verbinden sich über das Internet mit palaia. Sie erreichen nur " +
      "palaias KI-Verbindung, unter einer sicheren Webadresse, und jede App meldet sich mit " +
      "deinem Konto an. Dieses Dashboard bleibt in deinem privaten Netzwerk.",
    notNow: "Nicht jetzt",
    turnOn: "Cloud-Zugang einschalten",
    publicAddress: "Öffentliche Adresse",
    hintFromInstall: "Bei der Installation eingerichtet (Tailscale Funnel).",
    hintManual: "Die https-Adresse, die auf dem Server zu palaias Cloud-Eingang führt.",
    addressPlaceholder: "https://palaia.dein-tailnet.ts.net",
    noAddressYet: "Ich habe noch keine Adresse",
    runOnce: (suffix: ReactNode) => (
      <>
        Führ das einmal auf dem Server aus. Tailscale zeigt dann die Adresse an (sie endet auf{" "}
        {suffix}). Gibt es zuerst einen Link aus, öffne ihn und erlaube Funnel.
      </>
    ),
    noTerminal:
      "Kein Terminal auf dem Server? Wenn palaia mit seinem Installationsprogramm oder seiner " +
      "Setup-Datei eingerichtet wurde, füg stattdessen diese Zeile in die Web-Konsole deines " +
      "Anbieters ein. Sie behält deine Daten, öffnet nur die KI-Verbindung und startet palaia " +
      "neu. Lad danach diese Seite neu, dann ist die Adresse schon eingetragen.",
    cantOpenLink: (host: ReactNode) => (
      <>
        Gibt es einen {host}-Link aus, den du nicht öffnen kannst: Wähl in der Admin-Konsole von
        Tailscale <strong>DNS</strong> → <strong>Enable HTTPS</strong> und{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong> und führ die
        Zeile dann noch einmal aus.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel geht auch: Richte ihn auf dem Server auf {target}.</>
    ),
    portClosedTitle: "Port 8422 ist auf diesem Rechner wahrscheinlich zu",
    portClosedText:
      "In dem Befehl, mit dem palaia gestartet wurde, fehlt der Port, den ein Tunnel braucht. Führ diese Befehle nacheinander im Terminal oder in PowerShell aus. Der erste prüft, ob der Port frei ist. Meldet er einen Fehler, benutzt ein anderes Programm den Port 8422: Beende es zuerst. Führ den zweiten erst aus, wenn der erste geklappt hat. Er entfernt die beiden Container und startet sie mit diesem Port neu. Lad danach diese Seite neu.",
    portClosedCopy: (step: number) => `Schritt ${step} kopieren`,
    portClosedAdapt:
      "Deine Daten bleiben in ihrem Volume. Hast du bei der Installation einen Namen, einen Port oder das Volume geändert, ändere es hier genauso. Sonst startet ein leeres palaia.",
    restartsOnce:
      "Danach startet palaia einmal neu. Wenn es danach fragt, melde dich mit deinem Konto an.",
    restartTitle: "Starte palaia neu, um den Cloud-Zugang einzuschalten",
    yourPublicAddress: "deine öffentliche Adresse",
    restartText: (address: ReactNode) => (
      <>
        Der Cloud-Zugang ist für {address} gespeichert. Nach dem Neustart geht die Einrichtung hier
        weiter. Wenn palaia danach fragt, melde dich mit deinem Konto an.
      </>
    ),
    worksTitle: "Der Cloud-Zugang funktioniert",
    checkingTitle: "Der Cloud-Zugang wird geprüft",
    checkText: (address: ReactNode) => (
      <>palaia prüft seine öffentliche Adresse {address} so, wie ChatGPT und Claude sie erreichen.</>
    ),
    checking: "Wird geprüft…",
    checkAgain: "Noch einmal prüfen",
    continue: "Weiter",
    passed: "Bestanden",
    notYet: "Noch nicht",
    notReachableTitle: "Noch nicht erreichbar",
    notReachableText:
      "Eine neue Adresse kann ein paar Minuten brauchen, bis sie funktioniert. palaia prüft " +
      "alle paar Sekunden von selbst noch einmal.",
    notWorkingTitle: "Funktioniert noch nicht",
    adminArea: "die Verwaltung",
    dashboardArea: "das Dashboard",
    signinFound: (issuer: string) => `Anmeldedaten für ${issuer} gefunden.`,
    aiConnectionAnswers: "Die KI-Verbindung antwortet und verlangt eine Anmeldung.",
    gatewayAnswers:
      "Deine Geräte erreichen palaias Zugangsdaten hier und müssen sich anmelden.",
    gatewayNotAnswering: (url: string, status: string, port: string) =>
      `${url} hat mit HTTP ${status} geantwortet statt palaia. Richte den Tunnel auf ` +
      `palaias Cloud-Eingang (Port ${port} auf dem Server).`,
    staysPrivate: (what: string) => `${sentence(what)} bleibt privat.`,
    redirected: (url: string, location: string) =>
      `${url} leitet auf ${location} weiter, statt zu antworten. Die Adresse führt also ` +
      "nicht zu palaias Cloud-Eingang.",
    cloudAccessOff:
      "Der Tunnel erreicht palaia, aber der Cloud-Zugang ist aus. Schalt ihn unter Einstellungen › Zugang & Anmeldung ein und starte palaia neu.",
    wrongStatus: (url: string, status: string) =>
      `${url} hat mit HTTP ${status} geantwortet, nicht mit palaias Anmeldedaten.`,
    notSigninDetails: (url: string) =>
      `${url} hat geantwortet, aber nicht mit palaias Anmeldedaten.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} nennt die Anmeldeadresse ${seen}, palaias ist aber ${issuer}. Nimm für beides ` +
      "dieselbe öffentliche Adresse.",
    noIssuer: (url: string, issuer: string) =>
      `${url} nennt keine Anmeldeadresse, palaias ist aber ${issuer}. Nimm für beides ` +
      "dieselbe öffentliche Adresse.",
    noSignInRequest: (url: string, status: string) =>
      `${url} hat mit HTTP ${status} geantwortet, statt die KI-App um eine Anmeldung zu bitten.`,
    exposed: (what: string, port: string, hubPort: string) =>
      `${sentence(what)} antwortet unter dieser öffentlichen Adresse. Richte den Tunnel auf ` +
      `palaias Cloud-Eingang (Port ${port} auf dem Server), nicht auf das Dashboard (Port ${hubPort}).`,
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (eine Weiterleitung auf ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (eine Anmeldeaufforderung)`,
    notRefused: (url: string, answer: string, what: string, port: string) =>
      `${url} hat mit ${answer} geantwortet, statt abzulehnen. palaia kann also nicht ` +
      `bestätigen, dass ${what} privat bleibt. Richte den Tunnel auf palaias Cloud-Eingang ` +
      `(Port ${port} auf dem Server). Der lehnt das ab.`,
    unconfirmed: (what: string, reason: string) =>
      `palaia kann nicht bestätigen, dass ${what} privat bleibt: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Unter ${url} hat innerhalb von ${seconds} Sekunden nichts geantwortet.`,
    tooSlow: (address: string, seconds: string) =>
      `Die Prüfung von ${address} hat länger als ${seconds} Sekunden gedauert.`,
    connectFailed: (url: string, reason: string) => `Keine Verbindung zu ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "Die Adresse"} ist keine https://-Adresse. ChatGPT und Claude verbinden ` +
      "sich nur über https, also trag die öffentliche https-Adresse deines Tunnels ein.",
    badPort: (address: string) => `${address} hat keinen gültigen Port.`,
    notResolving: (host: string) =>
      `${host} führt noch nirgendwohin (der Name ist noch nicht bekannt). Eine neue ` +
      "öffentliche Adresse kann ein paar Minuten brauchen. Prüf gleich noch einmal.",
    notPublic: (host: string, addresses: string) =>
      `${host} führt zu ${addresses}, und das ist keine öffentliche Adresse. Trag die ` +
      "öffentliche https-Adresse ein, die dein Tunnel palaia gibt.",
    nothingToCheck: "Es gab nichts zu prüfen.",
  },
  es: {
    checkDiscovery: "Datos de inicio de sesión",
    checkMcp: "Conexión de IA",
    checkGateway: "Credenciales para tus dispositivos",
    checkAdminPrivate: "La administración sigue siendo privada",
    checkDashboardPrivate: "El panel sigue siendo privado",
    addressError: "Usa solo la dirección https://, sin ruta.",
    turnOnTitle: "Activar el acceso en la nube",
    turnOnText:
      "ChatGPT y Claude se conectan a palaia por internet. Solo llegan a la conexión de IA de " +
      "palaia, en una dirección web segura, y cada una inicia sesión con tu cuenta. Este panel " +
      "se queda en tu red privada.",
    notNow: "Ahora no",
    turnOn: "Activar el acceso en la nube",
    publicAddress: "Dirección pública",
    hintFromInstall: "Configurado durante la instalación (Tailscale Funnel).",
    hintManual: "La dirección https que lleva a la entrada de nube de palaia en el servidor.",
    addressPlaceholder: "https://palaia.tu-tailnet.ts.net",
    noAddressYet: "Todavía no tengo una dirección",
    runOnce: (suffix: ReactNode) => (
      <>
        Ejecuta esto una vez en el servidor. Tailscale muestra entonces la dirección (termina en{" "}
        {suffix}). Si antes imprime un enlace, ábrelo y permite Funnel.
      </>
    ),
    noTerminal:
      "¿No tienes terminal en el servidor? Si palaia se configuró con su instalador o su " +
      "archivo de configuración, pega esta línea en la consola web de tu proveedor. Conserva " +
      "tus datos, abre solo la conexión de IA y reinicia palaia. Vuelve a cargar esta página " +
      "después y la dirección ya estará rellena.",
    cantOpenLink: (host: ReactNode) => (
      <>
        Si imprime un enlace de {host} que no puedes abrir: en la consola de administración de
        Tailscale, elige <strong>DNS</strong> → <strong>Enable HTTPS</strong> y{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong>, y vuelve a
        ejecutar la línea.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel también sirve: apúntalo a {target} en el servidor.</>
    ),
    portClosedTitle: "El puerto 8422 está probablemente cerrado en este equipo",
    portClosedText:
      "Al comando con el que se inició palaia le falta el puerto que necesita un túnel. Ejecuta estos comandos en Terminal o PowerShell, uno tras otro. El primero comprueba que el puerto está libre. Si da un error, otro programa usa el puerto 8422: ciérralo primero. Ejecuta el segundo solo cuando el primero haya funcionado. Quita los dos contenedores y los inicia de nuevo con ese puerto. Después recarga esta página.",
    portClosedCopy: (step: number) => `Copiar el paso ${step}`,
    portClosedAdapt:
      "Tus datos se conservan en su volumen. Si cambiaste un nombre, un puerto o el volumen al instalar palaia, cámbialo aquí igual. Si no, se inicia un palaia vacío.",
    restartsOnce: "Después palaia se reinicia una vez. Si te lo pide, inicia sesión con tu cuenta.",
    restartTitle: "Reinicia palaia para activar el acceso en la nube",
    yourPublicAddress: "tu dirección pública",
    restartText: (address: ReactNode) => (
      <>
        El acceso en la nube está guardado para {address}. Después del reinicio, la configuración
        continúa aquí. Si palaia lo pide, inicia sesión con tu cuenta.
      </>
    ),
    worksTitle: "El acceso en la nube funciona",
    checkingTitle: "Comprobando el acceso en la nube",
    checkText: (address: ReactNode) => (
      <>palaia comprueba su dirección pública {address} como la alcanzan ChatGPT y Claude.</>
    ),
    checking: "Comprobando…",
    checkAgain: "Comprobar de nuevo",
    continue: "Continuar",
    passed: "Superada",
    notYet: "Todavía no",
    notReachableTitle: "Todavía no se puede acceder",
    notReachableText:
      "Una dirección nueva puede tardar unos minutos en funcionar. palaia vuelve a comprobar " +
      "sola cada pocos segundos.",
    notWorkingTitle: "Todavía no funciona",
    adminArea: "la administración",
    dashboardArea: "el panel",
    signinFound: (issuer: string) => `Datos de inicio de sesión encontrados para ${issuer}.`,
    aiConnectionAnswers: "La conexión de IA responde y pide iniciar sesión.",
    gatewayAnswers: "Tus dispositivos llegan aquí a las credenciales de palaia y deben iniciar sesión.",
    gatewayNotAnswering: (url: string, status: string, port: string) =>
      `${url} respondió con HTTP ${status} en lugar de palaia. Apunta el túnel a la entrada de ` +
      `nube de palaia (puerto ${port} en el servidor).`,
    staysPrivate: (what: string) => `${sentence(what)} sigue siendo de acceso privado.`,
    redirected: (url: string, location: string) =>
      `${url} redirige a ${location} en lugar de responder, así que la dirección no lleva a ` +
      "la entrada de nube de palaia.",
    cloudAccessOff:
      "El túnel llega a palaia, pero el acceso en la nube está desactivado. Actívalo en " +
      "Ajustes › Acceso e inicio de sesión y reinicia palaia.",
    wrongStatus: (url: string, status: string) =>
      `${url} respondió con HTTP ${status}, no con los datos de inicio de sesión de palaia.`,
    notSigninDetails: (url: string) =>
      `${url} respondió, pero no con los datos de inicio de sesión de palaia.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} indica la dirección de inicio de sesión ${seen}, pero la de palaia es ${issuer}. ` +
      "Usa la misma dirección pública para ambas.",
    noIssuer: (url: string, issuer: string) =>
      `${url} no indica ninguna dirección de inicio de sesión, pero la de palaia es ${issuer}. ` +
      "Usa la misma dirección pública para ambas.",
    noSignInRequest: (url: string, status: string) =>
      `${url} respondió con HTTP ${status} en lugar de pedir a la app de IA que inicie sesión.`,
    exposed: (what: string, port: string, hubPort: string) =>
      `${sentence(what)} responde en esta dirección pública. Apunta el túnel a la entrada de ` +
      `nube de palaia (puerto ${port} en el servidor), no al panel (puerto ${hubPort}).`,
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (una redirección a ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (una petición de inicio de sesión)`,
    notRefused: (url: string, answer: string, what: string, port: string) =>
      `${url} respondió con ${answer} en lugar de rechazar, así que palaia no puede confirmar ` +
      `que ${what} sigue siendo de acceso privado. Apunta el túnel a la entrada de nube de palaia ` +
      `(puerto ${port} en el servidor), que lo rechaza.`,
    unconfirmed: (what: string, reason: string) =>
      `palaia no puede confirmar que ${what} sigue siendo de acceso privado: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Nada respondió en ${url} en ${seconds} segundos.`,
    tooSlow: (address: string, seconds: string) =>
      `Comprobar ${address} tardó más de ${seconds} segundos.`,
    connectFailed: (url: string, reason: string) => `No se pudo conectar con ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "La dirección"} no es una dirección https://. ChatGPT y Claude se conectan ` +
      "solo por https, así que introduce la dirección https pública de tu túnel.",
    badPort: (address: string) => `${address} no tiene un puerto válido.`,
    notResolving: (host: string) =>
      `${host} todavía no lleva a ningún sitio (su nombre aún no se conoce). Una dirección ` +
      "pública nueva puede tardar unos minutos. Vuelve a comprobar en un momento.",
    notPublic: (host: string, addresses: string) =>
      `${host} lleva a ${addresses}, que no es una dirección pública. Introduce la dirección ` +
      "https pública que tu túnel da a palaia.",
    nothingToCheck: "No había nada que comprobar.",
  },
  fr: {
    checkDiscovery: "Informations de connexion",
    checkMcp: "Connexion d'IA",
    checkGateway: "Identifiants pour tes appareils",
    checkAdminPrivate: "L'administration reste privée",
    checkDashboardPrivate: "Le tableau de bord reste privé",
    addressError: "Utilise uniquement l'adresse https://, sans chemin.",
    turnOnTitle: "Activer l'accès cloud",
    turnOnText:
      "ChatGPT et Claude se connectent à palaia par internet. Ils n'atteignent que la " +
      "connexion d'IA de palaia, à une adresse web sécurisée, et chacun se connecte avec ton " +
      "compte. Ce tableau de bord reste sur ton réseau privé.",
    notNow: "Pas maintenant",
    turnOn: "Activer l'accès cloud",
    publicAddress: "Adresse publique",
    hintFromInstall: "Configuré lors de l'installation (Tailscale Funnel).",
    hintManual: "L'adresse https qui mène à l'entrée cloud de palaia sur le serveur.",
    addressPlaceholder: "https://palaia.ton-tailnet.ts.net",
    noAddressYet: "Je n'ai pas encore d'adresse",
    runOnce: (suffix: ReactNode) => (
      <>
        Exécute ceci une fois sur le serveur. Tailscale affiche ensuite l'adresse (elle se
        termine par {suffix}). S'il affiche d'abord un lien, ouvre-le et autorise Funnel.
      </>
    ),
    noTerminal:
      "Pas de terminal sur le serveur ? Si palaia a été configuré avec son installateur ou son " +
      "fichier de configuration, colle plutôt cette ligne dans la console web de ton " +
      "fournisseur. Elle conserve tes données, n'ouvre que la connexion d'IA et redémarre " +
      "palaia. Recharge ensuite cette page et l'adresse sera déjà remplie.",
    cantOpenLink: (host: ReactNode) => (
      <>
        S'il affiche un lien {host} que tu ne peux pas ouvrir : dans la console d'administration
        de Tailscale, choisis <strong>DNS</strong> → <strong>Enable HTTPS</strong> et{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong>, puis exécute
        à nouveau la ligne.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Cloudflare Tunnel fonctionne aussi : dirige-le vers {target} sur le serveur.</>
    ),
    portClosedTitle: "Le port 8422 est probablement fermé sur cet ordinateur",
    portClosedText:
      "Il manque à la commande qui a démarré palaia le port dont un tunnel a besoin. Lance ces commandes dans Terminal ou PowerShell, l'une après l'autre. La première vérifie que le port est libre. Si elle signale une erreur, un autre programme utilise le port 8422 : ferme-le d'abord. Lance la deuxième seulement quand la première a réussi. Elle retire les deux conteneurs et les redémarre avec ce port. Recharge ensuite cette page.",
    portClosedCopy: (step: number) => `Copier l'étape ${step}`,
    portClosedAdapt:
      "Tes données restent dans leur volume. Si tu as changé un nom, un port ou le volume en installant palaia, change-le ici de la même façon. Sinon, c'est un palaia vide qui démarre.",
    restartsOnce:
      "palaia redémarre ensuite une fois. S'il te le demande, connecte-toi avec ton compte.",
    restartTitle: "Redémarre palaia pour activer l'accès cloud",
    yourPublicAddress: "ton adresse publique",
    restartText: (address: ReactNode) => (
      <>
        L'accès cloud est enregistré pour {address}. Après le redémarrage, la configuration continue
        ici. Si palaia te le demande, connecte-toi avec ton compte.
      </>
    ),
    worksTitle: "L'accès cloud fonctionne",
    checkingTitle: "Vérification de l'accès cloud",
    checkText: (address: ReactNode) => (
      <>palaia vérifie son adresse publique {address} comme le font ChatGPT et Claude.</>
    ),
    checking: "Vérification…",
    checkAgain: "Vérifier à nouveau",
    continue: "Continuer",
    passed: "Réussi",
    notYet: "Pas encore",
    notReachableTitle: "Pas encore joignable",
    notReachableText:
      "Une nouvelle adresse peut mettre quelques minutes à fonctionner. palaia revérifie " +
      "d'elle-même toutes les quelques secondes.",
    notWorkingTitle: "Ne fonctionne pas encore",
    adminArea: "l'administration",
    dashboardArea: "le tableau de bord",
    signinFound: (issuer: string) => `Informations de connexion trouvées pour ${issuer}.`,
    aiConnectionAnswers: "La connexion d'IA répond et demande une connexion.",
    gatewayAnswers:
      "Tes appareils joignent ici les identifiants de palaia et doivent se connecter.",
    gatewayNotAnswering: (url: string, status: string, port: string) =>
      `${url} a répondu par HTTP ${status} au lieu de palaia. Dirige le tunnel vers l'entrée ` +
      `cloud de palaia (port ${port} sur le serveur).`,
    staysPrivate: (what: string) => `${sentence(what)} reste en accès privé.`,
    redirected: (url: string, location: string) =>
      `${url} redirige vers ${location} au lieu de répondre, donc l'adresse ne mène pas à ` +
      "l'entrée cloud de palaia.",
    cloudAccessOff:
      "Le tunnel atteint palaia, mais l'accès cloud est désactivé. Active-le dans Réglages › Accès et connexion et redémarre palaia.",
    wrongStatus: (url: string, status: string) =>
      `${url} a répondu par HTTP ${status}, et non avec les informations de connexion de palaia.`,
    notSigninDetails: (url: string) =>
      `${url} a répondu, mais pas avec les informations de connexion de palaia.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} indique l'adresse de connexion ${seen}, mais celle de palaia est ${issuer}. ` +
      "Utilise la même adresse publique pour les deux.",
    noIssuer: (url: string, issuer: string) =>
      `${url} n'indique aucune adresse de connexion, mais celle de palaia est ${issuer}. ` +
      "Utilise la même adresse publique pour les deux.",
    noSignInRequest: (url: string, status: string) =>
      `${url} a répondu par HTTP ${status} au lieu de demander à l'app d'IA de se connecter.`,
    exposed: (what: string, port: string, hubPort: string) =>
      `${sentence(what)} répond à cette adresse publique. Dirige le tunnel vers l'entrée cloud ` +
      `de palaia (port ${port} sur le serveur), pas vers le tableau de bord (port ${hubPort}).`,
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (une redirection vers ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (une demande de connexion)`,
    notRefused: (url: string, answer: string, what: string, port: string) =>
      `${url} a répondu par ${answer} au lieu de refuser, donc palaia ne peut pas confirmer ` +
      `que ${what} reste en accès privé. Dirige le tunnel vers l'entrée cloud de palaia (port ${port} sur ` +
      "le serveur), qui le refuse.",
    unconfirmed: (what: string, reason: string) =>
      `palaia ne peut pas confirmer que ${what} reste en accès privé : ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Rien n'a répondu à ${url} en ${seconds} secondes.`,
    tooSlow: (address: string, seconds: string) =>
      `La vérification de ${address} a pris plus de ${seconds} secondes.`,
    connectFailed: (url: string, reason: string) => `Connexion impossible à ${url} : ${reason}`,
    notHttps: (address: string) =>
      `${address || "L'adresse"} n'est pas une adresse https://. ChatGPT et Claude se ` +
      "connectent uniquement en https, saisis donc l'adresse https publique de ton tunnel.",
    badPort: (address: string) => `${address} n'a pas de port valide.`,
    notResolving: (host: string) =>
      `${host} ne mène encore nulle part (son nom n'est pas encore connu). Une nouvelle ` +
      "adresse publique peut mettre quelques minutes. Revérifie dans un instant.",
    notPublic: (host: string, addresses: string) =>
      `${host} mène à ${addresses}, qui n'est pas une adresse publique. Saisis l'adresse https ` +
      "publique que ton tunnel donne à palaia.",
    nothingToCheck: "Il n'y avait rien à vérifier.",
  },
  it: {
    checkDiscovery: "Dati di accesso",
    checkMcp: "Connessione AI",
    checkGateway: "Credenziali per i tuoi dispositivi",
    checkAdminPrivate: "L'amministrazione resta privata",
    checkDashboardPrivate: "La dashboard resta privata",
    addressError: "Usa solo l'indirizzo https://, senza percorso.",
    turnOnTitle: "Attiva l'accesso cloud",
    turnOnText:
      "ChatGPT e Claude si collegano a palaia tramite internet. Raggiungono solo la " +
      "connessione AI di palaia, a un indirizzo web sicuro, e ognuno accede con il tuo " +
      "account. Questa dashboard resta nella tua rete privata.",
    notNow: "Non ora",
    turnOn: "Attiva l'accesso cloud",
    publicAddress: "Indirizzo pubblico",
    hintFromInstall: "Configurato durante l'installazione (Tailscale Funnel).",
    hintManual: "L'indirizzo https che porta all'ingresso cloud di palaia sul server.",
    addressPlaceholder: "https://palaia.tua-tailnet.ts.net",
    noAddressYet: "Non ho ancora un indirizzo",
    runOnce: (suffix: ReactNode) => (
      <>
        Esegui questo una volta sul server. Tailscale mostra poi l'indirizzo (finisce con{" "}
        {suffix}). Se prima stampa un link, aprilo e consenti Funnel.
      </>
    ),
    noTerminal:
      "Nessun terminale sul server? Se palaia è stato configurato con il suo installer o il " +
      "suo file di configurazione, incolla invece questa riga nella console web del tuo " +
      "provider. Mantiene i tuoi dati, apre solo la connessione AI e riavvia palaia. Ricarica " +
      "poi questa pagina e l'indirizzo sarà già compilato.",
    cantOpenLink: (host: ReactNode) => (
      <>
        Se stampa un link {host} che non riesci ad aprire: nella console di amministrazione di
        Tailscale scegli <strong>DNS</strong> → <strong>Enable HTTPS</strong> e{" "}
        <strong>Access controls</strong> → <strong>Add Funnel to policy</strong>, poi esegui di
        nuovo la riga.
      </>
    ),
    cloudflare: (target: ReactNode) => (
      <>Funziona anche Cloudflare Tunnel: puntalo a {target} sul server.</>
    ),
    portClosedTitle: "La porta 8422 è probabilmente chiusa su questo computer",
    portClosedText:
      "Nel comando con cui è stato avviato palaia manca la porta che serve a un tunnel. Esegui questi comandi in Terminal o PowerShell, uno dopo l'altro. Il primo controlla che la porta sia libera. Se segnala un errore, un altro programma usa la porta 8422: chiudilo prima. Esegui il secondo solo quando il primo è riuscito. Rimuove i due container e li riavvia con quella porta. Poi ricarica questa pagina.",
    portClosedCopy: (step: number) => `Copia il passaggio ${step}`,
    portClosedAdapt:
      "I tuoi dati restano nel loro volume. Se hai cambiato un nome, una porta o il volume quando hai installato palaia, cambialo qui allo stesso modo. Altrimenti si avvia un palaia vuoto.",
    restartsOnce: "Poi palaia si riavvia una volta. Se lo chiede, accedi con il tuo account.",
    restartTitle: "Riavvia palaia per attivare l'accesso cloud",
    yourPublicAddress: "il tuo indirizzo pubblico",
    restartText: (address: ReactNode) => (
      <>
        L'accesso cloud è salvato per {address}. Dopo il riavvio, la configurazione continua qui. Se
        palaia lo chiede, accedi con il tuo account.
      </>
    ),
    worksTitle: "L'accesso cloud funziona",
    checkingTitle: "Controllo dell'accesso cloud",
    checkText: (address: ReactNode) => (
      <>palaia controlla il suo indirizzo pubblico {address} come lo raggiungono ChatGPT e Claude.</>
    ),
    checking: "Controllo in corso…",
    checkAgain: "Controlla di nuovo",
    continue: "Continua",
    passed: "Superato",
    notYet: "Non ancora",
    notReachableTitle: "Non ancora raggiungibile",
    notReachableText:
      "Un nuovo indirizzo può impiegare qualche minuto per funzionare. palaia ricontrolla da " +
      "sola ogni pochi secondi.",
    notWorkingTitle: "Non funziona ancora",
    adminArea: "l'amministrazione",
    dashboardArea: "la dashboard",
    signinFound: (issuer: string) => `Dati di accesso trovati per ${issuer}.`,
    aiConnectionAnswers: "La connessione AI risponde e chiede di accedere.",
    gatewayAnswers: "I tuoi dispositivi raggiungono qui le credenziali di palaia e devono accedere.",
    gatewayNotAnswering: (url: string, status: string, port: string) =>
      `${url} ha risposto con HTTP ${status} invece di palaia. Punta il tunnel all'ingresso ` +
      `cloud di palaia (porta ${port} sul server).`,
    staysPrivate: (what: string) => `${sentence(what)} resta privata.`,
    redirected: (url: string, location: string) =>
      `${url} reindirizza a ${location} invece di rispondere, quindi l'indirizzo non porta ` +
      "all'ingresso cloud di palaia.",
    cloudAccessOff:
      "Il tunnel raggiunge palaia, ma l'accesso cloud è disattivato. Attivalo in Impostazioni › Accesso e login e riavvia palaia.",
    wrongStatus: (url: string, status: string) =>
      `${url} ha risposto con HTTP ${status}, non con i dati di accesso di palaia.`,
    notSigninDetails: (url: string) =>
      `${url} ha risposto, ma non con i dati di accesso di palaia.`,
    otherIssuer: (url: string, seen: string, issuer: string) =>
      `${url} indica l'indirizzo di accesso ${seen}, ma quello di palaia è ${issuer}. Usa lo ` +
      "stesso indirizzo pubblico per entrambi.",
    noIssuer: (url: string, issuer: string) =>
      `${url} non indica nessun indirizzo di accesso, ma quello di palaia è ${issuer}. Usa lo ` +
      "stesso indirizzo pubblico per entrambi.",
    noSignInRequest: (url: string, status: string) =>
      `${url} ha risposto con HTTP ${status} invece di chiedere all'app di AI di accedere.`,
    exposed: (what: string, port: string, hubPort: string) =>
      `${sentence(what)} risponde a questo indirizzo pubblico. Punta il tunnel all'ingresso ` +
      `cloud di palaia (porta ${port} sul server), non alla dashboard (porta ${hubPort}).`,
    answerStatus: (status: string) => `HTTP ${status}`,
    answerRedirect: (status: string, location: string) =>
      `HTTP ${status} (un reindirizzamento a ${location})`,
    answerSignIn: (status: string) => `HTTP ${status} (una richiesta di accesso)`,
    notRefused: (url: string, answer: string, what: string, port: string) =>
      `${url} ha risposto con ${answer} invece di rifiutare, quindi palaia non può confermare ` +
      `che ${what} resti privata. Punta il tunnel all'ingresso cloud di palaia (porta ${port} sul ` +
      "server), che lo rifiuta.",
    unconfirmed: (what: string, reason: string) =>
      `palaia non può confermare che ${what} resti privata: ${reason}`,
    noAnswer: (url: string, seconds: string) =>
      `Nessuna risposta da ${url} entro ${seconds} secondi.`,
    tooSlow: (address: string, seconds: string) =>
      `Il controllo di ${address} ha richiesto più di ${seconds} secondi.`,
    connectFailed: (url: string, reason: string) => `Impossibile collegarsi a ${url}: ${reason}`,
    notHttps: (address: string) =>
      `${address || "L'indirizzo"} non è un indirizzo https://. ChatGPT e Claude si collegano ` +
      "solo tramite https, quindi inserisci l'indirizzo https pubblico del tuo tunnel.",
    badPort: (address: string) => `${address} non ha una porta valida.`,
    notResolving: (host: string) =>
      `${host} non porta ancora da nessuna parte (il suo nome non è ancora noto). Un nuovo ` +
      "indirizzo pubblico può impiegare qualche minuto. Ricontrolla tra poco.",
    notPublic: (host: string, addresses: string) =>
      `${host} porta a ${addresses}, che non è un indirizzo pubblico. Inserisci l'indirizzo ` +
      "https pubblico che il tuo tunnel dà a palaia.",
    nothingToCheck: "Non c'era nulla da controllare.",
  },
});
