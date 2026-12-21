import { defineMessages } from "../../lib/i18n";

export const aiToolsMessages = defineMessages("aiTools", {
  en: {
    title: "AI tools",
    settings: "Settings",
    description:
      "AI tools on the palaia server that can tidy up your memories with your own subscription.",
    privacy:
      "palaia never sees or stores your sign-ins: each tool keeps its own, and runs count against your own plan's usage limits.",
    checkAgain: "Check again",
    checking: "Checking…",
    loading: "Looking for AI tools on the server…",
    loadFailed: "Couldn't read which AI tools are on the server.",
    tryAgain: "Try again",
    unavailableTitle: "This palaia can't use AI tools on its server",
    unavailableText:
      "That needs a small extra service on the server, which the palaia installer sets up when you agree to it. " +
      "Installs with Docker Compose or from an app store don't have it. You can use an API key instead.",
    unavailableTextPi:
      "That needs a small extra service on the server. On the Raspberry Pi it comes with palaia, but it isn't answering right now: restart the Raspberry Pi. " +
      "If it still doesn't answer, the next update in Settings › Updates installs it again. You can use an API key instead.",
    toModel: "Choose a model",
    movedTitle: "Sign in to your AI tools again",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Since this server was secured, palaia runs the AI tools as its own user ${user}, no longer as ${fromUser}. ` +
      `Their sign-ins stayed with ${fromUser}, and palaia doesn't use them. Install or sign in again below: ${tools}.`,
    stateNotInstalled: "Not installed",
    stateSignedOut: "Not signed in",
    stateSignInUnknown: "Sign-in not checked",
    stateSignedIn: "Signed in",
    stateChecking: "Checking",
    stateCannotConfine: "Can't be used",
    stateCheckIncomplete: "Check didn't finish",
    checkingTakes: "Takes up to 5 minutes.",
    checkTimedOut: "Stopped after 5 minutes without a result.",
    checkLimit: "Stopped: the usage limit was reached.",
    checkFailed: "Stopped without a result.",
    checkFailedWith: (detail: string) => `The tool answered: ${detail}`,
    hintClaude:
      "Open the link, sign in with your Claude account, then paste the code the browser shows.",
    hintCodex:
      "Open the link and enter the code. Device-code sign-in must be turned on in your ChatGPT security settings.",
    hintAgy:
      "Open the link, sign in with Google, then paste the authorization code. Signing out works only inside agy itself.",
    hintGrok:
      "Choose \"Sign in with Grok\" with the arrow keys and Enter, then open the link (it may go through Cursor) and sign in. palaia keeps its own Grok sign-in on this server; a grok sign-in you made yourself is not reused.",
    plan: (plan: string) => `Plan: ${plan}`,
    cannotConfine: (reason: string) =>
      `Found, but palaia can't keep it from running other programs or changing files: ${reason}`,
    cannotConfineNoReason:
      "Found, but palaia can't keep it from running other programs or changing files, so it isn't offered.",
    routeUnavailable: (reason: string) =>
      `Its network route can't be used right now, so palaia doesn't start it: ${reason}`,
    routeEnforced: "Goes online only through its network route; palaia blocks every other way.",
    routeNotEnforced: (reason: string) =>
      `Uses its network route, but palaia can't block other ways online: ${reason}`,
    routeNotEnforcedNoReason: "Uses its network route, but palaia can't block other ways online.",
    routeSettings: "Settings › Network route",
    version: (version: string) => `Version ${version}`,
    install: "Install",
    signIn: "Sign in",
    signOut: "Sign out",
    ramWarning: (label: string, gb: string) =>
      `${label} asks for at least 4 GB of memory; this server has ${gb} GB. It may run slowly or not start.`,
    ramWarningUnknown: (label: string) =>
      `${label} asks for at least 4 GB of memory, and this server has less. It may run slowly or not start.`,
    installing: (label: string) => `Installing ${label}…`,
    installDone: (label: string) => `${label} is installed.`,
    installFailed: (code: number) => `The install didn't finish (exit code ${code}).`,
    installNoResult: "The install ended without a result.",
    installOutput: (label: string) => `Install output for ${label}`,
    close: "Close",
    signOutTitle: (label: string) => `Sign out of ${label} on the palaia server?`,
    signOutText:
      "palaia can't use it until you sign in again. Your account and plan stay as they are.",
    signedOut: (label: string) => `Signed out of ${label}.`,
    signOutFailed: (code: number) => `Signing out didn't work (exit code ${code}).`,
    signInDone: (label: string) => `Sign-in for ${label} finished.`,
    signInEnded: (label: string, code: number) =>
      `Sign-in for ${label} ended without success (exit code ${code}).`,
    signInTimedOut: "The sign-in window closed after 15 minutes. Start again when you are ready.",
  },
  de: {
    title: "KI-Werkzeuge",
    settings: "Einstellungen",
    description:
      "KI-Werkzeuge auf dem palaia-Server, die deine Gedächtnisse mit deinem eigenen Tarif aufräumen können.",
    privacy:
      "palaia sieht und speichert deine Anmeldungen nie: Jedes Werkzeug verwaltet seine eigene, und jeder Lauf zählt auf die Nutzungsgrenzen deines eigenen Tarifs.",
    checkAgain: "Erneut prüfen",
    checking: "Wird geprüft …",
    loading: "Suche KI-Werkzeuge auf dem Server …",
    loadFailed: "Konnte nicht lesen, welche KI-Werkzeuge auf dem Server sind.",
    tryAgain: "Noch einmal versuchen",
    unavailableTitle: "Dieses palaia kann keine KI-Werkzeuge auf seinem Server nutzen",
    unavailableText:
      "Dafür braucht es einen kleinen Zusatzdienst auf dem Server, den der palaia-Installer einrichtet, wenn du zustimmst. " +
      "Installationen mit Docker Compose oder aus einem App-Store haben ihn nicht. Du kannst stattdessen einen API-Schlüssel nutzen.",
    unavailableTextPi:
      "Dafür braucht es einen kleinen Zusatzdienst auf dem Server. Auf dem Raspberry Pi gehört er zu palaia, antwortet aber gerade nicht: Starte den Raspberry Pi neu. " +
      "Antwortet er dann noch nicht, installiert ihn das nächste Update unter Einstellungen › Updates wieder. Du kannst stattdessen einen API-Schlüssel nutzen.",
    toModel: "Modell wählen",
    movedTitle: "Melde dich erneut bei deinen KI-Werkzeugen an",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Seit dieser Server abgesichert ist, startet palaia die KI-Werkzeuge als eigenen Benutzer ${user}, nicht mehr als ${fromUser}. ` +
      `Ihre Anmeldungen sind bei ${fromUser} geblieben, und palaia nutzt sie nicht. Installiere sie oder melde dich unten erneut an: ${tools}.`,
    stateNotInstalled: "Nicht installiert",
    stateSignedOut: "Nicht angemeldet",
    stateSignInUnknown: "Anmeldung nicht geprüft",
    stateSignedIn: "Angemeldet",
    stateChecking: "Wird geprüft",
    stateCannotConfine: "Nicht nutzbar",
    stateCheckIncomplete: "Prüfung nicht fertig",
    checkingTakes: "Dauert bis zu 5 Minuten.",
    checkTimedOut: "Nach 5 Minuten ohne Ergebnis abgebrochen.",
    checkLimit: "Abgebrochen: Nutzungsgrenze erreicht.",
    checkFailed: "Ohne Ergebnis abgebrochen.",
    checkFailedWith: (detail: string) => `Das Werkzeug meldet: ${detail}`,
    hintClaude:
      "Öffne den Link, melde dich mit deinem Claude-Konto an und füge dann den Code ein, den der Browser zeigt.",
    hintCodex:
      "Öffne den Link und gib den Code ein. Die Anmeldung per Gerätecode muss in deinen ChatGPT-Sicherheitseinstellungen eingeschaltet sein.",
    hintAgy:
      "Öffne den Link, melde dich mit Google an und füge dann den Autorisierungscode ein. Abmelden geht nur in agy selbst.",
    hintGrok:
      "Wähle mit den Pfeiltasten und Enter „Sign in with Grok“, öffne dann den Link (er kann über Cursor führen) und melde dich an. palaia hat auf diesem Server eine eigene Grok-Anmeldung; eine Grok-Anmeldung, die du selbst gemacht hast, wird nicht übernommen.",
    plan: (plan: string) => `Tarif: ${plan}`,
    cannotConfine: (reason: string) =>
      `Gefunden, aber palaia kann es nicht davon abhalten, andere Programme zu starten oder Dateien zu ändern: ${reason}`,
    cannotConfineNoReason:
      "Gefunden, aber palaia kann es nicht davon abhalten, andere Programme zu starten oder Dateien zu ändern, deshalb wird es nicht angeboten.",
    routeUnavailable: (reason: string) =>
      `Seine Netzwerkroute ist gerade nicht nutzbar, deshalb startet palaia es nicht: ${reason}`,
    routeEnforced: "Geht nur über seine Netzwerkroute ins Netz; palaia sperrt jeden anderen Weg.",
    routeNotEnforced: (reason: string) =>
      `Nutzt seine Netzwerkroute, aber palaia kann andere Wege ins Netz nicht sperren: ${reason}`,
    routeNotEnforcedNoReason:
      "Nutzt seine Netzwerkroute, aber palaia kann andere Wege ins Netz nicht sperren.",
    routeSettings: "Einstellungen › Netzwerkroute",
    version: (version: string) => `Version ${version}`,
    install: "Installieren",
    signIn: "Anmelden",
    signOut: "Abmelden",
    ramWarning: (label: string, gb: string) =>
      `${label} verlangt mindestens 4 GB Arbeitsspeicher; dieser Server hat ${gb} GB. Es läuft dann vielleicht langsam oder startet nicht.`,
    ramWarningUnknown: (label: string) =>
      `${label} verlangt mindestens 4 GB Arbeitsspeicher, und dieser Server hat weniger. Es läuft dann vielleicht langsam oder startet nicht.`,
    installing: (label: string) => `${label} wird installiert …`,
    installDone: (label: string) => `${label} ist installiert.`,
    installFailed: (code: number) => `Die Installation ist nicht fertig geworden (Exit-Code ${code}).`,
    installNoResult: "Die Installation hat ohne Ergebnis aufgehört.",
    installOutput: (label: string) => `Ausgabe der Installation von ${label}`,
    close: "Schließen",
    signOutTitle: (label: string) => `Von ${label} auf dem palaia-Server abmelden?`,
    signOutText:
      "palaia kann es erst wieder nutzen, wenn du dich erneut anmeldest. Dein Konto und dein Tarif bleiben, wie sie sind.",
    signedOut: (label: string) => `Von ${label} abgemeldet.`,
    signOutFailed: (code: number) => `Das Abmelden hat nicht geklappt (Exit-Code ${code}).`,
    signInDone: (label: string) => `Anmeldung bei ${label} abgeschlossen.`,
    signInEnded: (label: string, code: number) =>
      `Die Anmeldung bei ${label} hat ohne Erfolg aufgehört (Exit-Code ${code}).`,
    signInTimedOut:
      "Das Anmeldefenster hat sich nach 15 Minuten geschlossen. Fang neu an, wenn du so weit bist.",
  },
  es: {
    title: "Herramientas de IA",
    settings: "Ajustes",
    description:
      "Herramientas de IA en el servidor de palaia que pueden ordenar tus memorias con tu propio plan.",
    privacy:
      "palaia nunca ve ni guarda tus inicios de sesión: cada herramienta guarda el suyo, y cada ejecución cuenta para los límites de uso de tu propio plan.",
    checkAgain: "Comprobar de nuevo",
    checking: "Comprobando…",
    loading: "Buscando herramientas de IA en el servidor…",
    loadFailed: "No se pudo leer qué herramientas de IA hay en el servidor.",
    tryAgain: "Volver a intentarlo",
    unavailableTitle: "Esta palaia no puede usar herramientas de IA en su servidor",
    unavailableText:
      "Para eso hace falta un pequeño servicio adicional en el servidor, que el instalador de palaia configura si estás de acuerdo. " +
      "Las instalaciones con Docker Compose o desde una tienda de apps no lo tienen. Puedes usar una clave de API en su lugar.",
    unavailableTextPi:
      "Para eso hace falta un pequeño servicio adicional en el servidor. En la Raspberry Pi viene con palaia, pero ahora no responde: reinicia la Raspberry Pi. " +
      "Si sigue sin responder, la próxima actualización en Ajustes › Actualizaciones lo vuelve a instalar. Puedes usar una clave de API en su lugar.",
    toModel: "Elegir un modelo",
    movedTitle: "Vuelve a iniciar sesión en tus herramientas de IA",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Desde que se aseguró este servidor, palaia ejecuta las herramientas de IA con su propio usuario ${user}, ya no como ${fromUser}. ` +
      `Sus inicios de sesión se quedaron con ${fromUser} y palaia no los usa. Instálalas o inicia sesión de nuevo abajo: ${tools}.`,
    stateNotInstalled: "No instalada",
    stateSignedOut: "Sin sesión iniciada",
    stateSignInUnknown: "Inicio de sesión sin comprobar",
    stateSignedIn: "Sesión iniciada",
    stateChecking: "Comprobando",
    stateCannotConfine: "No se puede usar",
    stateCheckIncomplete: "Comprobación sin terminar",
    checkingTakes: "Tarda hasta 5 minutos.",
    checkTimedOut: "Se detuvo tras 5 minutos sin resultado.",
    checkLimit: "Se detuvo: se alcanzó el límite de uso.",
    checkFailed: "Se detuvo sin resultado.",
    checkFailedWith: (detail: string) => `La herramienta respondió: ${detail}`,
    hintClaude:
      "Abre el enlace, inicia sesión con tu cuenta de Claude y pega el código que muestra el navegador.",
    hintCodex:
      "Abre el enlace e introduce el código. El inicio de sesión con código de dispositivo debe estar activado en los ajustes de seguridad de ChatGPT.",
    hintAgy:
      "Abre el enlace, inicia sesión con Google y pega el código de autorización. Solo puedes cerrar sesión dentro de agy.",
    hintGrok:
      "Elige \"Sign in with Grok\" con las flechas y Enter, abre el enlace (puede pasar por Cursor) e inicia sesión. palaia tiene su propio inicio de sesión de Grok en este servidor; no se reutiliza uno que hayas hecho tú.",
    plan: (plan: string) => `Plan: ${plan}`,
    cannotConfine: (reason: string) =>
      `Encontrada, pero palaia no puede impedir que ejecute otros programas o cambie archivos: ${reason}`,
    cannotConfineNoReason:
      "Encontrada, pero palaia no puede impedir que ejecute otros programas o cambie archivos, así que no se ofrece.",
    routeUnavailable: (reason: string) =>
      `Su ruta de red no se puede usar ahora, así que palaia no la inicia: ${reason}`,
    routeEnforced: "Solo sale a la red por su ruta de red; palaia bloquea cualquier otro camino.",
    routeNotEnforced: (reason: string) =>
      `Usa su ruta de red, pero palaia no puede bloquear otros caminos a la red: ${reason}`,
    routeNotEnforcedNoReason:
      "Usa su ruta de red, pero palaia no puede bloquear otros caminos a la red.",
    routeSettings: "Ajustes › Ruta de red",
    version: (version: string) => `Versión ${version}`,
    install: "Instalar",
    signIn: "Iniciar sesión",
    signOut: "Cerrar sesión",
    ramWarning: (label: string, gb: string) =>
      `${label} pide al menos 4 GB de memoria; este servidor tiene ${gb} GB. Puede ir lenta o no arrancar.`,
    ramWarningUnknown: (label: string) =>
      `${label} pide al menos 4 GB de memoria, y este servidor tiene menos. Puede ir lenta o no arrancar.`,
    installing: (label: string) => `Instalando ${label}…`,
    installDone: (label: string) => `${label} está instalada.`,
    installFailed: (code: number) => `La instalación no terminó (código de salida ${code}).`,
    installNoResult: "La instalación terminó sin resultado.",
    installOutput: (label: string) => `Salida de la instalación de ${label}`,
    close: "Cerrar",
    signOutTitle: (label: string) => `¿Cerrar sesión en ${label} en el servidor de palaia?`,
    signOutText:
      "palaia no podrá usarla hasta que vuelvas a iniciar sesión. Tu cuenta y tu plan siguen como están.",
    signedOut: (label: string) => `Sesión cerrada en ${label}.`,
    signOutFailed: (code: number) => `No se pudo cerrar la sesión (código de salida ${code}).`,
    signInDone: (label: string) => `Inicio de sesión en ${label} terminado.`,
    signInEnded: (label: string, code: number) =>
      `El inicio de sesión en ${label} terminó sin éxito (código de salida ${code}).`,
    signInTimedOut: "La ventana de inicio de sesión se cerró tras 15 minutos. Empieza de nuevo cuando estés listo.",
  },
  fr: {
    title: "Outils d'IA",
    settings: "Réglages",
    description:
      "Des outils d'IA sur le serveur palaia qui peuvent ranger tes mémoires avec ton propre forfait.",
    privacy:
      "palaia ne voit ni ne stocke jamais tes connexions : chaque outil garde la sienne, et chaque exécution compte dans les limites d'utilisation de ton propre forfait.",
    checkAgain: "Vérifier à nouveau",
    checking: "Vérification…",
    loading: "Recherche des outils d'IA sur le serveur…",
    loadFailed: "Impossible de lire quels outils d'IA sont sur le serveur.",
    tryAgain: "Réessayer",
    unavailableTitle: "Ce palaia ne peut pas utiliser d'outils d'IA sur son serveur",
    unavailableText:
      "Cela demande un petit service supplémentaire sur le serveur, que l'installateur de palaia met en place si tu es d'accord. " +
      "Les installations avec Docker Compose ou depuis une boutique d'apps ne l'ont pas. Tu peux utiliser une clé d'API à la place.",
    unavailableTextPi:
      "Cela demande un petit service supplémentaire sur le serveur. Sur le Raspberry Pi, il est fourni avec palaia, mais il ne répond pas pour le moment : redémarre le Raspberry Pi. " +
      "S'il ne répond toujours pas, la prochaine mise à jour dans Réglages › Mises à jour le réinstalle. Tu peux utiliser une clé d'API à la place.",
    toModel: "Choisir un modèle",
    movedTitle: "Reconnecte-toi à tes outils d'IA",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Depuis que ce serveur est sécurisé, palaia exécute les outils d'IA sous son propre utilisateur ${user}, et non plus sous ${fromUser}. ` +
      `Leurs connexions sont restées chez ${fromUser}, et palaia ne les utilise pas. Installe-les ou reconnecte-toi ci-dessous : ${tools}.`,
    stateNotInstalled: "Non installé",
    stateSignedOut: "Non connecté",
    stateSignInUnknown: "Connexion non vérifiée",
    stateSignedIn: "Connecté",
    stateChecking: "Vérification",
    stateCannotConfine: "Inutilisable",
    stateCheckIncomplete: "Vérification inachevée",
    checkingTakes: "Prend jusqu'à 5 minutes.",
    checkTimedOut: "Arrêtée après 5 minutes sans résultat.",
    checkLimit: "Arrêtée : limite d'utilisation atteinte.",
    checkFailed: "Arrêtée sans résultat.",
    checkFailedWith: (detail: string) => `L'outil a répondu : ${detail}`,
    hintClaude:
      "Ouvre le lien, connecte-toi avec ton compte Claude, puis colle le code affiché par le navigateur.",
    hintCodex:
      "Ouvre le lien et saisis le code. La connexion par code d'appareil doit être activée dans les paramètres de sécurité de ChatGPT.",
    hintAgy:
      "Ouvre le lien, connecte-toi avec Google, puis colle le code d'autorisation. La déconnexion ne fonctionne que dans agy.",
    hintGrok:
      "Choisis « Sign in with Grok » avec les flèches et Entrée, puis ouvre le lien (il peut passer par Cursor) et connecte-toi. palaia garde sa propre connexion Grok sur ce serveur ; une connexion Grok que tu as faite toi-même n'est pas reprise.",
    plan: (plan: string) => `Forfait : ${plan}`,
    cannotConfine: (reason: string) =>
      `Trouvé, mais palaia ne peut pas l'empêcher de lancer d'autres programmes ou de modifier des fichiers : ${reason}`,
    cannotConfineNoReason:
      "Trouvé, mais palaia ne peut pas l'empêcher de lancer d'autres programmes ou de modifier des fichiers, donc il n'est pas proposé.",
    routeUnavailable: (reason: string) =>
      `Sa route réseau est inutilisable pour le moment, donc palaia ne le lance pas : ${reason}`,
    routeEnforced: "N'accède au réseau que par sa route réseau ; palaia bloque toute autre voie.",
    routeNotEnforced: (reason: string) =>
      `Utilise sa route réseau, mais palaia ne peut pas bloquer les autres accès au réseau : ${reason}`,
    routeNotEnforcedNoReason:
      "Utilise sa route réseau, mais palaia ne peut pas bloquer les autres accès au réseau.",
    routeSettings: "Réglages › Route réseau",
    version: (version: string) => `Version ${version}`,
    install: "Installer",
    signIn: "Se connecter",
    signOut: "Se déconnecter",
    ramWarning: (label: string, gb: string) =>
      `${label} demande au moins 4 Go de mémoire ; ce serveur en a ${gb} Go. Il peut tourner lentement ou ne pas démarrer.`,
    ramWarningUnknown: (label: string) =>
      `${label} demande au moins 4 Go de mémoire, et ce serveur en a moins. Il peut tourner lentement ou ne pas démarrer.`,
    installing: (label: string) => `Installation de ${label}…`,
    installDone: (label: string) => `${label} est installé.`,
    installFailed: (code: number) => `L'installation ne s'est pas terminée (code de sortie ${code}).`,
    installNoResult: "L'installation s'est arrêtée sans résultat.",
    installOutput: (label: string) => `Sortie de l'installation de ${label}`,
    close: "Fermer",
    signOutTitle: (label: string) => `Se déconnecter de ${label} sur le serveur palaia ?`,
    signOutText:
      "palaia ne peut plus l'utiliser tant que tu ne te reconnectes pas. Ton compte et ton forfait restent comme ils sont.",
    signedOut: (label: string) => `Déconnecté de ${label}.`,
    signOutFailed: (code: number) => `La déconnexion n'a pas marché (code de sortie ${code}).`,
    signInDone: (label: string) => `Connexion à ${label} terminée.`,
    signInEnded: (label: string, code: number) =>
      `La connexion à ${label} s'est terminée sans succès (code de sortie ${code}).`,
    signInTimedOut: "La fenêtre de connexion s'est fermée après 15 minutes. Recommence quand tu es prêt.",
  },
  it: {
    title: "Strumenti di AI",
    settings: "Impostazioni",
    description:
      "Strumenti di AI sul server palaia che possono riordinare le tue memorie con il tuo piano personale.",
    privacy:
      "palaia non vede né salva mai i tuoi accessi: ogni strumento conserva il suo, e ogni esecuzione conta nei limiti di utilizzo del tuo piano.",
    checkAgain: "Controlla di nuovo",
    checking: "Controllo…",
    loading: "Cerco strumenti di AI sul server…",
    loadFailed: "Impossibile leggere quali strumenti di AI ci sono sul server.",
    tryAgain: "Riprova",
    unavailableTitle: "Questo palaia non può usare strumenti di AI sul suo server",
    unavailableText:
      "Serve un piccolo servizio aggiuntivo sul server, che l'installer di palaia configura se sei d'accordo. " +
      "Le installazioni con Docker Compose o da un app store non ce l'hanno. Puoi usare una chiave API al suo posto.",
    unavailableTextPi:
      "Serve un piccolo servizio aggiuntivo sul server. Sul Raspberry Pi è incluso in palaia, ma ora non risponde: riavvia il Raspberry Pi. " +
      "Se ancora non risponde, il prossimo aggiornamento in Impostazioni › Aggiornamenti lo reinstalla. Puoi usare una chiave API al suo posto.",
    toModel: "Scegli un modello",
    movedTitle: "Accedi di nuovo ai tuoi strumenti di AI",
    movedText: (fromUser: string, user: string, tools: string) =>
      `Da quando questo server è stato messo in sicurezza, palaia esegue gli strumenti di AI con un proprio utente ${user}, non più come ${fromUser}. ` +
      `I loro accessi sono rimasti a ${fromUser} e palaia non li usa. Installali o accedi di nuovo qui sotto: ${tools}.`,
    stateNotInstalled: "Non installato",
    stateSignedOut: "Accesso non effettuato",
    stateSignInUnknown: "Accesso non controllato",
    stateSignedIn: "Accesso effettuato",
    stateChecking: "Controllo in corso",
    stateCannotConfine: "Non utilizzabile",
    stateCheckIncomplete: "Controllo non concluso",
    checkingTakes: "Richiede fino a 5 minuti.",
    checkTimedOut: "Interrotto dopo 5 minuti senza risultato.",
    checkLimit: "Interrotto: limite di utilizzo raggiunto.",
    checkFailed: "Interrotto senza risultato.",
    checkFailedWith: (detail: string) => `Lo strumento ha risposto: ${detail}`,
    hintClaude:
      "Apri il link, accedi con il tuo account Claude, poi incolla il codice che mostra il browser.",
    hintCodex:
      "Apri il link e inserisci il codice. L'accesso con codice dispositivo deve essere attivato nelle impostazioni di sicurezza di ChatGPT.",
    hintAgy:
      "Apri il link, accedi con Google, poi incolla il codice di autorizzazione. La disconnessione funziona solo dentro agy.",
    hintGrok:
      "Scegli \"Sign in with Grok\" con le frecce e Invio, poi apri il link (può passare da Cursor) e accedi. palaia ha un proprio accesso a Grok su questo server; un accesso a Grok fatto da te non viene riutilizzato.",
    plan: (plan: string) => `Piano: ${plan}`,
    cannotConfine: (reason: string) =>
      `Trovato, ma palaia non può impedirgli di eseguire altri programmi o modificare file: ${reason}`,
    cannotConfineNoReason:
      "Trovato, ma palaia non può impedirgli di eseguire altri programmi o modificare file, quindi non viene proposto.",
    routeUnavailable: (reason: string) =>
      `Il suo percorso di rete non è utilizzabile ora, quindi palaia non lo avvia: ${reason}`,
    routeEnforced: "Va in rete solo dal suo percorso di rete; palaia blocca ogni altra via.",
    routeNotEnforced: (reason: string) =>
      `Usa il suo percorso di rete, ma palaia non può bloccare le altre vie verso la rete: ${reason}`,
    routeNotEnforcedNoReason:
      "Usa il suo percorso di rete, ma palaia non può bloccare le altre vie verso la rete.",
    routeSettings: "Impostazioni › Percorso di rete",
    version: (version: string) => `Versione ${version}`,
    install: "Installa",
    signIn: "Accedi",
    signOut: "Esci",
    ramWarning: (label: string, gb: string) =>
      `${label} richiede almeno 4 GB di memoria; questo server ne ha ${gb} GB. Potrebbe andare lento o non avviarsi.`,
    ramWarningUnknown: (label: string) =>
      `${label} richiede almeno 4 GB di memoria, e questo server ne ha meno. Potrebbe andare lento o non avviarsi.`,
    installing: (label: string) => `Installazione di ${label}…`,
    installDone: (label: string) => `${label} è installato.`,
    installFailed: (code: number) => `L'installazione non è terminata (codice di uscita ${code}).`,
    installNoResult: "L'installazione si è conclusa senza risultato.",
    installOutput: (label: string) => `Output dell'installazione di ${label}`,
    close: "Chiudi",
    signOutTitle: (label: string) => `Uscire da ${label} sul server palaia?`,
    signOutText:
      "palaia non potrà usarlo finché non accedi di nuovo. Il tuo account e il tuo piano restano come sono.",
    signedOut: (label: string) => `Uscito da ${label}.`,
    signOutFailed: (code: number) => `L'uscita non è riuscita (codice di uscita ${code}).`,
    signInDone: (label: string) => `Accesso a ${label} completato.`,
    signInEnded: (label: string, code: number) =>
      `L'accesso a ${label} si è concluso senza successo (codice di uscita ${code}).`,
    signInTimedOut: "La finestra di accesso si è chiusa dopo 15 minuti. Ricomincia quando sei pronto.",
  },
});

export const signInMessages = defineMessages("aiToolSignIn", {
  en: {
    title: (label: string) => `Sign in to ${label}`,
    starting: "Starting the sign-in…",
    terminal: (label: string) => `Sign-in for ${label}`,
    openLink: "Open link",
    openLinkTo: (host: string) => `Open link (${host})`,
    codeLabel: "Your code",
    codeHint: "Open the link, enter this code.",
    copy: "Copy code",
    copied: "Code copied.",
    copyFailed: "Couldn't copy the code. Select it and copy it by hand.",
    cancel: "Cancel sign-in",
    close: "Close",
    connectionLost: "The connection to the sign-in ended. Close this and try again.",
    hintClaude:
      "Open the link and sign in. The page then shows a code: paste it into the box below and press Enter.",
    hintCodex:
      "Open the link and enter the code. This only works when sign-in with a device code is turned on in your ChatGPT account's security settings (for a work account, your admin turns it on).",
    hintAgy:
      "Follow the steps below. When the page shows a code after you signed in, paste it into the box below and press Enter.",
    hintGrok: "Open the link and enter the code. The sign-in finishes by itself.",
    typeHere: "Click into the box below to type or paste.",
  },
  de: {
    title: (label: string) => `Bei ${label} anmelden`,
    starting: "Anmeldung wird gestartet …",
    terminal: (label: string) => `Anmeldung bei ${label}`,
    openLink: "Link öffnen",
    openLinkTo: (host: string) => `Link öffnen (${host})`,
    codeLabel: "Dein Code",
    codeHint: "Öffne den Link und gib diesen Code ein.",
    copy: "Code kopieren",
    copied: "Code kopiert.",
    copyFailed: "Code konnte nicht kopiert werden. Markiere ihn und kopiere ihn von Hand.",
    cancel: "Anmeldung abbrechen",
    close: "Schließen",
    connectionLost: "Die Verbindung zur Anmeldung ist beendet. Schließe dies und versuch es noch einmal.",
    hintClaude:
      "Öffne den Link und melde dich an. Die Seite zeigt dann einen Code: Füge ihn in das Feld unten ein und drück Enter.",
    hintCodex:
      "Öffne den Link und gib den Code ein. Das klappt nur, wenn die Anmeldung mit Gerätecode in den Sicherheitseinstellungen deines ChatGPT-Kontos eingeschaltet ist (bei einem Firmenkonto schaltet sie dein Admin ein).",
    hintAgy:
      "Folge den Schritten unten. Wenn die Seite nach der Anmeldung einen Code zeigt, füge ihn in das Feld unten ein und drück Enter.",
    hintGrok: "Öffne den Link und gib den Code ein. Die Anmeldung schließt sich von selbst ab.",
    typeHere: "Klick in das Feld unten, um zu tippen oder einzufügen.",
  },
  es: {
    title: (label: string) => `Iniciar sesión en ${label}`,
    starting: "Iniciando el inicio de sesión…",
    terminal: (label: string) => `Inicio de sesión en ${label}`,
    openLink: "Abrir enlace",
    openLinkTo: (host: string) => `Abrir enlace (${host})`,
    codeLabel: "Tu código",
    codeHint: "Abre el enlace e introduce este código.",
    copy: "Copiar código",
    copied: "Código copiado.",
    copyFailed: "No se pudo copiar el código. Selecciónalo y cópialo a mano.",
    cancel: "Cancelar inicio de sesión",
    close: "Cerrar",
    connectionLost: "La conexión con el inicio de sesión terminó. Cierra esto y vuelve a intentarlo.",
    hintClaude:
      "Abre el enlace e inicia sesión. La página muestra entonces un código: pégalo en el cuadro de abajo y pulsa Intro.",
    hintCodex:
      "Abre el enlace e introduce el código. Esto solo funciona si el inicio de sesión con código de dispositivo está activado en los ajustes de seguridad de tu cuenta de ChatGPT (en una cuenta de empresa lo activa tu administrador).",
    hintAgy:
      "Sigue los pasos de abajo. Cuando la página muestre un código tras iniciar sesión, pégalo en el cuadro de abajo y pulsa Intro.",
    hintGrok: "Abre el enlace e introduce el código. El inicio de sesión termina solo.",
    typeHere: "Haz clic en el cuadro de abajo para escribir o pegar.",
  },
  fr: {
    title: (label: string) => `Se connecter à ${label}`,
    starting: "Démarrage de la connexion…",
    terminal: (label: string) => `Connexion à ${label}`,
    openLink: "Ouvrir le lien",
    openLinkTo: (host: string) => `Ouvrir le lien (${host})`,
    codeLabel: "Ton code",
    codeHint: "Ouvre le lien et saisis ce code.",
    copy: "Copier le code",
    copied: "Code copié.",
    copyFailed: "Impossible de copier le code. Sélectionne-le et copie-le à la main.",
    cancel: "Annuler la connexion",
    close: "Fermer",
    connectionLost: "La connexion avec la procédure de connexion s'est terminée. Ferme cette fenêtre et réessaie.",
    hintClaude:
      "Ouvre le lien et connecte-toi. La page affiche alors un code : colle-le dans le champ ci-dessous et appuie sur Entrée.",
    hintCodex:
      "Ouvre le lien et saisis le code. Cela ne marche que si la connexion par code d'appareil est activée dans les paramètres de sécurité de ton compte ChatGPT (pour un compte professionnel, c'est ton administrateur qui l'active).",
    hintAgy:
      "Suis les étapes ci-dessous. Quand la page affiche un code après ta connexion, colle-le dans le champ ci-dessous et appuie sur Entrée.",
    hintGrok: "Ouvre le lien et saisis le code. La connexion se termine toute seule.",
    typeHere: "Clique dans le champ ci-dessous pour taper ou coller.",
  },
  it: {
    title: (label: string) => `Accedi a ${label}`,
    starting: "Avvio dell'accesso…",
    terminal: (label: string) => `Accesso a ${label}`,
    openLink: "Apri il link",
    openLinkTo: (host: string) => `Apri il link (${host})`,
    codeLabel: "Il tuo codice",
    codeHint: "Apri il link e inserisci questo codice.",
    copy: "Copia il codice",
    copied: "Codice copiato.",
    copyFailed: "Impossibile copiare il codice. Selezionalo e copialo a mano.",
    cancel: "Annulla l'accesso",
    close: "Chiudi",
    connectionLost: "La connessione con l'accesso si è interrotta. Chiudi questa finestra e riprova.",
    hintClaude:
      "Apri il link e accedi. La pagina mostra poi un codice: incollalo nel campo qui sotto e premi Invio.",
    hintCodex:
      "Apri il link e inserisci il codice. Funziona solo se l'accesso con codice dispositivo è attivo nelle impostazioni di sicurezza del tuo account ChatGPT (per un account aziendale lo attiva il tuo amministratore).",
    hintAgy:
      "Segui i passaggi qui sotto. Quando la pagina mostra un codice dopo l'accesso, incollalo nel campo qui sotto e premi Invio.",
    hintGrok: "Apri il link e inserisci il codice. L'accesso si completa da solo.",
    typeHere: "Clicca nel campo qui sotto per scrivere o incollare.",
  },
});

/** Fallbacks for the stable `code` of an `/api/ai-tools/*` error, used when
 * the hub sends no `detail` of its own. */
export const aiToolErrorMessages = defineMessages("aiToolErrors", {
  en: {
    bad_request: "palaia's server didn't accept this request. Reload the page and try again.",
    not_confined:
      "palaia could not make sure this tool only reaches your memory, so it is not used.",
    busy: "palaia is already installing or signing in to this tool. Wait until that finishes.",
    not_found: "This tool is not installed on the server.",
    unsupported: "This tool has no sign-out command; sign out inside the tool itself.",
    start_failed: "The tool could not be started on the server.",
    output_limit:
      "The sign-in printed far more than a sign-in does, so palaia stopped it. Start the sign-in again.",
    internal: "The helper on the server ran into an error. Check again in a moment.",
    no_helper:
      "This palaia can't use AI tools on its server: the small extra service for them isn't set up.",
    unknown: "Something went wrong with the AI tools on the server. Check again in a moment.",
  },
  de: {
    bad_request:
      "Der palaia-Server hat diese Anfrage nicht angenommen. Lade die Seite neu und versuch es noch einmal.",
    not_confined:
      "palaia konnte nicht sicherstellen, dass dieses Werkzeug nur dein Gedächtnis erreicht, deshalb wird es nicht genutzt.",
    busy: "palaia installiert dieses Werkzeug schon oder meldet es gerade an. Warte, bis das fertig ist.",
    not_found: "Dieses Werkzeug ist auf dem Server nicht installiert.",
    unsupported:
      "Dieses Werkzeug hat keinen Befehl zum Abmelden; melde dich im Werkzeug selbst ab.",
    start_failed: "Das Werkzeug konnte auf dem Server nicht gestartet werden.",
    output_limit:
      "Die Anmeldung hat weit mehr ausgegeben, als eine Anmeldung braucht, deshalb hat palaia sie gestoppt. Starte die Anmeldung noch einmal.",
    internal:
      "Der Hilfsdienst auf dem Server ist auf einen Fehler gestoßen. Prüf es gleich noch einmal.",
    no_helper:
      "Dieses palaia kann keine KI-Werkzeuge auf seinem Server nutzen: Der kleine Zusatzdienst dafür ist nicht eingerichtet.",
    unknown:
      "Bei den KI-Werkzeugen auf dem Server ist etwas schiefgelaufen. Prüf es gleich noch einmal.",
  },
  es: {
    bad_request:
      "El servidor de palaia no aceptó esta solicitud. Recarga la página y vuelve a intentarlo.",
    not_confined:
      "palaia no pudo asegurar que esta herramienta solo accede a tu memoria, así que no se usa.",
    busy: "palaia ya está instalando esta herramienta o iniciando sesión en ella. Espera a que termine.",
    not_found: "Esta herramienta no está instalada en el servidor.",
    unsupported: "Esta herramienta no tiene comando para cerrar sesión; ciérrala en la propia herramienta.",
    start_failed: "No se pudo iniciar la herramienta en el servidor.",
    output_limit:
      "El inicio de sesión mostró mucho más de lo normal, así que palaia lo detuvo. Vuelve a iniciar el inicio de sesión.",
    internal: "El servicio auxiliar del servidor encontró un error. Vuelve a comprobarlo en un momento.",
    no_helper:
      "Esta palaia no puede usar herramientas de IA en su servidor: el pequeño servicio adicional para ello no está configurado.",
    unknown:
      "Algo salió mal con las herramientas de IA del servidor. Vuelve a comprobarlo en un momento.",
  },
  fr: {
    bad_request:
      "Le serveur de palaia n'a pas accepté cette requête. Recharge la page et réessaie.",
    not_confined:
      "palaia n'a pas pu s'assurer que cet outil n'atteint que ta mémoire, donc il n'est pas utilisé.",
    busy: "palaia est déjà en train d'installer cet outil ou de s'y connecter. Attends que ce soit terminé.",
    not_found: "Cet outil n'est pas installé sur le serveur.",
    unsupported: "Cet outil n'a pas de commande de déconnexion ; déconnecte-toi dans l'outil lui-même.",
    start_failed: "L'outil n'a pas pu être démarré sur le serveur.",
    output_limit:
      "La connexion a affiché bien plus que ce qu'une connexion affiche normalement, donc palaia l'a arrêtée. Relance la connexion.",
    internal: "Le service auxiliaire du serveur a rencontré une erreur. Revérifie dans un instant.",
    no_helper:
      "Ce palaia ne peut pas utiliser d'outils d'IA sur son serveur : le petit service supplémentaire pour cela n'est pas configuré.",
    unknown:
      "Un problème est survenu avec les outils d'IA du serveur. Revérifie dans un instant.",
  },
  it: {
    bad_request:
      "Il server di palaia non ha accettato questa richiesta. Ricarica la pagina e riprova.",
    not_confined:
      "palaia non ha potuto assicurarsi che questo strumento raggiunga solo la tua memoria, quindi non viene usato.",
    busy: "palaia sta già installando questo strumento o accedendovi. Aspetta che finisca.",
    not_found: "Questo strumento non è installato sul server.",
    unsupported: "Questo strumento non ha un comando per uscire; esci dallo strumento stesso.",
    start_failed: "Non è stato possibile avviare lo strumento sul server.",
    output_limit:
      "L'accesso ha stampato molto più di quanto faccia normalmente, quindi palaia lo ha fermato. Avvia di nuovo l'accesso.",
    internal: "Il servizio ausiliario sul server ha incontrato un errore. Ricontrolla tra un momento.",
    no_helper:
      "Questo palaia non può usare strumenti di AI sul suo server: il piccolo servizio aggiuntivo per questo non è configurato.",
    unknown:
      "Qualcosa è andato storto con gli strumenti di AI sul server. Ricontrolla tra un momento.",
  },
});
