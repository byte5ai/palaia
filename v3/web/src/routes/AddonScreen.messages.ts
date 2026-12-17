/**
 * An add-on's screen (issue 493), in English, German, Spanish, French and Italian — see `lib/i18n.ts`.
 * Reasons the hub sends when it closes the screen stay in its English.
 */
import { defineMessages } from "../lib/i18n";

export const addonScreenMessages = defineMessages("addonScreen", {
  en: {
    title: (name: string) => `${name}: screen`,
    untitled: "Add-on screen",
    description:
      "Sign in to the websites your AI apps should use. The browser keeps the sign-in; close this page when you are done.",
    back: "Add-ons",
    done: "Done",
    connecting: "Connecting to the screen…",
    closedTitle: "The screen is not connected",
    connectAgain: "Connect again",
    screenLabel: (name: string) => `${name} screen`,
    signInAgain: "Sign in to the dashboard again, then reopen the screen.",
    refused: "palaia refused to open the screen. Reload the page and try again.",
    closed: "The screen was closed.",
    lost: "The connection to the screen was lost. Check that the add-on is running, then try again.",
  },
  de: {
    title: (name: string) => `${name}: Bildschirm`,
    untitled: "Bildschirm des Add-ons",
    description:
      "Melde dich bei den Websites an, die deine KI-Apps nutzen sollen. Der Browser behält die Anmeldung; schließ diese Seite, wenn du fertig bist.",
    back: "Add-ons",
    done: "Fertig",
    connecting: "Verbinde mit dem Bildschirm …",
    closedTitle: "Der Bildschirm ist nicht verbunden",
    connectAgain: "Neu verbinden",
    screenLabel: (name: string) => `Bildschirm von ${name}`,
    signInAgain: "Melde dich im Dashboard erneut an und öffne den Bildschirm dann wieder.",
    refused: "palaia hat den Bildschirm nicht geöffnet. Lade die Seite neu und versuch es noch einmal.",
    closed: "Der Bildschirm wurde geschlossen.",
    lost: "Die Verbindung zum Bildschirm ist abgebrochen. Prüf, ob das Add-on läuft, und versuch es noch einmal.",
  },
  es: {
    title: (name: string) => `${name}: pantalla`,
    untitled: "Pantalla del complemento",
    description:
      "Inicia sesión en los sitios web que deben usar tus apps de IA. El navegador conserva el inicio de sesión; cierra esta página cuando termines.",
    back: "Complementos",
    done: "Listo",
    connecting: "Conectando con la pantalla…",
    closedTitle: "La pantalla no está conectada",
    connectAgain: "Volver a conectar",
    screenLabel: (name: string) => `Pantalla de ${name}`,
    signInAgain: "Inicia sesión de nuevo en el panel y vuelve a abrir la pantalla.",
    refused: "palaia no abrió la pantalla. Recarga la página y vuelve a intentarlo.",
    closed: "Se cerró la pantalla.",
    lost: "Se perdió la conexión con la pantalla. Comprueba que el complemento esté en marcha y vuelve a intentarlo.",
  },
  fr: {
    title: (name: string) => `${name} : écran`,
    untitled: "Écran du module",
    description:
      "Connecte-toi aux sites web que tes apps d'IA doivent utiliser. Le navigateur garde la connexion ; ferme cette page quand tu as fini.",
    back: "Modules",
    done: "Terminé",
    connecting: "Connexion à l'écran…",
    closedTitle: "L'écran n'est pas connecté",
    connectAgain: "Se reconnecter",
    screenLabel: (name: string) => `Écran de ${name}`,
    signInAgain: "Reconnecte-toi au tableau de bord, puis rouvre l'écran.",
    refused: "palaia n'a pas ouvert l'écran. Recharge la page et réessaie.",
    closed: "L'écran a été fermé.",
    lost: "La connexion à l'écran a été perdue. Vérifie que le module est en marche, puis réessaie.",
  },
  it: {
    title: (name: string) => `${name}: schermata`,
    untitled: "Schermata del componente aggiuntivo",
    description:
      "Accedi ai siti web che le tue app di AI devono usare. Il browser conserva l'accesso; chiudi questa pagina quando hai finito.",
    back: "Componenti aggiuntivi",
    done: "Fatto",
    connecting: "Connessione alla schermata…",
    closedTitle: "La schermata non è connessa",
    connectAgain: "Connetti di nuovo",
    screenLabel: (name: string) => `Schermata di ${name}`,
    signInAgain: "Accedi di nuovo alla dashboard, poi riapri la schermata.",
    refused: "palaia non ha aperto la schermata. Ricarica la pagina e riprova.",
    closed: "La schermata è stata chiusa.",
    lost: "La connessione alla schermata si è interrotta. Controlla che il componente aggiuntivo sia in esecuzione e riprova.",
  },
});

type AddonScreenText = (typeof addonScreenMessages)["byLocale"]["en"];

/** What to tell the owner when the screen's connection ends. Close codes
 * from `palaia_hub.admin_session` (4401) and `palaia_hub.security.cross_site`
 * (4403) carry no reason; `palaia_hub.market.screen` sends its own. */
export function closeReason(
  event: Pick<CloseEvent, "code" | "reason" | "wasClean">,
  t: AddonScreenText,
): string {
  if (event.reason) return event.reason;
  if (event.code === 4401) return t.signInAgain;
  if (event.code === 4403) return t.refused;
  if (event.wasClean) return t.closed;
  return t.lost;
}
