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
    storedSecretHint:
      "A value is saved. Type a new one to replace it, or leave the field empty to keep it.",
    removeStored: "Remove the saved value",
    moveUp: (name: string) => `Move ${name} up`,
    moveDown: (name: string) => `Move ${name} down`,
    orderHint: "Asked in this order. Tick what you want to use.",
    choicesFailed: "palaia couldn't load the choices.",
  },
  de: {
    tryAgain: "Noch einmal versuchen",
    details: "Details",
    loading: "Wird geladen …",
    nothingToSetUp: "Nichts einzurichten. Es ist bereit zur Installation.",
    chooseOne: "Wähle eine Option …",
    secretSaved: "In palaia gespeichert und nie wieder angezeigt.",
    pathHint: "Ein Ordner auf dem Server, auf dem palaia läuft, geteilt mit dem Add-on.",
    storedSecretHint:
      "Ein Wert ist gespeichert. Gib einen neuen ein, um ihn zu ersetzen, oder lass das Feld leer, um ihn zu behalten.",
    removeStored: "Gespeicherten Wert entfernen",
    moveUp: (name: string) => `${name} nach oben`,
    moveDown: (name: string) => `${name} nach unten`,
    orderHint: "In dieser Reihenfolge gefragt. Hake an, was du nutzen willst.",
    choicesFailed: "palaia konnte die Auswahl nicht laden.",
  },
  es: {
    tryAgain: "Volver a intentarlo",
    details: "Detalles",
    loading: "Cargando…",
    nothingToSetUp: "No hay nada que configurar. Está listo para instalar.",
    chooseOne: "Elige una opción…",
    secretSaved: "Se guarda en palaia y no se vuelve a mostrar.",
    pathHint: "Una carpeta del servidor donde se ejecuta palaia, compartida con el complemento.",
    storedSecretHint:
      "Hay un valor guardado. Escribe uno nuevo para sustituirlo o deja el campo vacío para conservarlo.",
    removeStored: "Eliminar el valor guardado",
    moveUp: (name: string) => `Subir ${name}`,
    moveDown: (name: string) => `Bajar ${name}`,
    orderHint: "Se consultan en este orden. Marca los que quieras usar.",
    choicesFailed: "palaia no pudo cargar las opciones.",
  },
  fr: {
    tryAgain: "Réessayer",
    details: "Détails",
    loading: "Chargement…",
    nothingToSetUp: "Rien à configurer. C'est prêt à être installé.",
    chooseOne: "Choisis une option…",
    secretSaved: "Enregistré dans palaia et jamais réaffiché.",
    pathHint: "Un dossier du serveur sur lequel palaia tourne, partagé avec le module.",
    storedSecretHint:
      "Une valeur est enregistrée. Saisis-en une nouvelle pour la remplacer, ou laisse le champ vide pour la garder.",
    removeStored: "Supprimer la valeur enregistrée",
    moveUp: (name: string) => `Monter ${name}`,
    moveDown: (name: string) => `Descendre ${name}`,
    orderHint: "Interrogés dans cet ordre. Coche ceux que tu veux utiliser.",
    choicesFailed: "palaia n'a pas pu charger les choix.",
  },
  it: {
    tryAgain: "Riprova",
    details: "Dettagli",
    loading: "Caricamento…",
    nothingToSetUp: "Niente da configurare. È pronto per l'installazione.",
    chooseOne: "Scegli un'opzione…",
    secretSaved: "Salvato in palaia e non mostrato più.",
    pathHint: "Una cartella del server su cui gira palaia, condivisa con il componente aggiuntivo.",
    storedSecretHint:
      "Un valore è salvato. Scrivine uno nuovo per sostituirlo, o lascia il campo vuoto per mantenerlo.",
    removeStored: "Rimuovi il valore salvato",
    moveUp: (name: string) => `Sposta ${name} in alto`,
    moveDown: (name: string) => `Sposta ${name} in basso`,
    orderHint: "Interrogati in quest'ordine. Spunta quelli che vuoi usare.",
    choicesFailed: "palaia non è riuscita a caricare le scelte.",
  },
});
