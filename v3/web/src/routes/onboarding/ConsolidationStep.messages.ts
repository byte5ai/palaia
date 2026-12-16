import { defineMessages } from "../../lib/i18n";

export const consolidationStepMessages = defineMessages("consolidationStep", {
  en: {
    titleOne: (memory: string) => `Should palaia tidy up “${memory}”?`,
    titleMany: "Should palaia tidy up your memories?",
    description:
      "Choose whether and when palaia tidies up. Nothing changes in your notes until you've answered. “Don't tidy up” is an answer, too.",
    memoryHeading: (memory: string) => `Memory “${memory}”`,
    modelLine: (label: string) => `Judged by: ${label}`,
    noModelTitle: "No model is chosen yet",
    noModelText:
      "Nothing is tidied up until you choose a model in Settings › Model. Your answer is saved anyway.",
    save: "Save and continue",
    loadFailed: "Couldn't load the tidy-up settings",
    tryAgain: "Try again",
    loading: "Loading…",
    answeredTitle: "Tidying up is answered",
    answeredText: "You can change it any time under Memories › Consolidation.",
    continue: "Continue",
    finishRefused: "Setup can't be finished yet",
  },
  de: {
    titleOne: (memory: string) => `Soll palaia „${memory}“ aufräumen?`,
    titleMany: "Soll palaia deine Gedächtnisse aufräumen?",
    description:
      "Entscheide, ob und wann palaia aufräumt. An deinen Notizen ändert sich nichts, bevor du geantwortet hast. „Nicht aufräumen“ ist auch eine Antwort.",
    memoryHeading: (memory: string) => `Gedächtnis „${memory}“`,
    modelLine: (label: string) => `Beurteilt von: ${label}`,
    noModelTitle: "Noch kein Modell gewählt",
    noModelText:
      "Es wird nichts aufgeräumt, bis du unter Einstellungen › Modell ein Modell wählst. Deine Antwort wird trotzdem gespeichert.",
    save: "Speichern und weiter",
    loadFailed: "Die Aufräum-Einstellungen konnten nicht geladen werden",
    tryAgain: "Nochmal versuchen",
    loading: "Wird geladen …",
    answeredTitle: "Aufräumen ist beantwortet",
    answeredText:
      "Du kannst das jederzeit unter Memories › Consolidation ändern.",
    continue: "Weiter",
    finishRefused: "Die Einrichtung kann noch nicht abgeschlossen werden",
  },
  es: {
    titleOne: (memory: string) => `¿Debe palaia ordenar «${memory}»?`,
    titleMany: "¿Debe palaia ordenar tus memorias?",
    description:
      "Elige si palaia ordena y cuándo. No cambia nada en tus notas hasta que respondas. «No ordenar» también es una respuesta.",
    memoryHeading: (memory: string) => `Memoria «${memory}»`,
    modelLine: (label: string) => `Lo juzga: ${label}`,
    noModelTitle: "Todavía no has elegido ningún modelo",
    noModelText:
      "No se ordena nada hasta que elijas un modelo en Ajustes › Modelo. Tu respuesta se guarda igualmente.",
    save: "Guardar y continuar",
    loadFailed: "No se pudieron cargar los ajustes de orden",
    tryAgain: "Intentar de nuevo",
    loading: "Cargando…",
    answeredTitle: "El orden está respondido",
    answeredText:
      "Puedes cambiarlo cuando quieras en Memorias › Consolidación.",
    continue: "Continuar",
    finishRefused: "La configuración todavía no se puede terminar",
  },
  fr: {
    titleOne: (memory: string) => `palaia doit-elle ranger « ${memory} » ?`,
    titleMany: "palaia doit-elle ranger tes mémoires ?",
    description:
      "Choisis si palaia range, et quand. Rien ne change dans tes notes tant que tu n'as pas répondu. « Ne pas ranger » est aussi une réponse.",
    memoryHeading: (memory: string) => `Mémoire « ${memory} »`,
    modelLine: (label: string) => `Jugé par : ${label}`,
    noModelTitle: "Aucun modèle n'est encore choisi",
    noModelText:
      "Rien n'est rangé tant que tu n'as pas choisi un modèle sous Réglages › Modèle. Ta réponse est quand même enregistrée.",
    save: "Enregistrer et continuer",
    loadFailed: "Impossible de charger les réglages de rangement",
    tryAgain: "Réessayer",
    loading: "Chargement…",
    answeredTitle: "Le rangement a une réponse",
    answeredText:
      "Tu peux le changer à tout moment sous Mémoires › Consolidation.",
    continue: "Continuer",
    finishRefused: "La configuration ne peut pas encore être terminée",
  },
  it: {
    titleOne: (memory: string) => `palaia deve riordinare «${memory}»?`,
    titleMany: "palaia deve riordinare le tue memorie?",
    description:
      "Scegli se palaia riordina e quando. Nelle tue note non cambia nulla finché non hai risposto. «Non riordinare» è una risposta anche questa.",
    memoryHeading: (memory: string) => `Memoria «${memory}»`,
    modelLine: (label: string) => `Giudicato da: ${label}`,
    noModelTitle: "Non hai ancora scelto un modello",
    noModelText:
      "Non si riordina nulla finché non scegli un modello in Impostazioni › Modello. La tua risposta viene salvata comunque.",
    save: "Salva e continua",
    loadFailed: "Impossibile caricare le impostazioni di riordino",
    tryAgain: "Riprova",
    loading: "Caricamento…",
    answeredTitle: "Il riordino ha una risposta",
    answeredText: "Puoi cambiarlo quando vuoi in Memorie › Consolidamento.",
    continue: "Continua",
    finishRefused: "La configurazione non può ancora essere completata",
  },
});
