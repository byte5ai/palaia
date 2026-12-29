/**
 * Signing in to an outside server (SPEC-706), in English, German, Spanish, French and Italian — see
 * `lib/i18n.ts`. Reasons the hub sends stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const addonSignInMessages = defineMessages("addonSignIn", {
  en: {
    signInNeeded: "Sign-in needed",
    moreAccess: "Asks for more access",
    signIn: "Sign in",
    signOut: "Sign out",
    signOutTitle: (name: string) => `Sign out of ${name}?`,
    signOutText:
      "palaia forgets this sign-in. Its tools stop working until you sign in again.",
    signedOutToast: (name: string) => `Signed out of ${name}.`,

    title: (name: string) => `Sign in to ${name}`,
    description:
      "You sign in on the service's own page. palaia keeps the sign-in encrypted on this server and never shows it.",
    loading: "Asking the service how to sign in…",
    cannotStart: (reason: string) => `Can't sign in: ${reason}`,
    actsAsYouTitle: "Everyone using it through palaia acts as you",
    actsAsYou:
      "Every AI app and person connected to palaia uses this service under your account, with the access you allow here.",
    stepUp: (scopes: string) =>
      `The service asked for more access than you allowed: ${scopes}. Check what you allow, then sign in again.`,
    signsInAt: "Signs in at",
    accessLabel: "Access you allow",
    accessHint: "Preselected is what the service asks for. Allow less if you want.",
    noAccessListed: "The service names no access levels; it decides what to grant.",
    extraAccess: "More access, by name",
    extraAccessHint: "Separate several names with spaces.",
    advanced: "Advanced: choose the access or use your own client",
    openAgain: "Open the page again",
    tabSteps: (issuer: string) =>
      `Sign in at ${issuer} in the tab that just opened. palaia then continues here by itself.`,
    start: "Sign in",
    starting: "Preparing…",
    openPage: "Open the sign-in page",
    pasteSteps:
      "Open the sign-in page and allow access. Your browser then shows an error page, which is expected: copy its address and paste it here.",
    pasteLabel: "Address after signing in",
    finish: "Finish sign-in",
    finishing: "Finishing…",
    returnSteps:
      "Open the sign-in page and allow access. palaia then continues here by itself.",
    pageFails: "The page refuses palaia's return address?",
    pasteInstead: "Paste the address instead",
    signedInToast: (name: string) => `Signed in to ${name}. Its tools work now.`,
    cancel: "Cancel",

    clientTitle: "This service needs a client you register yourself",
    clientText:
      "It does not let palaia register itself. Register palaia with the service, give it this return address, then enter what the service gives you:",
    ownClient: "Use a client you registered yourself",
    ownClientText: "Give the service this return address:",
    addressRefused: "The service does not accept this address",
    returnsTo: "The service must know this return address:",
    returnsElsewhere:
      "The dashboard is open at another address now. If palaia no longer answers at this one, forget the client and enter it again.",
    clientId: "Client ID",
    clientSecret: "Client secret",
    clientSecretHint: "Only if the service gave you one. It is stored encrypted.",
    saveClient: "Save client",
    savingClient: "Saving…",
    removeClient: "Forget this client",
    usesOwnClient: "Signs in with the client you registered.",
  },
  de: {
    signInNeeded: "Anmeldung nötig",
    moreAccess: "Will mehr Zugriff",
    signIn: "Anmelden",
    signOut: "Abmelden",
    signOutTitle: (name: string) => `Von ${name} abmelden?`,
    signOutText:
      "palaia vergisst diese Anmeldung. Seine Tools funktionieren erst wieder, wenn du dich erneut anmeldest.",
    signedOutToast: (name: string) => `Von ${name} abgemeldet.`,

    title: (name: string) => `Bei ${name} anmelden`,
    description:
      "Du meldest dich auf der Seite des Dienstes an. palaia bewahrt die Anmeldung verschlüsselt auf diesem Server auf und zeigt sie nie an.",
    loading: "Frage den Dienst, wie die Anmeldung geht …",
    cannotStart: (reason: string) => `Anmeldung nicht möglich: ${reason}`,
    actsAsYouTitle: "Alle, die es über palaia nutzen, handeln als du",
    actsAsYou:
      "Jede KI-App und jede Person, die mit palaia verbunden ist, nutzt diesen Dienst unter deinem Konto, mit dem Zugriff, den du hier erlaubst.",
    stepUp: (scopes: string) =>
      `Der Dienst will mehr Zugriff, als du erlaubt hast: ${scopes}. Prüfe, was du erlaubst, und melde dich erneut an.`,
    signsInAt: "Anmeldung bei",
    accessLabel: "Zugriff, den du erlaubst",
    accessHint: "Vorausgewählt ist, was der Dienst verlangt. Du kannst weniger erlauben.",
    noAccessListed: "Der Dienst nennt keine Zugriffsstufen; er entscheidet selbst, was er gewährt.",
    extraAccess: "Weiterer Zugriff, mit Namen",
    extraAccessHint: "Mehrere Namen durch Leerzeichen trennen.",
    advanced: "Erweitert: Zugriff wählen oder eigenen Client nutzen",
    openAgain: "Seite noch einmal öffnen",
    tabSteps: (issuer: string) =>
      `Melde dich im neuen Tab bei ${issuer} an. palaia macht danach hier von selbst weiter.`,
    start: "Anmelden",
    starting: "Bereite vor …",
    openPage: "Anmeldeseite öffnen",
    pasteSteps:
      "Öffne die Anmeldeseite und erlaube den Zugriff. Danach zeigt dein Browser eine Fehlerseite, das ist normal: Kopiere ihre Adresse und füge sie hier ein.",
    pasteLabel: "Adresse nach der Anmeldung",
    finish: "Anmeldung abschließen",
    finishing: "Schließe ab …",
    returnSteps:
      "Öffne die Anmeldeseite und erlaube den Zugriff. palaia macht danach hier von selbst weiter.",
    pageFails: "Die Seite lehnt die Rücksprungadresse von palaia ab?",
    pasteInstead: "Adresse stattdessen einfügen",
    signedInToast: (name: string) => `Bei ${name} angemeldet. Seine Tools funktionieren jetzt.`,
    cancel: "Abbrechen",

    clientTitle: "Dieser Dienst braucht einen Client, den du selbst registrierst",
    clientText:
      "Er lässt palaia sich nicht selbst registrieren. Registriere palaia beim Dienst, gib dabei diese Rücksprungadresse an und trage dann ein, was der Dienst dir gibt:",
    ownClient: "Einen selbst registrierten Client verwenden",
    ownClientText: "Gib dem Dienst diese Rücksprungadresse:",
    addressRefused: "Der Dienst nimmt diese Adresse nicht an",
    returnsTo: "Der Dienst muss diese Rücksprungadresse kennen:",
    returnsElsewhere:
      "Das Dashboard ist gerade unter einer anderen Adresse geöffnet. Antwortet palaia unter dieser hier nicht mehr, vergiss den Client und trag ihn neu ein.",
    clientId: "Client-ID",
    clientSecret: "Client-Secret",
    clientSecretHint: "Nur, wenn der Dienst dir eines gegeben hat. Es wird verschlüsselt gespeichert.",
    saveClient: "Client speichern",
    savingClient: "Speichere …",
    removeClient: "Diesen Client vergessen",
    usesOwnClient: "Meldet sich mit dem Client an, den du registriert hast.",
  },
  es: {
    signInNeeded: "Hace falta iniciar sesión",
    moreAccess: "Pide más acceso",
    signIn: "Iniciar sesión",
    signOut: "Cerrar sesión",
    signOutTitle: (name: string) => `¿Cerrar sesión en ${name}?`,
    signOutText:
      "palaia olvida este inicio de sesión. Sus herramientas dejan de funcionar hasta que vuelvas a iniciar sesión.",
    signedOutToast: (name: string) => `Sesión cerrada en ${name}.`,

    title: (name: string) => `Iniciar sesión en ${name}`,
    description:
      "Inicias sesión en la página del propio servicio. palaia guarda el inicio de sesión cifrado en este servidor y nunca lo muestra.",
    loading: "Preguntando al servicio cómo iniciar sesión…",
    cannotStart: (reason: string) => `No se puede iniciar sesión: ${reason}`,
    actsAsYouTitle: "Todos los que lo usen a través de palaia actúan como tú",
    actsAsYou:
      "Todas las apps de IA y personas conectadas a palaia usan este servicio con tu cuenta, con el acceso que permitas aquí.",
    stepUp: (scopes: string) =>
      `El servicio pidió más acceso del que permitiste: ${scopes}. Revisa lo que permites y vuelve a iniciar sesión.`,
    signsInAt: "Inicia sesión en",
    accessLabel: "Acceso que permites",
    accessHint: "Viene marcado lo que pide el servicio. Puedes permitir menos.",
    noAccessListed: "El servicio no indica niveles de acceso; él decide qué concede.",
    extraAccess: "Más acceso, por nombre",
    extraAccessHint: "Separa varios nombres con espacios.",
    advanced: "Avanzado: elegir el acceso o usar tu propio cliente",
    openAgain: "Abrir la página otra vez",
    tabSteps: (issuer: string) =>
      `Inicia sesión en ${issuer} en la pestaña nueva. Después palaia continúa aquí por sí sola.`,
    start: "Iniciar sesión",
    starting: "Preparando…",
    openPage: "Abrir la página de inicio de sesión",
    pasteSteps:
      "Abre la página de inicio de sesión y permite el acceso. Después tu navegador muestra una página de error, es lo esperado: copia su dirección y pégala aquí.",
    pasteLabel: "Dirección tras iniciar sesión",
    finish: "Terminar el inicio de sesión",
    finishing: "Terminando…",
    returnSteps:
      "Abre la página de inicio de sesión y permite el acceso. Después palaia continúa aquí por sí sola.",
    pageFails: "¿La página rechaza la dirección de retorno de palaia?",
    pasteInstead: "Pegar la dirección en su lugar",
    signedInToast: (name: string) => `Sesión iniciada en ${name}. Sus herramientas ya funcionan.`,
    cancel: "Cancelar",

    clientTitle: "Este servicio necesita un cliente que registres tú mismo",
    clientText:
      "No deja que palaia se registre sola. Registra palaia en el servicio, indícale esta dirección de retorno y escribe aquí lo que te dé el servicio:",
    ownClient: "Usar un cliente que registraste tú",
    ownClientText: "Indica al servicio esta dirección de retorno:",
    addressRefused: "El servicio no acepta esta dirección",
    returnsTo: "El servicio debe conocer esta dirección de retorno:",
    returnsElsewhere:
      "El panel está abierto ahora en otra dirección. Si palaia ya no responde en esta, olvida el cliente y vuelve a introducirlo.",
    clientId: "ID de cliente",
    clientSecret: "Secreto de cliente",
    clientSecretHint: "Solo si el servicio te dio uno. Se guarda cifrado.",
    saveClient: "Guardar cliente",
    savingClient: "Guardando…",
    removeClient: "Olvidar este cliente",
    usesOwnClient: "Inicia sesión con el cliente que registraste.",
  },
  fr: {
    signInNeeded: "Connexion requise",
    moreAccess: "Demande plus d'accès",
    signIn: "Se connecter",
    signOut: "Se déconnecter",
    signOutTitle: (name: string) => `Se déconnecter de ${name} ?`,
    signOutText:
      "palaia oublie cette connexion. Ses outils ne fonctionnent plus tant que tu ne te reconnectes pas.",
    signedOutToast: (name: string) => `Déconnecté de ${name}.`,

    title: (name: string) => `Se connecter à ${name}`,
    description:
      "Tu te connectes sur la page du service lui-même. palaia garde la connexion chiffrée sur ce serveur et ne l'affiche jamais.",
    loading: "On demande au service comment se connecter…",
    cannotStart: (reason: string) => `Connexion impossible : ${reason}`,
    actsAsYouTitle: "Tous ceux qui l'utilisent via palaia agissent comme toi",
    actsAsYou:
      "Chaque app d'IA et chaque personne connectée à palaia utilise ce service avec ton compte, avec l'accès que tu autorises ici.",
    stepUp: (scopes: string) =>
      `Le service a demandé plus d'accès que tu n'en as autorisé : ${scopes}. Vérifie ce que tu autorises, puis reconnecte-toi.`,
    signsInAt: "Connexion à",
    accessLabel: "Accès que tu autorises",
    accessHint: "Ce que le service demande est déjà coché. Tu peux en autoriser moins.",
    noAccessListed: "Le service n'indique aucun niveau d'accès ; c'est lui qui décide de ce qu'il accorde.",
    extraAccess: "Accès supplémentaire, par nom",
    extraAccessHint: "Sépare plusieurs noms par des espaces.",
    advanced: "Avancé : choisir l'accès ou utiliser ton propre client",
    openAgain: "Rouvrir la page",
    tabSteps: (issuer: string) =>
      `Connecte-toi à ${issuer} dans le nouvel onglet. palaia continue ensuite ici toute seule.`,
    start: "Se connecter",
    starting: "Préparation…",
    openPage: "Ouvrir la page de connexion",
    pasteSteps:
      "Ouvre la page de connexion et autorise l'accès. Ton navigateur affiche ensuite une page d'erreur, c'est normal : copie son adresse et colle-la ici.",
    pasteLabel: "Adresse après la connexion",
    finish: "Terminer la connexion",
    finishing: "Finalisation…",
    returnSteps:
      "Ouvre la page de connexion et autorise l'accès. palaia continue ensuite ici toute seule.",
    pageFails: "La page refuse l'adresse de retour de palaia ?",
    pasteInstead: "Coller l'adresse à la place",
    signedInToast: (name: string) => `Connecté à ${name}. Ses outils fonctionnent maintenant.`,
    cancel: "Annuler",

    clientTitle: "Ce service a besoin d'un client que tu enregistres toi-même",
    clientText:
      "Il ne laisse pas palaia s'enregistrer toute seule. Enregistre palaia auprès du service, donne-lui cette adresse de retour, puis saisis ce que le service te fournit :",
    ownClient: "Utiliser un client que tu as enregistré toi-même",
    ownClientText: "Donne au service cette adresse de retour :",
    addressRefused: "Le service n'accepte pas cette adresse",
    returnsTo: "Le service doit connaître cette adresse de retour :",
    returnsElsewhere:
      "Le tableau de bord est ouvert à une autre adresse. Si palaia ne répond plus à celle-ci, oublie le client et saisis-le de nouveau.",
    clientId: "ID client",
    clientSecret: "Secret client",
    clientSecretHint: "Seulement si le service t'en a donné un. Il est stocké chiffré.",
    saveClient: "Enregistrer le client",
    savingClient: "Enregistrement…",
    removeClient: "Oublier ce client",
    usesOwnClient: "Se connecte avec le client que tu as enregistré.",
  },
  it: {
    signInNeeded: "Accesso necessario",
    moreAccess: "Chiede più accesso",
    signIn: "Accedi",
    signOut: "Esci",
    signOutTitle: (name: string) => `Uscire da ${name}?`,
    signOutText:
      "palaia dimentica questo accesso. I suoi strumenti non funzionano finché non accedi di nuovo.",
    signedOutToast: (name: string) => `Uscito da ${name}.`,

    title: (name: string) => `Accedi a ${name}`,
    description:
      "Accedi sulla pagina del servizio stesso. palaia conserva l'accesso cifrato su questo server e non lo mostra mai.",
    loading: "Chiedo al servizio come accedere…",
    cannotStart: (reason: string) => `Impossibile accedere: ${reason}`,
    actsAsYouTitle: "Tutti quelli che lo usano tramite palaia agiscono come te",
    actsAsYou:
      "Ogni app di AI e ogni persona collegata a palaia usa questo servizio con il tuo account, con l'accesso che permetti qui.",
    stepUp: (scopes: string) =>
      `Il servizio ha chiesto più accesso di quello che hai permesso: ${scopes}. Controlla cosa permetti e accedi di nuovo.`,
    signsInAt: "Accede a",
    accessLabel: "Accesso che permetti",
    accessHint: "È già selezionato ciò che il servizio chiede. Puoi permettere meno.",
    noAccessListed: "Il servizio non indica livelli di accesso; decide lui cosa concedere.",
    extraAccess: "Altro accesso, per nome",
    extraAccessHint: "Separa più nomi con degli spazi.",
    advanced: "Avanzato: scegli l'accesso o usa un tuo client",
    openAgain: "Apri di nuovo la pagina",
    tabSteps: (issuer: string) =>
      `Accedi a ${issuer} nella nuova scheda. Poi palaia continua qui da sola.`,
    start: "Accedi",
    starting: "Preparazione…",
    openPage: "Apri la pagina di accesso",
    pasteSteps:
      "Apri la pagina di accesso e consenti l'accesso. Poi il browser mostra una pagina di errore, è previsto: copia il suo indirizzo e incollalo qui.",
    pasteLabel: "Indirizzo dopo l'accesso",
    finish: "Completa l'accesso",
    finishing: "Completamento…",
    returnSteps:
      "Apri la pagina di accesso e consenti l'accesso. Poi palaia continua qui da sola.",
    pageFails: "La pagina rifiuta l'indirizzo di ritorno di palaia?",
    pasteInstead: "Incolla invece l'indirizzo",
    signedInToast: (name: string) => `Accesso a ${name} effettuato. I suoi strumenti ora funzionano.`,
    cancel: "Annulla",

    clientTitle: "Questo servizio richiede un client che registri tu stesso",
    clientText:
      "Non permette a palaia di registrarsi da sola. Registra palaia presso il servizio, indica questo indirizzo di ritorno e inserisci ciò che il servizio ti dà:",
    ownClient: "Usa un client registrato da te",
    ownClientText: "Indica al servizio questo indirizzo di ritorno:",
    addressRefused: "Il servizio non accetta questo indirizzo",
    returnsTo: "Il servizio deve conoscere questo indirizzo di ritorno:",
    returnsElsewhere:
      "La dashboard ora è aperta a un altro indirizzo. Se palaia non risponde più a questo, dimentica il client e inseriscilo di nuovo.",
    clientId: "ID client",
    clientSecret: "Segreto del client",
    clientSecretHint: "Solo se il servizio te ne ha dato uno. Viene salvato cifrato.",
    saveClient: "Salva il client",
    savingClient: "Salvataggio…",
    removeClient: "Dimentica questo client",
    usesOwnClient: "Accede con il client che hai registrato.",
  },
});
