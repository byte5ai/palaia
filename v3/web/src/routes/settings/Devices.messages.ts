/**
 * Settings › Devices and the page a device's sign-in link opens (SPEC-705),
 * in English, German, Spanish, French and Italian — see `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const devicesMessages = defineMessages("devices", {
  en: {
    title: "Devices",
    description:
      "Computers that may use your saved credentials through palaia. They never see the credentials themselves.",
    back: "Settings",
    loading: "Loading…",
    loadErrorTitle: "Couldn't load your devices",
    loadErrorText: "palaia didn't answer. It may be restarting.",
    needsSignInTitle: "Devices need dashboard sign-in",
    needsSignInText:
      "A device you approve can use your saved keys, so palaia only lets you approve devices after you sign in. Otherwise anyone on your network could approve one.",
    retry: "Try again",

    addTitle: "Add a device",
    addDescription:
      "Paste one line into a terminal on the computer. It installs the palaia command and signs the computer in. Then confirm it here.",
    unixLabel: "Mac and Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Copy",
    copyTitle: "Copy this line",
    copied: "Line copied. Paste it into the computer's terminal.",
    copyFailed: "Couldn't copy. Select the line and copy it yourself.",

    waitingTitle: "Waiting for you",
    waitingDescription:
      "Check that the code matches the one on the computer before you approve it.",
    code: (code: string) => `Code ${code}`,
    requested: (when: string) => `asked ${when}`,
    approve: "Approve",
    deny: "Deny",
    approved: (name: string) =>
      `${name} is approved. It finishes signing in by itself.`,
    denied: (name: string) => `${name} was denied.`,
    decideFailed:
      "Couldn't save your answer. The sign-in may have expired; start it again on the computer.",

    listTitle: "Signed-in devices",
    empty: "No devices yet. Add one with the line above.",
    colName: "Name",
    colSystem: "System",
    colSignedIn: "Signed in",
    colLastUse: "Last use",
    never: "Not used yet",
    signOut: "Sign out",
    signOutTitle: (name: string) => `Sign out ${name}?`,
    signOutText:
      "It can no longer use your credentials, starting with its next request. To use it again, add it again.",
    signOutConfirm: "Sign out device",
    signedOut: (name: string) => `${name} is signed out.`,
    signOutFailed: "Couldn't sign the device out. Try again.",

    confirmTitle: "Sign in a device",
    confirmDescription:
      "A computer asks to use your saved credentials through palaia.",
    enterCode: "Code shown on the computer",
    enterCodeHint: "Eight letters, like BCDF-GHJK.",
    continue: "Continue",
    notFoundTitle: "No sign-in with this code",
    notFoundText:
      "It has expired (after ten minutes) or the code is mistyped. Start the sign-in again on the computer.",
    wantsTitle: (name: string) => `${name} wants to sign in`,
    fieldName: "Computer",
    fieldSystem: "System",
    fieldTime: "Asked at",
    fieldCode: "Code",
    matchHint:
      "Approve only if you started this on your own computer and the code matches.",
    doneApproved:
      "Approved. The computer finishes signing in by itself in a few seconds.",
    doneDenied: "Denied. The computer is not signed in.",
    alreadyDecided: "This sign-in was already answered.",
    toDevices: "Go to Devices",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel or AMD" : arch,
  },
  de: {
    title: "Geräte",
    description:
      "Computer, die deine gespeicherten Zugangsdaten über palaia nutzen dürfen. Die Zugangsdaten selbst sehen sie nie.",
    back: "Einstellungen",
    loading: "Lädt …",
    loadErrorTitle: "Deine Geräte konnten nicht geladen werden",
    loadErrorText:
      "palaia hat nicht geantwortet. Vielleicht startet es gerade neu.",
    needsSignInTitle: "Geräte brauchen die Anmeldung fürs Dashboard",
    needsSignInText:
      "Ein Gerät, das du freigibst, kann deine gespeicherten Schlüssel nutzen. Deshalb lässt palaia dich Geräte erst nach der Anmeldung freigeben. Sonst könnte jeder in deinem Netzwerk eins freigeben.",
    retry: "Nochmal versuchen",

    addTitle: "Gerät hinzufügen",
    addDescription:
      "Füge eine Zeile in ein Terminal auf dem Computer ein. Sie installiert den palaia-Befehl und meldet den Computer an. Danach bestätigst du ihn hier.",
    unixLabel: "Mac und Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Kopieren",
    copyTitle: "Diese Zeile kopieren",
    copied: "Zeile kopiert. Füge sie im Terminal des Computers ein.",
    copyFailed:
      "Kopieren hat nicht geklappt. Markiere die Zeile und kopiere sie selbst.",

    waitingTitle: "Wartet auf dich",
    waitingDescription:
      "Prüfe, ob der Code mit dem auf dem Computer übereinstimmt, bevor du zustimmst.",
    code: (code: string) => `Code ${code}`,
    requested: (when: string) => `angefragt ${when}`,
    approve: "Zustimmen",
    deny: "Ablehnen",
    approved: (name: string) =>
      `${name} ist bestätigt. Die Anmeldung schließt sich von selbst ab.`,
    denied: (name: string) => `${name} wurde abgelehnt.`,
    decideFailed:
      "Deine Antwort konnte nicht gespeichert werden. Vielleicht ist die Anmeldung abgelaufen; starte sie auf dem Computer neu.",

    listTitle: "Angemeldete Geräte",
    empty: "Noch keine Geräte. Füge eines mit der Zeile oben hinzu.",
    colName: "Name",
    colSystem: "System",
    colSignedIn: "Angemeldet",
    colLastUse: "Zuletzt genutzt",
    never: "Noch nicht genutzt",
    signOut: "Abmelden",
    signOutTitle: (name: string) => `${name} abmelden?`,
    signOutText:
      "Ab seiner nächsten Anfrage kann es deine Zugangsdaten nicht mehr nutzen. Um es wieder zu nutzen, füge es neu hinzu.",
    signOutConfirm: "Gerät abmelden",
    signedOut: (name: string) => `${name} ist abgemeldet.`,
    signOutFailed:
      "Das Gerät konnte nicht abgemeldet werden. Versuch es nochmal.",

    confirmTitle: "Gerät anmelden",
    confirmDescription:
      "Ein Computer möchte deine gespeicherten Zugangsdaten über palaia nutzen.",
    enterCode: "Code, den der Computer zeigt",
    enterCodeHint: "Acht Buchstaben, zum Beispiel BCDF-GHJK.",
    continue: "Weiter",
    notFoundTitle: "Keine Anmeldung mit diesem Code",
    notFoundText:
      "Sie ist abgelaufen (nach zehn Minuten) oder der Code ist vertippt. Starte die Anmeldung auf dem Computer neu.",
    wantsTitle: (name: string) => `${name} möchte sich anmelden`,
    fieldName: "Computer",
    fieldSystem: "System",
    fieldTime: "Angefragt um",
    fieldCode: "Code",
    matchHint:
      "Stimme nur zu, wenn du das selbst auf deinem Computer gestartet hast und der Code übereinstimmt.",
    doneApproved:
      "Bestätigt. Der Computer schließt die Anmeldung in ein paar Sekunden selbst ab.",
    doneDenied: "Abgelehnt. Der Computer ist nicht angemeldet.",
    alreadyDecided: "Diese Anmeldung wurde schon beantwortet.",
    toDevices: "Zu den Geräten",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel oder AMD" : arch,
  },
  es: {
    title: "Dispositivos",
    description:
      "Ordenadores que pueden usar tus credenciales guardadas a través de palaia. Nunca ven las credenciales en sí.",
    back: "Ajustes",
    loading: "Cargando…",
    loadErrorTitle: "No se pudieron cargar tus dispositivos",
    loadErrorText: "palaia no respondió. Puede que se esté reiniciando.",
    needsSignInTitle: "Los dispositivos requieren iniciar sesión en el panel",
    needsSignInText:
      "Un dispositivo que apruebas puede usar tus claves guardadas, así que palaia solo te deja aprobar dispositivos después de iniciar sesión. Si no, cualquiera de tu red podría aprobar uno.",
    retry: "Volver a intentarlo",

    addTitle: "Añadir un dispositivo",
    addDescription:
      "Pega una línea en una terminal del ordenador. Instala el comando palaia e inicia sesión en el ordenador. Después lo confirmas aquí.",
    unixLabel: "Mac y Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Copiar",
    copyTitle: "Copiar esta línea",
    copied: "Línea copiada. Pégala en la terminal del ordenador.",
    copyFailed: "No se pudo copiar. Selecciona la línea y cópiala tú mismo.",

    waitingTitle: "Esperando tu respuesta",
    waitingDescription:
      "Comprueba que el código coincide con el del ordenador antes de aprobarlo.",
    code: (code: string) => `Código ${code}`,
    requested: (when: string) => `solicitado ${when}`,
    approve: "Aprobar",
    deny: "Rechazar",
    approved: (name: string) =>
      `${name} está aprobado. Termina de iniciar sesión por sí solo.`,
    denied: (name: string) => `${name} fue rechazado.`,
    decideFailed:
      "No se pudo guardar tu respuesta. Puede que el inicio de sesión haya caducado; vuelve a iniciarlo en el ordenador.",

    listTitle: "Dispositivos con sesión iniciada",
    empty: "Aún no hay dispositivos. Añade uno con la línea de arriba.",
    colName: "Nombre",
    colSystem: "Sistema",
    colSignedIn: "Sesión iniciada",
    colLastUse: "Último uso",
    never: "Aún sin usar",
    signOut: "Cerrar sesión",
    signOutTitle: (name: string) => `¿Cerrar sesión en ${name}?`,
    signOutText:
      "Ya no podrá usar tus credenciales a partir de su próxima solicitud. Para volver a usarlo, añádelo de nuevo.",
    signOutConfirm: "Cerrar sesión del dispositivo",
    signedOut: (name: string) => `${name} tiene la sesión cerrada.`,
    signOutFailed: "No se pudo cerrar la sesión del dispositivo. Vuelve a intentarlo.",

    confirmTitle: "Iniciar sesión en un dispositivo",
    confirmDescription:
      "Un ordenador pide usar tus credenciales guardadas a través de palaia.",
    enterCode: "Código que muestra el ordenador",
    enterCodeHint: "Ocho letras, como BCDF-GHJK.",
    continue: "Continuar",
    notFoundTitle: "No hay ningún inicio de sesión con este código",
    notFoundText:
      "Ha caducado (a los diez minutos) o el código está mal escrito. Vuelve a iniciar el inicio de sesión en el ordenador.",
    wantsTitle: (name: string) => `${name} quiere iniciar sesión`,
    fieldName: "Ordenador",
    fieldSystem: "Sistema",
    fieldTime: "Solicitado a las",
    fieldCode: "Código",
    matchHint:
      "Aprueba solo si lo iniciaste tú en tu propio ordenador y el código coincide.",
    doneApproved:
      "Aprobado. El ordenador termina de iniciar sesión por sí solo en unos segundos.",
    doneDenied: "Rechazado. El ordenador no tiene la sesión iniciada.",
    alreadyDecided: "Este inicio de sesión ya se respondió.",
    toDevices: "Ir a Dispositivos",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel o AMD" : arch,
  },
  fr: {
    title: "Appareils",
    description:
      "Des ordinateurs qui peuvent utiliser tes identifiants enregistrés via palaia. Ils ne voient jamais les identifiants eux-mêmes.",
    back: "Réglages",
    loading: "Chargement…",
    loadErrorTitle: "Impossible de charger tes appareils",
    loadErrorText: "palaia n'a pas répondu. Il redémarre peut-être.",
    needsSignInTitle: "Les appareils nécessitent la connexion au tableau de bord",
    needsSignInText:
      "Un appareil que tu approuves peut utiliser tes clés enregistrées, donc palaia ne te laisse approuver des appareils qu'après connexion. Sinon, n'importe qui sur ton réseau pourrait en approuver un.",
    retry: "Réessayer",

    addTitle: "Ajouter un appareil",
    addDescription:
      "Colle une ligne dans un terminal sur l'ordinateur. Elle installe la commande palaia et connecte l'ordinateur. Tu le confirmes ensuite ici.",
    unixLabel: "Mac et Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Copier",
    copyTitle: "Copier cette ligne",
    copied: "Ligne copiée. Colle-la dans le terminal de l'ordinateur.",
    copyFailed: "Impossible de copier. Sélectionne la ligne et copie-la toi-même.",

    waitingTitle: "En attente de ta réponse",
    waitingDescription:
      "Vérifie que le code correspond à celui de l'ordinateur avant d'approuver.",
    code: (code: string) => `Code ${code}`,
    requested: (when: string) => `demandé ${when}`,
    approve: "Approuver",
    deny: "Refuser",
    approved: (name: string) =>
      `${name} est approuvé. Il termine la connexion tout seul.`,
    denied: (name: string) => `${name} a été refusé.`,
    decideFailed:
      "Impossible d'enregistrer ta réponse. La connexion a peut-être expiré ; relance-la sur l'ordinateur.",

    listTitle: "Appareils connectés",
    empty: "Aucun appareil pour l'instant. Ajoutes-en un avec la ligne ci-dessus.",
    colName: "Nom",
    colSystem: "Système",
    colSignedIn: "Connecté",
    colLastUse: "Dernière utilisation",
    never: "Pas encore utilisé",
    signOut: "Déconnecter",
    signOutTitle: (name: string) => `Déconnecter ${name} ?`,
    signOutText:
      "Il ne pourra plus utiliser tes identifiants dès sa prochaine requête. Pour le réutiliser, ajoute-le à nouveau.",
    signOutConfirm: "Déconnecter l'appareil",
    signedOut: (name: string) => `${name} est déconnecté.`,
    signOutFailed: "Impossible de déconnecter l'appareil. Réessaie.",

    confirmTitle: "Connecter un appareil",
    confirmDescription:
      "Un ordinateur demande à utiliser tes identifiants enregistrés via palaia.",
    enterCode: "Code affiché sur l'ordinateur",
    enterCodeHint: "Huit lettres, comme BCDF-GHJK.",
    continue: "Continuer",
    notFoundTitle: "Aucune connexion avec ce code",
    notFoundText:
      "Elle a expiré (après dix minutes) ou le code est mal saisi. Relance la connexion sur l'ordinateur.",
    wantsTitle: (name: string) => `${name} veut se connecter`,
    fieldName: "Ordinateur",
    fieldSystem: "Système",
    fieldTime: "Demandé à",
    fieldCode: "Code",
    matchHint:
      "N'approuve que si tu l'as lancé toi-même sur ton propre ordinateur et que le code correspond.",
    doneApproved:
      "Approuvé. L'ordinateur termine la connexion tout seul en quelques secondes.",
    doneDenied: "Refusé. L'ordinateur n'est pas connecté.",
    alreadyDecided: "Cette connexion a déjà reçu une réponse.",
    toDevices: "Aller aux appareils",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel ou AMD" : arch,
  },
  it: {
    title: "Dispositivi",
    description:
      "Computer che possono usare le tue credenziali salvate tramite palaia. Non vedono mai le credenziali in sé.",
    back: "Impostazioni",
    loading: "Caricamento…",
    loadErrorTitle: "Impossibile caricare i tuoi dispositivi",
    loadErrorText: "palaia non ha risposto. Forse si sta riavviando.",
    needsSignInTitle: "I dispositivi richiedono l'accesso alla dashboard",
    needsSignInText:
      "Un dispositivo che approvi può usare le tue chiavi salvate, quindi palaia ti lascia approvare dispositivi solo dopo l'accesso. Altrimenti chiunque nella tua rete potrebbe approvarne uno.",
    retry: "Riprova",

    addTitle: "Aggiungi un dispositivo",
    addDescription:
      "Incolla una riga in un terminale sul computer. Installa il comando palaia ed effettua l'accesso sul computer. Poi lo confermi qui.",
    unixLabel: "Mac e Linux",
    windowsLabel: "Windows (PowerShell)",
    copy: "Copia",
    copyTitle: "Copia questa riga",
    copied: "Riga copiata. Incollala nel terminale del computer.",
    copyFailed: "Impossibile copiare. Seleziona la riga e copiala tu stesso.",

    waitingTitle: "In attesa di te",
    waitingDescription:
      "Controlla che il codice corrisponda a quello sul computer prima di approvare.",
    code: (code: string) => `Codice ${code}`,
    requested: (when: string) => `richiesto ${when}`,
    approve: "Approva",
    deny: "Rifiuta",
    approved: (name: string) =>
      `${name} è approvato. Completa l'accesso da solo.`,
    denied: (name: string) => `${name} è stato rifiutato.`,
    decideFailed:
      "Impossibile salvare la tua risposta. L'accesso potrebbe essere scaduto; avvialo di nuovo sul computer.",

    listTitle: "Dispositivi con accesso effettuato",
    empty: "Ancora nessun dispositivo. Aggiungine uno con la riga qui sopra.",
    colName: "Nome",
    colSystem: "Sistema",
    colSignedIn: "Accesso effettuato",
    colLastUse: "Ultimo utilizzo",
    never: "Mai usato",
    signOut: "Disconnetti",
    signOutTitle: (name: string) => `Disconnettere ${name}?`,
    signOutText:
      "Dalla sua prossima richiesta non potrà più usare le tue credenziali. Per usarlo di nuovo, aggiungilo di nuovo.",
    signOutConfirm: "Disconnetti il dispositivo",
    signedOut: (name: string) => `${name} è disconnesso.`,
    signOutFailed: "Impossibile disconnettere il dispositivo. Riprova.",

    confirmTitle: "Collega un dispositivo",
    confirmDescription:
      "Un computer chiede di usare le tue credenziali salvate tramite palaia.",
    enterCode: "Codice mostrato dal computer",
    enterCodeHint: "Otto lettere, come BCDF-GHJK.",
    continue: "Continua",
    notFoundTitle: "Nessun accesso con questo codice",
    notFoundText:
      "È scaduto (dopo dieci minuti) oppure il codice è sbagliato. Avvia di nuovo l'accesso sul computer.",
    wantsTitle: (name: string) => `${name} vuole accedere`,
    fieldName: "Computer",
    fieldSystem: "Sistema",
    fieldTime: "Richiesto alle",
    fieldCode: "Codice",
    matchHint:
      "Approva solo se l'hai avviato tu sul tuo computer e il codice corrisponde.",
    doneApproved:
      "Approvato. Il computer completa l'accesso da solo in pochi secondi.",
    doneDenied: "Rifiutato. Il computer non ha effettuato l'accesso.",
    alreadyDecided: "A questo accesso è già stata data una risposta.",
    toDevices: "Vai ai dispositivi",

    os: (os: string) =>
      os === "darwin"
        ? "macOS"
        : os === "linux"
          ? "Linux"
          : os === "windows"
            ? "Windows"
            : os,
    arch: (arch: string) =>
      arch === "arm64" ? "ARM" : arch === "amd64" ? "Intel o AMD" : arch,
  },
});
