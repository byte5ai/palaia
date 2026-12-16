/**
 * The default texts of the shared components — "Try again", "Details",
 * "Loading…" (`EmptyState.tsx`) and the add-on settings form
 * (`ConfigSchemaForm.tsx`) — in every language, see `lib/i18n.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const sharedComponentsMessages = defineMessages("sharedComponents", {
  en: {
    tryAgain: "Try again",
    details: "Details",
    loading: "Loading…",
    nothingToSetUp: "Nothing to set up. It's ready to install.",
    chooseOne: "Choose one…",
    secretSaved: "Saved in palaia and never shown again.",
    pathHint: "A folder on the server palaia runs on, shared with the add-on.",
  },
  de: {
    tryAgain: "Noch einmal versuchen",
    details: "Details",
    loading: "Wird geladen …",
    nothingToSetUp: "Nichts einzurichten. Es ist bereit zur Installation.",
    chooseOne: "Wähle eine Option …",
    secretSaved: "In palaia gespeichert und nie wieder angezeigt.",
    pathHint: "Ein Ordner auf dem Server, auf dem palaia läuft, geteilt mit dem Add-on.",
  },
  es: {
    tryAgain: "Volver a intentarlo",
    details: "Detalles",
    loading: "Cargando…",
    nothingToSetUp: "No hay nada que configurar. Está listo para instalar.",
    chooseOne: "Elige una opción…",
    secretSaved: "Se guarda en palaia y no se vuelve a mostrar.",
    pathHint: "Una carpeta del servidor donde se ejecuta palaia, compartida con el complemento.",
  },
  fr: {
    tryAgain: "Réessayer",
    details: "Détails",
    loading: "Chargement…",
    nothingToSetUp: "Rien à configurer. C'est prêt à être installé.",
    chooseOne: "Choisis une option…",
    secretSaved: "Enregistré dans palaia et jamais réaffiché.",
    pathHint: "Un dossier du serveur sur lequel palaia tourne, partagé avec le module.",
  },
  it: {
    tryAgain: "Riprova",
    details: "Dettagli",
    loading: "Caricamento…",
    nothingToSetUp: "Niente da configurare. È pronto per l'installazione.",
    chooseOne: "Scegli un'opzione…",
    secretSaved: "Salvato in palaia e non mostrato più.",
    pathHint: "Una cartella del server su cui gira palaia, condivisa con il componente aggiuntivo.",
  },
});
