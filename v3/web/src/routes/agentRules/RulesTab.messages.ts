/**
 * Agent rules › Rules (SPEC-710): the list by level, the rule editor, the
 * import from pasted text, the briefing preview and the settings. See
 * `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

export const rulesTabMessages = defineMessages("agentRulesRules", {
  en: {
    addRule: "Add rule",
    importText: "Import from text",
    intro: "Four levels, from general to specific. Where two rules disagree, the more specific one wins.",
    filterApp: "Show rules for",
    filterAnyApp: "Any app",
    filterProject: "In project",
    filterAnyProject: "Any project",
    filterNoProject: "Outside any project",
    emptyTitle: "No agent rules yet",
    emptyBody:
      "Add a rule, or import the rules you already keep in a file such as CLAUDE.md or AGENTS.md.",
    levelEmpty: "No rule on this level.",
    levelFiltered: "No rule on this level matches the filter.",
    ruleOn: "On",
    ruleOff: "Off",
    situational: (when: string, recall: string | null) =>
      recall ? `In a situation: ${when}. Look up “${recall}” in palaia.` : `In a situation: ${when}.`,
    scopeApps: (names: string) => `Only for ${names}`,
    scopeProject: (name: string) => `In ${name}`,
    replaces: (texts: string) => `Replaces: ${texts}`,
    dueForReview: "Due for review",
    reviewBy: (date: string) => `Review on ${date}`,
    why: (reason: string) => `Why: ${reason}`,
    remove: "Remove",
    removeTitle: "Remove this rule?",
    removeBody:
      "AI apps stop getting it from their next session on. You can bring it back from its history under Removed rules.",
    removeConfirm: "Remove rule",
    removed: "Rule removed.",
    removedTitle: (n: number) => `Removed rules (${n})`,
    // The editor.
    dialogNew: "Add an agent rule",
    dialogEdit: "Change this rule",
    dialogDescription:
      "Write it the way you would tell a colleague: one instruction, a sentence or a short paragraph.",
    text: "Rule",
    textHint: "At most 1,000 characters.",
    textRequired: "Write the rule first.",
    kind: "When it applies",
    kindAlways: "Always",
    kindSituational: "In a situation",
    kindAlwaysHint: "It is part of every briefing it applies to.",
    kindSituationalHint:
      "The briefing carries one line: when it matters and what to look up in palaia. The details stay in a memory.",
    when: "When",
    whenHint: "The moment it is about, for example “before a release”.",
    whenRequired: "A rule for a situation needs a “when”: the moment it is about.",
    recall: "What to look up in palaia",
    recallHint: "What the AI app should search your memories for, for example “release checklist”.",
    appsHint: "Leave all unticked for every app.",
    overrides: "Replaces more general rules",
    overridesHint: "Where this rule applies, the rules you tick are left out.",
    overridesNone: "There is no more general rule this one could replace.",
    reason: "Why this rule",
    reasonHint: "Only shown here, never sent to an AI app.",
    reviewDate: "Review on",
    reviewHint: "From this day on, palaia marks the rule “Due for review”.",
    enabled: "Rule is on",
    enabledHint: "A rule that is off stays here, but no AI app gets it.",
    saveNew: "Add rule",
    saveEdit: "Save rule",
    // Import.
    importTitle: "Import rules from text",
    importDescription:
      "Paste a list, for example from a CLAUDE.md or AGENTS.md file. Each bullet or paragraph becomes one rule.",
    importLabel: "Text",
    importRequired: "Paste the text first.",
    importPreview: "Show the rules",
    importFound: (n: number) =>
      n === 1 ? "palaia found 1 rule in the text:" : `palaia found ${n} rules in the text:`,
    importApply: (n: number) => (n === 1 ? "Add 1 rule" : `Add ${n} rules`),
    importDone: (n: number) => (n === 1 ? "1 rule added." : `${n} rules added.`),
    // Preview and settings.
    previewTitle: "Preview",
    previewDescription: "What a session of this app gets when it starts.",
    previewEmpty: "No rule applies here, so this app gets no briefing.",
    meter: (chars: number, limit: number) => `${chars} of ${limit} characters`,
    meterOk: "Within the limit",
    meterNear: "Close to the limit",
    meterOver: "Over the limit",
    leftOut: (n: number) =>
      n === 1
        ? "1 rule didn't fit and was left out."
        : `${n} rules didn't fit and were left out.`,
    settingsTitle: "Settings",
    limitLabel: "Longest briefing, in characters",
    limitHint: (min: number, max: number) =>
      `Between ${min} and ${max}. A change that would make any briefing longer is refused.`,
    limitSave: "Save limit",
    limitSaved: "Limit saved.",
    longest: (chars: number, app: string, project: string | null) =>
      project
        ? `The longest briefing now: ${chars} characters (${app} in ${project}).`
        : `The longest briefing now: ${chars} characters (${app}).`,
    digest: "Send the rules for every app when an AI app connects",
    digestHint:
      "Apps that read no files on your computer then get the rules for every app as a short list, up to 1,200 characters.",
  },
  de: {
    addRule: "Regel hinzufügen",
    importText: "Aus Text importieren",
    intro:
      "Vier Ebenen, von allgemein bis speziell. Wenn sich zwei Regeln widersprechen, gilt die speziellere.",
    filterApp: "Regeln zeigen für",
    filterAnyApp: "Jede App",
    filterProject: "Im Projekt",
    filterAnyProject: "Jedes Projekt",
    filterNoProject: "Außerhalb jedes Projekts",
    emptyTitle: "Noch keine Agent-Regeln",
    emptyBody:
      "Füge eine Regel hinzu oder importiere die Regeln, die du schon in einer Datei wie CLAUDE.md oder AGENTS.md pflegst.",
    levelEmpty: "Keine Regel auf dieser Ebene.",
    levelFiltered: "Keine Regel auf dieser Ebene passt zum Filter.",
    ruleOn: "An",
    ruleOff: "Aus",
    situational: (when: string, recall: string | null) =>
      recall
        ? `In einer Situation: ${when}. In palaia nachschlagen: „${recall}“.`
        : `In einer Situation: ${when}.`,
    scopeApps: (names: string) => `Nur für ${names}`,
    scopeProject: (name: string) => `In ${name}`,
    replaces: (texts: string) => `Ersetzt: ${texts}`,
    dueForReview: "Prüfung fällig",
    reviewBy: (date: string) => `Prüfen am ${date}`,
    why: (reason: string) => `Warum: ${reason}`,
    remove: "Entfernen",
    removeTitle: "Diese Regel entfernen?",
    removeBody:
      "KI-Apps bekommen sie ab ihrer nächsten Sitzung nicht mehr. Du kannst sie unter Entfernte Regeln aus ihrem Verlauf zurückholen.",
    removeConfirm: "Regel entfernen",
    removed: "Regel entfernt.",
    removedTitle: (n: number) => `Entfernte Regeln (${n})`,
    dialogNew: "Agent-Regel hinzufügen",
    dialogEdit: "Diese Regel ändern",
    dialogDescription:
      "Schreib sie so, wie du es einer Kollegin oder einem Kollegen sagen würdest: eine Anweisung, ein Satz oder ein kurzer Absatz.",
    text: "Regel",
    textHint: "Höchstens 1.000 Zeichen.",
    textRequired: "Schreib zuerst die Regel.",
    kind: "Wann sie gilt",
    kindAlways: "Immer",
    kindSituational: "In einer Situation",
    kindAlwaysHint: "Sie steht in jedem Briefing, für das sie gilt.",
    kindSituationalHint:
      "Das Briefing enthält eine Zeile: wann es darauf ankommt und was in palaia nachzuschlagen ist. Die Einzelheiten bleiben in einem Gedächtnis.",
    when: "Wann",
    whenHint: "Der Moment, um den es geht, zum Beispiel „vor einem Release“.",
    whenRequired: "Eine Regel für eine Situation braucht ein „Wann“: den Moment, um den es geht.",
    recall: "Was in palaia nachschlagen",
    recallHint: "Wonach die KI-App in deinen Gedächtnissen suchen soll, zum Beispiel „Release-Checkliste“.",
    appsHint: "Lass alle frei für jede App.",
    overrides: "Ersetzt allgemeinere Regeln",
    overridesHint: "Wo diese Regel gilt, fallen die angehakten Regeln weg.",
    overridesNone: "Es gibt keine allgemeinere Regel, die diese ersetzen könnte.",
    reason: "Warum diese Regel",
    reasonHint: "Nur hier zu sehen, wird nie an eine KI-App geschickt.",
    reviewDate: "Prüfen am",
    reviewHint: "Ab diesem Tag markiert palaia die Regel mit „Prüfung fällig“.",
    enabled: "Regel ist an",
    enabledHint: "Eine ausgeschaltete Regel bleibt hier, aber keine KI-App bekommt sie.",
    saveNew: "Regel hinzufügen",
    saveEdit: "Regel speichern",
    importTitle: "Regeln aus Text importieren",
    importDescription:
      "Füge eine Liste ein, zum Beispiel aus einer CLAUDE.md oder AGENTS.md. Jeder Aufzählungspunkt oder Absatz wird zu einer Regel.",
    importLabel: "Text",
    importRequired: "Füge zuerst den Text ein.",
    importPreview: "Regeln zeigen",
    importFound: (n: number) =>
      n === 1 ? "palaia hat 1 Regel im Text gefunden:" : `palaia hat ${n} Regeln im Text gefunden:`,
    importApply: (n: number) => (n === 1 ? "1 Regel hinzufügen" : `${n} Regeln hinzufügen`),
    importDone: (n: number) => (n === 1 ? "1 Regel hinzugefügt." : `${n} Regeln hinzugefügt.`),
    previewTitle: "Vorschau",
    previewDescription: "Was eine Sitzung dieser App zum Start bekommt.",
    previewEmpty: "Hier gilt keine Regel, also bekommt diese App kein Briefing.",
    meter: (chars: number, limit: number) => `${chars} von ${limit} Zeichen`,
    meterOk: "Im Limit",
    meterNear: "Nah am Limit",
    meterOver: "Über dem Limit",
    leftOut: (n: number) =>
      n === 1
        ? "1 Regel hat nicht mehr gepasst und wurde weggelassen."
        : `${n} Regeln haben nicht mehr gepasst und wurden weggelassen.`,
    settingsTitle: "Einstellungen",
    limitLabel: "Längstes Briefing, in Zeichen",
    limitHint: (min: number, max: number) =>
      `Zwischen ${min} und ${max}. Eine Änderung, die ein Briefing länger machen würde, wird abgelehnt.`,
    limitSave: "Limit speichern",
    limitSaved: "Limit gespeichert.",
    longest: (chars: number, app: string, project: string | null) =>
      project
        ? `Das längste Briefing jetzt: ${chars} Zeichen (${app} in ${project}).`
        : `Das längste Briefing jetzt: ${chars} Zeichen (${app}).`,
    digest: "Die Regeln für jede App senden, wenn sich eine KI-App verbindet",
    digestHint:
      "Apps, die keine Dateien auf deinem Computer lesen, bekommen dann die Regeln für jede App als kurze Liste, bis zu 1.200 Zeichen.",
  },
  es: {
    addRule: "Añadir regla",
    importText: "Importar desde texto",
    intro: "Cuatro niveles, de general a específico. Si dos reglas se contradicen, gana la más específica.",
    filterApp: "Mostrar reglas para",
    filterAnyApp: "Cualquier app",
    filterProject: "En el proyecto",
    filterAnyProject: "Cualquier proyecto",
    filterNoProject: "Fuera de cualquier proyecto",
    emptyTitle: "Todavía no hay reglas de agentes",
    emptyBody:
      "Añade una regla o importa las reglas que ya tienes en un archivo como CLAUDE.md o AGENTS.md.",
    levelEmpty: "Ninguna regla en este nivel.",
    levelFiltered: "Ninguna regla de este nivel coincide con el filtro.",
    ruleOn: "Activada",
    ruleOff: "Desactivada",
    situational: (when: string, recall: string | null) =>
      recall
        ? `En una situación: ${when}. Busca «${recall}» en palaia.`
        : `En una situación: ${when}.`,
    scopeApps: (names: string) => `Solo para ${names}`,
    scopeProject: (name: string) => `En ${name}`,
    replaces: (texts: string) => `Sustituye a: ${texts}`,
    dueForReview: "Toca revisarla",
    reviewBy: (date: string) => `Revisar el ${date}`,
    why: (reason: string) => `Por qué: ${reason}`,
    remove: "Quitar",
    removeTitle: "¿Quitar esta regla?",
    removeBody:
      "Las apps de IA dejan de recibirla desde su próxima sesión. Puedes recuperarla desde su historial en Reglas quitadas.",
    removeConfirm: "Quitar regla",
    removed: "Regla quitada.",
    removedTitle: (n: number) => `Reglas quitadas (${n})`,
    dialogNew: "Añadir una regla de agentes",
    dialogEdit: "Cambiar esta regla",
    dialogDescription:
      "Escríbela como se la dirías a un compañero: una instrucción, una frase o un párrafo corto.",
    text: "Regla",
    textHint: "Como máximo 1.000 caracteres.",
    textRequired: "Escribe primero la regla.",
    kind: "Cuándo se aplica",
    kindAlways: "Siempre",
    kindSituational: "En una situación",
    kindAlwaysHint: "Forma parte de cada resumen al que se aplica.",
    kindSituationalHint:
      "El resumen lleva una línea: cuándo importa y qué buscar en palaia. Los detalles se quedan en una memoria.",
    when: "Cuándo",
    whenHint: "El momento del que trata, por ejemplo «antes de una versión».",
    whenRequired: "Una regla para una situación necesita un «cuándo»: el momento del que trata.",
    recall: "Qué buscar en palaia",
    recallHint: "Lo que la app de IA debe buscar en tus memorias, por ejemplo «lista de lanzamiento».",
    appsHint: "Deja todas sin marcar para todas las apps.",
    overrides: "Sustituye a reglas más generales",
    overridesHint: "Donde se aplica esta regla, se omiten las reglas que marques.",
    overridesNone: "No hay ninguna regla más general a la que esta pueda sustituir.",
    reason: "Por qué esta regla",
    reasonHint: "Solo se muestra aquí, nunca se envía a una app de IA.",
    reviewDate: "Revisar el",
    reviewHint: "A partir de ese día, palaia marca la regla con «Toca revisarla».",
    enabled: "La regla está activada",
    enabledHint: "Una regla desactivada se queda aquí, pero ninguna app de IA la recibe.",
    saveNew: "Añadir regla",
    saveEdit: "Guardar regla",
    importTitle: "Importar reglas desde texto",
    importDescription:
      "Pega una lista, por ejemplo de un archivo CLAUDE.md o AGENTS.md. Cada viñeta o párrafo se convierte en una regla.",
    importLabel: "Texto",
    importRequired: "Pega primero el texto.",
    importPreview: "Mostrar las reglas",
    importFound: (n: number) =>
      n === 1 ? "palaia encontró 1 regla en el texto:" : `palaia encontró ${n} reglas en el texto:`,
    importApply: (n: number) => (n === 1 ? "Añadir 1 regla" : `Añadir ${n} reglas`),
    importDone: (n: number) => (n === 1 ? "1 regla añadida." : `${n} reglas añadidas.`),
    previewTitle: "Vista previa",
    previewDescription: "Lo que recibe una sesión de esta app al empezar.",
    previewEmpty: "Aquí no se aplica ninguna regla, así que esta app no recibe ningún resumen.",
    meter: (chars: number, limit: number) => `${chars} de ${limit} caracteres`,
    meterOk: "Dentro del límite",
    meterNear: "Cerca del límite",
    meterOver: "Por encima del límite",
    leftOut: (n: number) =>
      n === 1 ? "1 regla no cabía y se omitió." : `${n} reglas no cabían y se omitieron.`,
    settingsTitle: "Ajustes",
    limitLabel: "Resumen más largo, en caracteres",
    limitHint: (min: number, max: number) =>
      `Entre ${min} y ${max}. Se rechaza un cambio que alargue cualquier resumen por encima.`,
    limitSave: "Guardar límite",
    limitSaved: "Límite guardado.",
    longest: (chars: number, app: string, project: string | null) =>
      project
        ? `El resumen más largo ahora: ${chars} caracteres (${app} en ${project}).`
        : `El resumen más largo ahora: ${chars} caracteres (${app}).`,
    digest: "Enviar las reglas para todas las apps cuando una app de IA se conecta",
    digestHint:
      "Las apps que no leen archivos en tu ordenador reciben entonces las reglas para todas las apps como una lista corta, de hasta 1.200 caracteres.",
  },
  fr: {
    addRule: "Ajouter une règle",
    importText: "Importer depuis un texte",
    intro: "Quatre niveaux, du général au particulier. Quand deux règles se contredisent, la plus précise l'emporte.",
    filterApp: "Afficher les règles pour",
    filterAnyApp: "N'importe quelle app",
    filterProject: "Dans le projet",
    filterAnyProject: "N'importe quel projet",
    filterNoProject: "Hors de tout projet",
    emptyTitle: "Pas encore de règles des agents",
    emptyBody:
      "Ajoute une règle, ou importe les règles que tu gardes déjà dans un fichier comme CLAUDE.md ou AGENTS.md.",
    levelEmpty: "Aucune règle à ce niveau.",
    levelFiltered: "Aucune règle de ce niveau ne correspond au filtre.",
    ruleOn: "Activée",
    ruleOff: "Désactivée",
    situational: (when: string, recall: string | null) =>
      recall
        ? `Dans une situation : ${when}. Cherche « ${recall} » dans palaia.`
        : `Dans une situation : ${when}.`,
    scopeApps: (names: string) => `Seulement pour ${names}`,
    scopeProject: (name: string) => `Dans ${name}`,
    replaces: (texts: string) => `Remplace : ${texts}`,
    dueForReview: "À revoir",
    reviewBy: (date: string) => `À revoir le ${date}`,
    why: (reason: string) => `Pourquoi : ${reason}`,
    remove: "Retirer",
    removeTitle: "Retirer cette règle ?",
    removeBody:
      "Les apps d'IA ne la reçoivent plus dès leur prochaine session. Tu peux la récupérer depuis son historique, sous Règles retirées.",
    removeConfirm: "Retirer la règle",
    removed: "Règle retirée.",
    removedTitle: (n: number) => `Règles retirées (${n})`,
    dialogNew: "Ajouter une règle des agents",
    dialogEdit: "Modifier cette règle",
    dialogDescription:
      "Écris-la comme tu le dirais à un collègue : une instruction, une phrase ou un court paragraphe.",
    text: "Règle",
    textHint: "1 000 caractères au plus.",
    textRequired: "Écris d'abord la règle.",
    kind: "Quand elle s'applique",
    kindAlways: "Toujours",
    kindSituational: "Dans une situation",
    kindAlwaysHint: "Elle fait partie de chaque briefing auquel elle s'applique.",
    kindSituationalHint:
      "Le briefing contient une ligne : quand elle compte et quoi chercher dans palaia. Les détails restent dans une mémoire.",
    when: "Quand",
    whenHint: "Le moment dont il s'agit, par exemple « avant une version ».",
    whenRequired: "Une règle pour une situation a besoin d'un « quand » : le moment dont il s'agit.",
    recall: "Quoi chercher dans palaia",
    recallHint: "Ce que l'app d'IA doit chercher dans tes mémoires, par exemple « liste de sortie ».",
    appsHint: "Ne coche rien pour toutes les apps.",
    overrides: "Remplace des règles plus générales",
    overridesHint: "Là où cette règle s'applique, les règles cochées sont omises.",
    overridesNone: "Aucune règle plus générale ne peut être remplacée par celle-ci.",
    reason: "Pourquoi cette règle",
    reasonHint: "Affiché seulement ici, jamais envoyé à une app d'IA.",
    reviewDate: "À revoir le",
    reviewHint: "À partir de ce jour, palaia marque la règle « À revoir ».",
    enabled: "La règle est activée",
    enabledHint: "Une règle désactivée reste ici, mais aucune app d'IA ne la reçoit.",
    saveNew: "Ajouter la règle",
    saveEdit: "Enregistrer la règle",
    importTitle: "Importer des règles depuis un texte",
    importDescription:
      "Colle une liste, par exemple d'un fichier CLAUDE.md ou AGENTS.md. Chaque puce ou paragraphe devient une règle.",
    importLabel: "Texte",
    importRequired: "Colle d'abord le texte.",
    importPreview: "Afficher les règles",
    importFound: (n: number) =>
      n === 1 ? "palaia a trouvé 1 règle dans le texte :" : `palaia a trouvé ${n} règles dans le texte :`,
    importApply: (n: number) => (n === 1 ? "Ajouter 1 règle" : `Ajouter ${n} règles`),
    importDone: (n: number) => (n === 1 ? "1 règle ajoutée." : `${n} règles ajoutées.`),
    previewTitle: "Aperçu",
    previewDescription: "Ce qu'une session de cette app reçoit à son début.",
    previewEmpty: "Aucune règle ne s'applique ici, donc cette app ne reçoit pas de briefing.",
    meter: (chars: number, limit: number) => `${chars} sur ${limit} caractères`,
    meterOk: "Dans la limite",
    meterNear: "Proche de la limite",
    meterOver: "Au-delà de la limite",
    leftOut: (n: number) =>
      n === 1
        ? "1 règle ne tenait plus et a été omise."
        : `${n} règles ne tenaient plus et ont été omises.`,
    settingsTitle: "Réglages",
    limitLabel: "Briefing le plus long, en caractères",
    limitHint: (min: number, max: number) =>
      `Entre ${min} et ${max}. Un changement qui rendrait un briefing plus long est refusé.`,
    limitSave: "Enregistrer la limite",
    limitSaved: "Limite enregistrée.",
    longest: (chars: number, app: string, project: string | null) =>
      project
        ? `Le briefing le plus long actuellement : ${chars} caractères (${app} dans ${project}).`
        : `Le briefing le plus long actuellement : ${chars} caractères (${app}).`,
    digest: "Envoyer les règles pour toutes les apps quand une app d'IA se connecte",
    digestHint:
      "Les apps qui ne lisent aucun fichier sur ton ordinateur reçoivent alors les règles pour toutes les apps sous forme de courte liste, jusqu'à 1 200 caractères.",
  },
  it: {
    addRule: "Aggiungi regola",
    importText: "Importa da testo",
    intro: "Quattro livelli, dal generale allo specifico. Se due regole si contraddicono, vince la più specifica.",
    filterApp: "Mostra le regole per",
    filterAnyApp: "Qualsiasi app",
    filterProject: "Nel progetto",
    filterAnyProject: "Qualsiasi progetto",
    filterNoProject: "Fuori da ogni progetto",
    emptyTitle: "Ancora nessuna regola degli agenti",
    emptyBody:
      "Aggiungi una regola, oppure importa le regole che tieni già in un file come CLAUDE.md o AGENTS.md.",
    levelEmpty: "Nessuna regola a questo livello.",
    levelFiltered: "Nessuna regola di questo livello corrisponde al filtro.",
    ruleOn: "Attiva",
    ruleOff: "Disattivata",
    situational: (when: string, recall: string | null) =>
      recall
        ? `In una situazione: ${when}. Cerca «${recall}» in palaia.`
        : `In una situazione: ${when}.`,
    scopeApps: (names: string) => `Solo per ${names}`,
    scopeProject: (name: string) => `In ${name}`,
    replaces: (texts: string) => `Sostituisce: ${texts}`,
    dueForReview: "Da rivedere",
    reviewBy: (date: string) => `Da rivedere il ${date}`,
    why: (reason: string) => `Perché: ${reason}`,
    remove: "Rimuovi",
    removeTitle: "Rimuovere questa regola?",
    removeBody:
      "Le app di AI smettono di riceverla dalla prossima sessione. Puoi recuperarla dalla sua cronologia in Regole rimosse.",
    removeConfirm: "Rimuovi la regola",
    removed: "Regola rimossa.",
    removedTitle: (n: number) => `Regole rimosse (${n})`,
    dialogNew: "Aggiungi una regola degli agenti",
    dialogEdit: "Modifica questa regola",
    dialogDescription:
      "Scrivila come la diresti a un collega: un'istruzione, una frase o un breve paragrafo.",
    text: "Regola",
    textHint: "Al massimo 1.000 caratteri.",
    textRequired: "Scrivi prima la regola.",
    kind: "Quando vale",
    kindAlways: "Sempre",
    kindSituational: "In una situazione",
    kindAlwaysHint: "Fa parte di ogni briefing a cui si applica.",
    kindSituationalHint:
      "Il briefing contiene una riga: quando conta e cosa cercare in palaia. I dettagli restano in una memoria.",
    when: "Quando",
    whenHint: "Il momento di cui si tratta, per esempio «prima di un rilascio».",
    whenRequired: "Una regola per una situazione ha bisogno di un «quando»: il momento di cui si tratta.",
    recall: "Cosa cercare in palaia",
    recallHint: "Cosa l'app di AI deve cercare nelle tue memorie, per esempio «checklist di rilascio».",
    appsHint: "Lascia tutto deselezionato per tutte le app.",
    overrides: "Sostituisce regole più generali",
    overridesHint: "Dove vale questa regola, le regole che spunti vengono tralasciate.",
    overridesNone: "Non c'è una regola più generale che questa possa sostituire.",
    reason: "Perché questa regola",
    reasonHint: "Mostrato solo qui, mai inviato a un'app di AI.",
    reviewDate: "Da rivedere il",
    reviewHint: "Da quel giorno palaia segna la regola come «Da rivedere».",
    enabled: "La regola è attiva",
    enabledHint: "Una regola disattivata resta qui, ma nessuna app di AI la riceve.",
    saveNew: "Aggiungi regola",
    saveEdit: "Salva la regola",
    importTitle: "Importa regole da un testo",
    importDescription:
      "Incolla un elenco, per esempio da un file CLAUDE.md o AGENTS.md. Ogni punto elenco o paragrafo diventa una regola.",
    importLabel: "Testo",
    importRequired: "Incolla prima il testo.",
    importPreview: "Mostra le regole",
    importFound: (n: number) =>
      n === 1 ? "palaia ha trovato 1 regola nel testo:" : `palaia ha trovato ${n} regole nel testo:`,
    importApply: (n: number) => (n === 1 ? "Aggiungi 1 regola" : `Aggiungi ${n} regole`),
    importDone: (n: number) => (n === 1 ? "1 regola aggiunta." : `${n} regole aggiunte.`),
    previewTitle: "Anteprima",
    previewDescription: "Cosa riceve una sessione di questa app all'avvio.",
    previewEmpty: "Qui non vale nessuna regola, quindi questa app non riceve un briefing.",
    meter: (chars: number, limit: number) => `${chars} di ${limit} caratteri`,
    meterOk: "Entro il limite",
    meterNear: "Vicino al limite",
    meterOver: "Oltre il limite",
    leftOut: (n: number) =>
      n === 1
        ? "1 regola non ci stava ed è stata tralasciata."
        : `${n} regole non ci stavano e sono state tralasciate.`,
    settingsTitle: "Impostazioni",
    limitLabel: "Briefing più lungo, in caratteri",
    limitHint: (min: number, max: number) =>
      `Tra ${min} e ${max}. Una modifica che renderebbe un briefing più lungo viene rifiutata.`,
    limitSave: "Salva il limite",
    limitSaved: "Limite salvato.",
    longest: (chars: number, app: string, project: string | null) =>
      project
        ? `Il briefing più lungo ora: ${chars} caratteri (${app} in ${project}).`
        : `Il briefing più lungo ora: ${chars} caratteri (${app}).`,
    digest: "Invia le regole per tutte le app quando un'app di AI si collega",
    digestHint:
      "Le app che non leggono file sul tuo computer ricevono allora le regole per tutte le app come breve elenco, fino a 1.200 caratteri.",
  },
});
