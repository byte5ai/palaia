/**
 * Temporary memories (`TemporaryMemory.tsx`) — see `lib/i18n.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const temporaryMemoryMessages = defineMessages("temporaryMemory", {
  en: {
    created: (key: string) => `Created the temporary memory ${key}.`,
    newTitle: "New temporary memory",
    newDescription:
      "A separate memory for one task. When you're done, copy the notes you want to keep and close it.",
    cancel: "Cancel",
    creating: "Creating…",
    create: "Create temporary memory",
    nameLabel: "Name",
    namePlaceholder: "trip-lisbon",
    nameHint: "Lowercase letters, numbers and dashes, e.g. trip-lisbon.",
    nameError: "Use lowercase letters, numbers and dashes, starting with a letter or number.",
    purposeLabel: "What it's for",
    purposePlaceholder: "Research for the Lisbon trip",
    purposeHint: "AI apps use this to choose the right memory.",
    daysLabel: "Due in days",
    daysHint: "palaia only marks it as overdue; nothing closes by itself.",

    copied: (n: number, target: string) =>
      `Copied ${n} ${n === 1 ? "note" : "notes"} into ${target}.`,
    noTargets: "There is no everyday memory to copy notes into yet. Create one first.",
    copyInto: "Copy into",
    noNotes: "This memory has no notes yet.",
    keepHint:
      "Notes keep their titles, tags and links. If one already exists there, nothing is copied and palaia tells you which.",
    copying: "Copying…",
    copyButton: (n: number, target: string) =>
      `Copy ${n} ${n === 1 ? "note" : "notes"} into ${target}`,

    closed: (key: string) => `Closed ${key}. Its folder is in palaia's archive.`,
    closeText: (key: string) => (
      <>
        Closing takes <b>{key}</b> away from every AI app and moves its folder to palaia&rsquo;s
        archive. Nothing is deleted. Keep the notes you need first.
      </>
    ),
    typeToConfirm: (key: string) => `Type ${key} to confirm`,
    closing: "Closing…",
    closeButton: (key: string) => `Close ${key}`,

    overdueTitle: "This temporary memory is overdue",
    temporaryTitle: "This is a temporary memory",
    wasDue: (date: string) => `It was due on ${date}.`,
    isDue: (date: string) => `It is due on ${date}.`,
    noDueDate: "It has no due date.",
    keepThenClose: "Keep the notes you need, then close it.",
    keepNotes: "Keep notes…",
    close: "Close…",
  },
  de: {
    created: (key: string) => `Das temporäre Gedächtnis ${key} wurde angelegt.`,
    newTitle: "Neues temporäres Gedächtnis",
    newDescription:
      "Ein eigenes Gedächtnis für eine einzelne Aufgabe. Wenn du fertig bist, kopierst du die Notizen, die du behalten willst, und schließt es.",
    cancel: "Abbrechen",
    creating: "Wird angelegt …",
    create: "Temporäres Gedächtnis anlegen",
    nameLabel: "Name",
    namePlaceholder: "trip-lisbon",
    nameHint: "Kleinbuchstaben, Ziffern und Bindestriche, z. B. trip-lisbon.",
    nameError:
      "Nimm Kleinbuchstaben, Ziffern und Bindestriche; am Anfang steht ein Buchstabe oder eine Ziffer.",
    purposeLabel: "Wofür es ist",
    purposePlaceholder: "Recherche für die Lissabon-Reise",
    purposeHint: "KI-Apps wählen damit das passende Gedächtnis.",
    daysLabel: "Fällig in Tagen",
    daysHint: "palaia markiert es nur als überfällig; nichts schließt sich von selbst.",

    copied: (n: number, target: string) =>
      `${n} ${n === 1 ? "Notiz" : "Notizen"} nach ${target} kopiert.`,
    noTargets:
      "Es gibt noch kein Alltags-Gedächtnis, in das du Notizen kopieren könntest. Leg zuerst eins an.",
    copyInto: "Kopieren nach",
    noNotes: "In diesem Gedächtnis gibt es noch keine Notizen.",
    keepHint:
      "Notizen behalten ihre Titel, Tags und Links. Gibt es dort schon eine davon, wird nichts kopiert und palaia sagt dir, welche.",
    copying: "Wird kopiert …",
    copyButton: (n: number, target: string) =>
      `${n} ${n === 1 ? "Notiz" : "Notizen"} nach ${target} kopieren`,

    closed: (key: string) => `${key} geschlossen. Der Ordner liegt im Archiv von palaia.`,
    closeText: (key: string) => (
      <>
        Beim Schließen nimmt palaia <b>{key}</b> allen KI-Apps weg und verschiebt den Ordner ins
        Archiv von palaia. Nichts wird gelöscht. Behalte vorher die Notizen, die du brauchst.
      </>
    ),
    typeToConfirm: (key: string) => `Gib ${key} zur Bestätigung ein`,
    closing: "Wird geschlossen …",
    closeButton: (key: string) => `${key} schließen`,

    overdueTitle: "Dieses temporäre Gedächtnis ist überfällig",
    temporaryTitle: "Das ist ein temporäres Gedächtnis",
    wasDue: (date: string) => `Es war am ${date} fällig.`,
    isDue: (date: string) => `Es ist am ${date} fällig.`,
    noDueDate: "Es hat kein Fälligkeitsdatum.",
    keepThenClose: "Behalte die Notizen, die du brauchst, und schließe es dann.",
    keepNotes: "Notizen behalten …",
    close: "Schließen …",
  },
  es: {
    created: (key: string) => `Se creó la memoria temporal ${key}.`,
    newTitle: "Nueva memoria temporal",
    newDescription:
      "Una memoria aparte para una sola tarea. Cuando termines, copia las notas que quieras conservar y ciérrala.",
    cancel: "Cancelar",
    creating: "Creando…",
    create: "Crear memoria temporal",
    nameLabel: "Nombre",
    namePlaceholder: "trip-lisbon",
    nameHint: "Letras minúsculas, números y guiones, p. ej. trip-lisbon.",
    nameError: "Usa letras minúsculas, números y guiones, empezando por una letra o un número.",
    purposeLabel: "Para qué sirve",
    purposePlaceholder: "Investigación para el viaje a Lisboa",
    purposeHint: "Las apps de IA lo usan para elegir la memoria adecuada.",
    daysLabel: "Vence en días",
    daysHint: "palaia solo la marca como vencida; nada se cierra solo.",

    copied: (n: number, target: string) =>
      `${n} ${n === 1 ? "nota copiada" : "notas copiadas"} a ${target}.`,
    noTargets: "Aún no hay ninguna memoria de uso diario a la que copiar notas. Crea una primero.",
    copyInto: "Copiar a",
    noNotes: "Esta memoria aún no tiene notas.",
    keepHint:
      "Las notas conservan sus títulos, etiquetas y enlaces. Si alguna ya existe allí, no se copia nada y palaia te dice cuál.",
    copying: "Copiando…",
    copyButton: (n: number, target: string) =>
      `Copiar ${n} ${n === 1 ? "nota" : "notas"} a ${target}`,

    closed: (key: string) => `${key} cerrada. Su carpeta está en el archivo de palaia.`,
    closeText: (key: string) => (
      <>
        Al cerrar, <b>{key}</b> deja de estar disponible para todas las apps de IA y su carpeta pasa
        al archivo de palaia. No se borra nada. Antes, conserva las notas que necesites.
      </>
    ),
    typeToConfirm: (key: string) => `Escribe ${key} para confirmar`,
    closing: "Cerrando…",
    closeButton: (key: string) => `Cerrar ${key}`,

    overdueTitle: "Esta memoria temporal está vencida",
    temporaryTitle: "Esta es una memoria temporal",
    wasDue: (date: string) => `Vencía el ${date}.`,
    isDue: (date: string) => `Vence el ${date}.`,
    noDueDate: "No tiene fecha de vencimiento.",
    keepThenClose: "Conserva las notas que necesites y luego ciérrala.",
    keepNotes: "Conservar notas…",
    close: "Cerrar…",
  },
  fr: {
    created: (key: string) => `La mémoire temporaire ${key} a été créée.`,
    newTitle: "Nouvelle mémoire temporaire",
    newDescription:
      "Une mémoire à part pour une seule tâche. Quand tu as fini, copie les notes à garder et ferme-la.",
    cancel: "Annuler",
    creating: "Création…",
    create: "Créer la mémoire temporaire",
    nameLabel: "Nom",
    namePlaceholder: "trip-lisbon",
    nameHint: "Lettres minuscules, chiffres et tirets, p. ex. trip-lisbon.",
    nameError:
      "Utilise des lettres minuscules, des chiffres et des tirets, en commençant par une lettre ou un chiffre.",
    purposeLabel: "À quoi elle sert",
    purposePlaceholder: "Recherches pour le voyage à Lisbonne",
    purposeHint: "Les apps d'IA s'en servent pour choisir la bonne mémoire.",
    daysLabel: "Échéance en jours",
    daysHint: "palaia la marque seulement comme en retard ; rien ne se ferme tout seul.",

    copied: (n: number, target: string) =>
      `${n} ${n <= 1 ? "note copiée" : "notes copiées"} dans ${target}.`,
    noTargets: "Il n'y a pas encore de mémoire courante où copier des notes. Crées-en une d'abord.",
    copyInto: "Copier dans",
    noNotes: "Cette mémoire ne contient pas encore de notes.",
    keepHint:
      "Les notes gardent leurs titres, tags et liens. Si l'une existe déjà là-bas, rien n'est copié et palaia te dit laquelle.",
    copying: "Copie…",
    copyButton: (n: number, target: string) =>
      `Copier ${n} ${n <= 1 ? "note" : "notes"} dans ${target}`,

    closed: (key: string) => `${key} fermée. Son dossier est dans l'archive de palaia.`,
    closeText: (key: string) => (
      <>
        En fermant, tu retires <b>{key}</b> de toutes les apps d'IA et son dossier passe dans
        l'archive de palaia. Rien n'est supprimé. Garde d'abord les notes dont tu as besoin.
      </>
    ),
    typeToConfirm: (key: string) => `Saisis ${key} pour confirmer`,
    closing: "Fermeture…",
    closeButton: (key: string) => `Fermer ${key}`,

    overdueTitle: "Cette mémoire temporaire est en retard",
    temporaryTitle: "Ceci est une mémoire temporaire",
    wasDue: (date: string) => `Elle était due le ${date}.`,
    isDue: (date: string) => `Elle est due le ${date}.`,
    noDueDate: "Elle n'a pas d'échéance.",
    keepThenClose: "Garde les notes dont tu as besoin, puis ferme-la.",
    keepNotes: "Garder des notes…",
    close: "Fermer…",
  },
  it: {
    created: (key: string) => `Memoria temporanea ${key} creata.`,
    newTitle: "Nuova memoria temporanea",
    newDescription:
      "Una memoria a parte per una sola attività. Quando hai finito, copia le note da tenere e chiudila.",
    cancel: "Annulla",
    creating: "Creazione…",
    create: "Crea memoria temporanea",
    nameLabel: "Nome",
    namePlaceholder: "trip-lisbon",
    nameHint: "Lettere minuscole, numeri e trattini, ad es. trip-lisbon.",
    nameError: "Usa lettere minuscole, numeri e trattini, iniziando con una lettera o un numero.",
    purposeLabel: "A cosa serve",
    purposePlaceholder: "Ricerche per il viaggio a Lisbona",
    purposeHint: "Le app di AI lo usano per scegliere la memoria giusta.",
    daysLabel: "Scade tra (giorni)",
    daysHint: "palaia la segna solo come scaduta; niente si chiude da solo.",

    copied: (n: number, target: string) =>
      `${n} ${n === 1 ? "nota copiata" : "note copiate"} in ${target}.`,
    noTargets:
      "Non c'è ancora una memoria di uso quotidiano in cui copiare le note. Creane prima una.",
    copyInto: "Copia in",
    noNotes: "Questa memoria non ha ancora note.",
    keepHint:
      "Le note mantengono titoli, tag e link. Se una esiste già lì, non viene copiato nulla e palaia ti dice quale.",
    copying: "Copia in corso…",
    copyButton: (n: number, target: string) =>
      `Copia ${n} ${n === 1 ? "nota" : "note"} in ${target}`,

    closed: (key: string) => `${key} chiusa. La sua cartella è nell'archivio di palaia.`,
    closeText: (key: string) => (
      <>
        Chiudendo, <b>{key}</b> sparisce da tutte le app di AI e la sua cartella passa
        nell&rsquo;archivio di palaia. Non viene eliminato nulla. Prima tieni le note che ti
        servono.
      </>
    ),
    typeToConfirm: (key: string) => `Scrivi ${key} per confermare`,
    closing: "Chiusura…",
    closeButton: (key: string) => `Chiudi ${key}`,

    overdueTitle: "Questa memoria temporanea è scaduta",
    temporaryTitle: "Questa è una memoria temporanea",
    wasDue: (date: string) => `Scadeva il ${date}.`,
    isDue: (date: string) => `Scade il ${date}.`,
    noDueDate: "Non ha una data di scadenza.",
    keepThenClose: "Tieni le note che ti servono, poi chiudila.",
    keepNotes: "Tieni le note…",
    close: "Chiudi…",
  },
});
