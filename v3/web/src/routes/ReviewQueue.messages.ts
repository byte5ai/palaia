/**
 * Memories › Needs review (`ReviewQueue.tsx`) — see `lib/i18n.ts`.
 */
import { defineMessages } from "../lib/i18n";

export const reviewQueueMessages = defineMessages("reviewQueue", {
  en: {
    approved: (title: string) => `Approved: ${title}. palaia applies it now.`,
    rejected: (title: string) => `Rejected: ${title}. Nothing changes.`,
    loadErrorTitle: "Couldn't load what needs review",
    loadErrorText: "palaia didn't answer with the curator's proposals.",
    loading: "Looking for proposals…",
    emptyTitle: "Nothing to review",
    emptyText:
      "palaia asks you here before it merges, renames or archives a note. New notes are filed without asking.",
    waiting: (n: number) =>
      `${n} ${n === 1 ? "proposal" : "proposals"} waiting. Nothing changes until you decide.`,
    proposed: (date: string) => `· proposed ${date}`,
    needsReview: "Needs review",
    details: "Details",
    noDetails: "No details were attached to this proposal.",
    approve: "Approve",
    reject: "Reject",
  },
  de: {
    approved: (title: string) => `Genehmigt: ${title}. palaia setzt es jetzt um.`,
    rejected: (title: string) => `Abgelehnt: ${title}. Es ändert sich nichts.`,
    loadErrorTitle: "Zu prüfende Vorschläge konnten nicht geladen werden",
    loadErrorText: "palaia hat nicht mit den Vorschlägen des Kurators geantwortet.",
    loading: "Suche nach Vorschlägen …",
    emptyTitle: "Nichts zu prüfen",
    emptyText:
      "palaia fragt dich hier, bevor es eine Notiz zusammenführt, umbenennt oder archiviert. Neue Notizen legt es ohne Rückfrage ab.",
    waiting: (n: number) =>
      `${n} ${n === 1 ? "Vorschlag wartet" : "Vorschläge warten"}. Es ändert sich nichts, bis du entscheidest.`,
    proposed: (date: string) => `· vorgeschlagen am ${date}`,
    needsReview: "Zu prüfen",
    details: "Details",
    noDetails: "Zu diesem Vorschlag gibt es keine Details.",
    approve: "Genehmigen",
    reject: "Ablehnen",
  },
  es: {
    approved: (title: string) => `Aprobada: ${title}. palaia la aplica ahora.`,
    rejected: (title: string) => `Rechazada: ${title}. No cambia nada.`,
    loadErrorTitle: "No se pudo cargar lo que hay que revisar",
    loadErrorText: "palaia no respondió con las propuestas del curador.",
    loading: "Buscando propuestas…",
    emptyTitle: "Nada que revisar",
    emptyText:
      "palaia te pregunta aquí antes de fusionar, renombrar o archivar una nota. Las notas nuevas se guardan sin preguntar.",
    waiting: (n: number) =>
      `${n} ${n === 1 ? "propuesta esperando" : "propuestas esperando"}. No cambia nada hasta que decidas.`,
    proposed: (date: string) => `· propuesta el ${date}`,
    needsReview: "Por revisar",
    details: "Detalles",
    noDetails: "Esta propuesta no trae detalles.",
    approve: "Aprobar",
    reject: "Rechazar",
  },
  fr: {
    approved: (title: string) => `Approuvée : ${title}. palaia l'applique maintenant.`,
    rejected: (title: string) => `Rejetée : ${title}. Rien ne change.`,
    loadErrorTitle: "Impossible de charger ce qui est à vérifier",
    loadErrorText: "palaia n'a pas répondu avec les propositions du curateur.",
    loading: "Recherche de propositions…",
    emptyTitle: "Rien à vérifier",
    emptyText:
      "palaia te demande ici avant de fusionner, renommer ou archiver une note. Les nouvelles notes sont rangées sans demander.",
    waiting: (n: number) =>
      `${n} ${n <= 1 ? "proposition en attente" : "propositions en attente"}. Rien ne change tant que tu n'as pas décidé.`,
    proposed: (date: string) => `· proposée le ${date}`,
    needsReview: "À vérifier",
    details: "Détails",
    noDetails: "Aucun détail n'accompagne cette proposition.",
    approve: "Approuver",
    reject: "Rejeter",
  },
  it: {
    approved: (title: string) => `Approvata: ${title}. palaia la applica ora.`,
    rejected: (title: string) => `Rifiutata: ${title}. Non cambia nulla.`,
    loadErrorTitle: "Impossibile caricare ciò che va controllato",
    loadErrorText: "palaia non ha risposto con le proposte del curatore.",
    loading: "Cerco proposte…",
    emptyTitle: "Niente da controllare",
    emptyText:
      "palaia te lo chiede qui prima di unire, rinominare o archiviare una nota. Le nuove note vengono archiviate senza chiedere.",
    waiting: (n: number) =>
      `${n} ${n === 1 ? "proposta in attesa" : "proposte in attesa"}. Non cambia nulla finché non decidi.`,
    proposed: (date: string) => `· proposta il ${date}`,
    needsReview: "Da controllare",
    details: "Dettagli",
    noDetails: "Questa proposta non ha dettagli.",
    approve: "Approva",
    reject: "Rifiuta",
  },
});
