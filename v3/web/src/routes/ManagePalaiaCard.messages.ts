/**
 * AI apps › "Manage palaia" (`ManagePalaiaCard.tsx`) in every language —
 * see `lib/i18n.ts`. What the hub sends in an error stays as it comes.
 */
import { defineMessages } from "../lib/i18n";

export const managePalaiaMessages = defineMessages("managePalaia", {
  en: {
    title: "Manage palaia",
    description:
      "Apps you allow here can change palaia's settings and start its actions — updates, " +
      "backups, connections — the way this dashboard does. Every call is listed under " +
      "Settings › Activity.",
    noApp: "No app is connected yet.",
    colConnection: "Connection",
    colToolSet: "Tool set",
    colLastRequest: "Last request",
    noRequestYet: "No request yet",
    colMay: "May manage palaia",
    colAction: "Action",
    howKey: "Access key",
    howSignIn: "Signed in with your account",
    yes: "Yes",
    no: "No",
    takeBack: "Take back",
    takeBackLabel: (name: string) => `Take back: ${name}`,
    allow: "Allow",
    allowLabel: (name: string) => `Allow: ${name}`,
    allowedToast: (name: string) => `${name} may now manage palaia.`,
    takenBackToast: (name: string) => `${name} can no longer manage palaia.`,
    confirmTitle: (name: string) => `Let ${name} manage palaia?`,
    confirmText:
      "Only allow this for an app you trust like yourself. It could change every setting and start every action this dashboard has, including installing updates and revoking other connections.",
    renewNote: "The app gets the permission the next time it renews its sign-in, within 15 minutes.",
  },
  de: {
    title: "palaia verwalten",
    description:
      "Apps, die du hier erlaubst, können die Einstellungen von palaia ändern und seine Aktionen starten — Updates, " +
      "Backups, Verbindungen — so wie dieses Dashboard. Jeder Aufruf steht unter " +
      "Einstellungen › Aktivität.",
    noApp: "Noch keine App verbunden.",
    colConnection: "Verbindung",
    colToolSet: "Tool-Set",
    colLastRequest: "Letzte Anfrage",
    noRequestYet: "Noch keine Anfrage",
    colMay: "Darf palaia verwalten",
    colAction: "Aktion",
    howKey: "Zugangsschlüssel",
    howSignIn: "Mit deinem Konto angemeldet",
    yes: "Ja",
    no: "Nein",
    takeBack: "Entziehen",
    takeBackLabel: (name: string) => `Entziehen: ${name}`,
    allow: "Erlauben",
    allowLabel: (name: string) => `Erlauben: ${name}`,
    allowedToast: (name: string) => `${name} darf palaia jetzt verwalten.`,
    takenBackToast: (name: string) => `${name} darf palaia nicht mehr verwalten.`,
    confirmTitle: (name: string) => `${name} erlauben, palaia zu verwalten?`,
    confirmText:
      "Erlaube das nur einer App, der du so vertraust wie dir selbst. Sie könnte jede Einstellung ändern und jede Aktion starten, die dieses Dashboard hat, auch Updates installieren und andere Verbindungen widerrufen.",
    renewNote:
      "Die App bekommt die Berechtigung, sobald sie ihre Anmeldung das nächste Mal erneuert, spätestens nach 15 Minuten.",
  },
  es: {
    title: "Administrar palaia",
    description:
      "Las apps que permitas aquí pueden cambiar los ajustes de palaia e iniciar sus acciones — actualizaciones, " +
      "copias de seguridad, conexiones — igual que este panel. Cada llamada aparece en " +
      "Ajustes › Actividad.",
    noApp: "Todavía no hay ninguna app conectada.",
    colConnection: "Conexión",
    colToolSet: "Conjunto de herramientas",
    colLastRequest: "Última solicitud",
    noRequestYet: "Aún sin solicitudes",
    colMay: "Puede administrar palaia",
    colAction: "Acción",
    howKey: "Clave de acceso",
    howSignIn: "Sesión iniciada con tu cuenta",
    yes: "Sí",
    no: "No",
    takeBack: "Retirar",
    takeBackLabel: (name: string) => `Retirar: ${name}`,
    allow: "Permitir",
    allowLabel: (name: string) => `Permitir: ${name}`,
    allowedToast: (name: string) => `${name} ya puede administrar palaia.`,
    takenBackToast: (name: string) => `${name} ya no puede administrar palaia.`,
    confirmTitle: (name: string) => `¿Dejar que ${name} administre palaia?`,
    confirmText:
      "Permítelo solo a una app en la que confíes como en ti mismo. Podría cambiar todos los ajustes e iniciar todas las acciones de este panel, incluidas instalar actualizaciones y revocar otras conexiones.",
    renewNote:
      "La app recibe el permiso la próxima vez que renueve su inicio de sesión, en un máximo de 15 minutos.",
  },
  fr: {
    title: "Gérer palaia",
    description:
      "Les apps que tu autorises ici peuvent modifier les réglages de palaia et lancer ses actions — mises à jour, " +
      "sauvegardes, connexions — comme ce tableau de bord. Chaque appel est listé sous " +
      "Réglages › Activité.",
    noApp: "Aucune app n'est encore connectée.",
    colConnection: "Connexion",
    colToolSet: "Jeu d'outils",
    colLastRequest: "Dernière requête",
    noRequestYet: "Pas encore de requête",
    colMay: "Peut gérer palaia",
    colAction: "Action",
    howKey: "Clé d'accès",
    howSignIn: "Connectée avec ton compte",
    yes: "Oui",
    no: "Non",
    takeBack: "Retirer",
    takeBackLabel: (name: string) => `Retirer : ${name}`,
    allow: "Autoriser",
    allowLabel: (name: string) => `Autoriser : ${name}`,
    allowedToast: (name: string) => `${name} peut maintenant gérer palaia.`,
    takenBackToast: (name: string) => `${name} ne peut plus gérer palaia.`,
    confirmTitle: (name: string) => `Laisser ${name} gérer palaia ?`,
    confirmText:
      "N'autorise cela que pour une app à qui tu fais confiance comme à toi-même. Elle pourrait modifier tous les réglages et lancer toutes les actions de ce tableau de bord, y compris installer des mises à jour et révoquer d'autres connexions.",
    renewNote:
      "L'app reçoit l'autorisation à son prochain renouvellement de connexion, dans les 15 minutes.",
  },
  it: {
    title: "Gestisci palaia",
    description:
      "Le app che autorizzi qui possono modificare le impostazioni di palaia e avviarne le azioni — aggiornamenti, " +
      "backup, connessioni — come fa questa dashboard. Ogni chiamata è elencata in " +
      "Impostazioni › Attività.",
    noApp: "Nessuna app è ancora collegata.",
    colConnection: "Connessione",
    colToolSet: "Set di strumenti",
    colLastRequest: "Ultima richiesta",
    noRequestYet: "Nessuna richiesta finora",
    colMay: "Può gestire palaia",
    colAction: "Azione",
    howKey: "Chiave di accesso",
    howSignIn: "Accesso con il tuo account",
    yes: "Sì",
    no: "No",
    takeBack: "Revoca",
    takeBackLabel: (name: string) => `Revoca: ${name}`,
    allow: "Consenti",
    allowLabel: (name: string) => `Consenti: ${name}`,
    allowedToast: (name: string) => `${name} ora può gestire palaia.`,
    takenBackToast: (name: string) => `${name} non può più gestire palaia.`,
    confirmTitle: (name: string) => `Lasciare che ${name} gestisca palaia?`,
    confirmText:
      "Consentilo solo a un'app di cui ti fidi come di te stesso. Potrebbe cambiare ogni impostazione e avviare ogni azione di questa dashboard, compresi l'installazione di aggiornamenti e la revoca di altre connessioni.",
    renewNote:
      "L'app ottiene il permesso al prossimo rinnovo del suo accesso, entro 15 minuti.",
  },
});
