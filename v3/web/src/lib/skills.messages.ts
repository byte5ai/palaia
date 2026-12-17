/**
 * What the skill panel says of each skill and of how each app takes one
 * (`SKILL_TEXTS` in `skills.ts`), in every language — see `i18n.ts`. The
 * English stays in `skills.ts` because the docs site reads the list from
 * there. Menu and button names inside the Claude apps and ChatGPT stay as
 * their English interfaces show them; the skill files themselves stay English.
 */
import { defineMessages, type Locale, messagesFor } from "./i18n";
import { SKILL_TEXTS, type SkillPackage, skillSupportFor, type SkillSupport, type SkillTexts } from "./skills";

export const skillMessages = defineMessages("skills", {
  en: SKILL_TEXTS,
  de: {
    audienceMemory:
      "Fang hier an. Bringt einem Agenten beide Hälften bei: nachschlagen, bevor er entscheidet, und speichern, was es wert ist.",
    audienceCapture:
      "Für einen kleineren oder knapp budgetierten Agenten: nur speichern, nichts zum Nachschlagen.",
    audienceMessenger:
      "Für einen Agenten, der mit anderen KI-Sitzungen an derselben Arbeit sitzt: sich anmelden, vor dem Start einchecken und antworten oder ablehnen.",
    audienceMigrate:
      "Um ein altes Gedächtnis einmal herüberzuholen: wo jedes Tool es ablegt, wie du es herausbekommst und eine Vorschau, bevor etwas geschrieben wird.",
    claudeCodeHeadline: "Installier das Plugin von palaia: Es bringt alle palaia-Skills in einem Schritt.",
    claudeCodeStep1:
      "Füg in Claude Code den Marketplace von palaia hinzu: /plugin marketplace add byte5ai/palaia",
    claudeCodeStep2:
      "Installier das Plugin: /plugin install palaia@palaia — oder führ den Befehl unten in einem Terminal aus.",
    claudeCodeStep3:
      "Starte eine neue Sitzung; die Skills laden sich selbst, wenn eine Aufgabe sie braucht. Nach einem palaia-Release holt /plugin marketplace update palaia die neuen Versionen.",
    claudeCodeStep4:
      "Ohne das Plugin: Leg ~/.claude/skills/<name>/ an und speichere SKILL.md darin, ein Ordner pro Skill. Oder tipp /mcp__<server>__palaia-memory, um den wichtigsten für eine Sitzung aus der Gedächtnis-Verbindung von palaia zu laden.",
    claudeAppStep1:
      "Lade das ZIP des Skills herunter: ZIP herunterladen daneben auf der Seite KI-Apps von palaia.",
    claudeAppStep2:
      "Öffne in claude.ai Customize → Skills, klick auf + → Create skill → Upload a skill und wähl das ZIP.",
    desktopHeadline:
      "Füg ihn deinem Claude-Konto als Skill hinzu — Claude Desktop nutzt ihn auch.",
    desktopStep3:
      "Claude Desktop übernimmt ihn mit demselben Konto — das Gedächtnis selbst braucht weiter die Erweiterung.",
    claudeAiHeadline: "Füg ihn deinem Claude-Konto als Skill hinzu.",
    claudeAiStep3:
      "Er gilt dann im Browser, auf dem Desktop, auf dem Handy und in Cowork — das Gedächtnis selbst braucht weiter den Connector.",
    saveIntoFolder: "Speichere SKILL.md in einem Ordner, der wie der Skill heißt.",
    codexHeadline: "Codex liest Agent Skills aus seinem eigenen Skills-Verzeichnis.",
    codexStep2:
      "Verschieb den Ordner in das Skills-Verzeichnis, das Codex liest (seit Juli 2026 mit den ChatGPT-Plugins geteilt — die Doku deiner Codex-Version nennt den genauen Pfad).",
    codexStep3: "Starte eine neue Codex-Sitzung, dann steht der Skill bereit.",
    chatgptHeadline:
      "Skills und Connectors liegen in einem Plugin-Verzeichnis, das ChatGPT und Codex sich teilen.",
    chatgptStep2: "Füg ihn dem Plugin-Verzeichnis hinzu, das ChatGPT und Codex gemeinsam nutzen.",
    chatgptStep3:
      "Das Gedächtnis selbst braucht weiter den Connector, und ob du darüber Notizen speichern kannst, hängt von deinem ChatGPT-Tarif ab.",
    geminiHeadline: "Gemini CLI unterstützt Agent Skills.",
    geminiStep2:
      "Leg den Ordner in das Skills-Verzeichnis, das deine Gemini-CLI-Version liest (die Doku nennt den Pfad).",
    geminiStep3: "Starte eine neue Sitzung, damit er geladen wird.",
    grokReason:
      "Grok verbindet eigene MCP-Server, lädt aber keine SKILL.md-Pakete, hier gibt es also nichts zu installieren. Das Gedächtnis funktioniert trotzdem — die Tool-Beschreibungen bringen ihre eigene Anleitung mit; du musst nur danach fragen.",
    lmStudioReason:
      "LM Studio ist ein MCP-Host, kein Skill-Loader — es hat keinen Platz für eine SKILL.md. Das Gedächtnis funktioniert trotzdem; schreib dieselbe Anleitung in den System-Prompt des Modells oder frag direkt danach.",
    genericNote:
      "Wenn dein Tool SKILL.md-Ordner liest (etwa vierzig tun das), funktionieren diese Dateien unverändert: ein Ordner pro Skill, darin die SKILL.md, in dem Verzeichnis, das dein Tool durchsucht. Wenn nicht, funktioniert das Gedächtnis auch ohne sie.",
    unknownNote:
      "Wir haben nicht geprüft, ob diese KI-App SKILL.md-Pakete lädt.",
    filesWhere:
      "Die Skill-Dateien findest du in deinem palaia-Dashboard: Öffne **KI-Apps** und wähl die " +
      "App. **Skill installieren** hat den wichtigsten, mit **Skill kopieren** und einem " +
      "Download (**ZIP herunterladen** für die Claude-Apps, **SKILL.md herunterladen** für die " +
      "anderen); **Weitere Skills** hat die übrigen. Jedes Release enthält sie außerdem als " +
      "ZIPs, und sie liegen im palaia-Repository unter " +
      "[`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). " +
      "Eine App, die MCP-Prompts anzeigt, findet den wichtigsten auch über die " +
      "Gedächtnis-Verbindung von palaia, als Prompt `palaia-memory`.",
  },
  es: {
    audienceMemory:
      "Empieza por aquí. Enseña a un agente las dos mitades: consultar antes de decidir y guardar lo que merece la pena.",
    audienceCapture:
      "Para un agente más pequeño o con poco presupuesto: solo guardar, nada de consultar.",
    audienceMessenger:
      "Para un agente que trabaja junto a otras sesiones de IA en el mismo trabajo: registrarse, avisar antes de empezar y responder o rechazar.",
    audienceMigrate:
      "Para traer una memoria antigua una sola vez: dónde la guarda cada herramienta, cómo sacarla y una vista previa antes de escribir nada.",
    claudeCodeHeadline: "Instala el plugin de palaia: trae todas las skills de palaia en un solo paso.",
    claudeCodeStep1:
      "En Claude Code, añade el marketplace de palaia: /plugin marketplace add byte5ai/palaia",
    claudeCodeStep2:
      "Instala el plugin: /plugin install palaia@palaia — o ejecuta el comando de abajo en una terminal.",
    claudeCodeStep3:
      "Empieza una sesión nueva; las skills se cargan solas cuando una tarea las necesita. Tras una nueva versión de palaia, /plugin marketplace update palaia trae las versiones nuevas.",
    claudeCodeStep4:
      "Sin el plugin: crea ~/.claude/skills/<nombre>/ y guarda SKILL.md dentro, una carpeta por skill. O escribe /mcp__<server>__palaia-memory para cargar la principal desde la conexión de memoria de palaia durante una sesión.",
    claudeAppStep1:
      "Descarga el ZIP de la skill: Descargar ZIP, junto a ella en la página Apps de IA de palaia.",
    claudeAppStep2:
      "En claude.ai, abre Customize → Skills, haz clic en + → Create skill → Upload a skill y elige el ZIP.",
    desktopHeadline:
      "Añádela como skill a tu cuenta de Claude — Claude Desktop también la usa.",
    desktopStep3:
      "Claude Desktop la recoge con la misma cuenta — la memoria en sí sigue necesitando la extensión.",
    claudeAiHeadline: "Añádela como skill a tu cuenta de Claude.",
    claudeAiStep3:
      "Después se aplica en la web, en el escritorio, en el móvil y en Cowork — la memoria en sí sigue necesitando el conector.",
    saveIntoFolder: "Guarda SKILL.md en una carpeta con el nombre de la skill.",
    codexHeadline: "Codex lee las Agent Skills de su propio directorio de skills.",
    codexStep2:
      "Mueve esa carpeta al directorio de skills que lee Codex (compartido con los plugins de ChatGPT desde julio de 2026 — la documentación de tu versión de Codex indica la ruta exacta).",
    codexStep3: "Inicia una sesión nueva de Codex y la skill estará disponible.",
    chatgptHeadline:
      "Las skills y los conectores viven en un único directorio de plugins, compartido con Codex.",
    chatgptStep2: "Añádela al directorio de plugins que comparten ChatGPT y Codex.",
    chatgptStep3:
      "La memoria en sí sigue necesitando el conector, y guardar notas a través de él depende de tu plan de ChatGPT.",
    geminiHeadline: "Gemini CLI admite Agent Skills.",
    geminiStep2:
      "Pon esa carpeta en el directorio de skills que lee tu versión de Gemini CLI (su documentación indica la ruta).",
    geminiStep3: "Inicia una sesión nueva para que la recoja.",
    grokReason:
      "Grok conecta servidores MCP propios, pero no carga paquetes SKILL.md, así que aquí no hay nada que instalar. La memoria funciona igualmente: las descripciones de las herramientas traen sus propias indicaciones; solo tienes que pedirlas.",
    lmStudioReason:
      "LM Studio es un host MCP, no un cargador de skills: no tiene dónde poner un SKILL.md. La memoria funciona igualmente; pon las mismas indicaciones en el prompt de sistema del modelo o pídelas directamente.",
    genericNote:
      "Si tu herramienta lee carpetas SKILL.md (unas cuarenta lo hacen), estos archivos sirven tal cual: una carpeta por skill, con SKILL.md dentro, en el directorio que escanee tu herramienta. Si no lo hace, la memoria funciona igualmente sin ellos.",
    unknownNote: "No hemos comprobado si esta app de IA carga paquetes SKILL.md.",
    filesWhere:
      "Los archivos de las skills están en tu panel de palaia: abre **Apps de IA** y elige la " +
      "app. **Instalar la skill** tiene la principal, con **Copiar la skill** y una descarga " +
      "(**Descargar ZIP** para las apps de Claude, **Descargar SKILL.md** para las demás); " +
      "**Más skills** tiene las otras. Cada versión las trae también como ZIP, y están en el " +
      "repositorio de palaia, en " +
      "[`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). " +
      "Una app que muestra prompts MCP también encuentra la principal en la conexión de " +
      "memoria de palaia, como el prompt `palaia-memory`.",
  },
  fr: {
    audienceMemory:
      "Commence ici. Apprend à un agent les deux moitiés : consulter avant de décider, et enregistrer ce qui mérite d'être gardé.",
    audienceCapture:
      "Pour un agent plus petit ou au budget serré : enregistrer seulement, rien sur la consultation.",
    audienceMessenger:
      "Pour un agent qui travaille avec d'autres sessions d'IA sur le même chantier : s'inscrire, se signaler avant de commencer, et répondre ou décliner.",
    audienceMigrate:
      "Pour rapatrier une ancienne mémoire une fois : où chaque outil la range, comment l'en sortir, et un aperçu avant d'écrire quoi que ce soit.",
    claudeCodeHeadline: "Installe le plugin de palaia : il apporte toutes les skills de palaia en une étape.",
    claudeCodeStep1:
      "Dans Claude Code, ajoute la marketplace de palaia : /plugin marketplace add byte5ai/palaia",
    claudeCodeStep2:
      "Installe le plugin : /plugin install palaia@palaia — ou lance la commande ci-dessous dans un terminal.",
    claudeCodeStep3:
      "Démarre une nouvelle session ; les skills se chargent toutes seules quand une tâche en a besoin. Après une nouvelle version de palaia, /plugin marketplace update palaia récupère les nouvelles versions.",
    claudeCodeStep4:
      "Sans le plugin : crée ~/.claude/skills/<nom>/ et enregistres-y SKILL.md, un dossier par skill. Ou tape /mcp__<server>__palaia-memory pour charger la principale depuis la connexion mémoire de palaia pour une session.",
    claudeAppStep1:
      "Télécharge le ZIP de la skill : Télécharger le ZIP, à côté d'elle sur la page Apps d'IA de palaia.",
    claudeAppStep2:
      "Dans claude.ai, ouvre Customize → Skills, clique sur + → Create skill → Upload a skill et choisis le ZIP.",
    desktopHeadline:
      "Ajoute-la comme skill à ton compte Claude — Claude Desktop l'utilise aussi.",
    desktopStep3:
      "Claude Desktop la reprend avec le même compte — la mémoire elle-même a toujours besoin de l'extension.",
    claudeAiHeadline: "Ajoute-la comme skill à ton compte Claude.",
    claudeAiStep3:
      "Elle s'applique alors sur le web, sur ordinateur, sur mobile et dans Cowork — la mémoire elle-même a toujours besoin du connecteur.",
    saveIntoFolder: "Enregistre SKILL.md dans un dossier qui porte le nom de la skill.",
    codexHeadline: "Codex lit les Agent Skills dans son propre répertoire de skills.",
    codexStep2:
      "Déplace ce dossier dans le répertoire de skills que lit Codex (partagé avec les plugins ChatGPT depuis juillet 2026 — la documentation de ta version de Codex donne le chemin exact).",
    codexStep3: "Démarre une nouvelle session Codex et la skill est disponible.",
    chatgptHeadline:
      "Les skills et les connecteurs vivent dans un seul répertoire de plugins, partagé avec Codex.",
    chatgptStep2: "Ajoute-la au répertoire de plugins que ChatGPT et Codex partagent.",
    chatgptStep3:
      "La mémoire elle-même a toujours besoin du connecteur, et y enregistrer des notes dépend de ton forfait ChatGPT.",
    geminiHeadline: "Gemini CLI prend en charge les Agent Skills.",
    geminiStep2:
      "Mets ce dossier dans le répertoire de skills que lit ta version de Gemini CLI (sa documentation donne le chemin).",
    geminiStep3: "Démarre une nouvelle session pour qu'elle soit prise en compte.",
    grokReason:
      "Grok connecte des serveurs MCP personnalisés, mais ne charge pas de paquets SKILL.md : il n'y a donc rien à installer ici. La mémoire fonctionne quand même — les descriptions des outils portent leurs propres consignes ; il suffit de les demander.",
    lmStudioReason:
      "LM Studio est un hôte MCP, pas un chargeur de skills — il n'a aucun endroit où mettre un SKILL.md. La mémoire fonctionne quand même ; mets les mêmes consignes dans le prompt système du modèle, ou demande-les directement.",
    genericNote:
      "Si ton outil lit des dossiers SKILL.md (une quarantaine le font), ces fichiers marchent tels quels : un dossier par skill, avec SKILL.md dedans, dans le répertoire que ton outil analyse. Sinon, la mémoire fonctionne quand même sans eux.",
    unknownNote: "Nous n'avons pas vérifié si cette app d'IA charge des paquets SKILL.md.",
    filesWhere:
      "Les fichiers des skills sont dans ton tableau de bord palaia : ouvre **Apps d'IA** et " +
      "choisis l'app. **Installer la skill** contient la principale, avec **Copier la skill** " +
      "et un téléchargement (**Télécharger le ZIP** pour les apps Claude, **Télécharger " +
      "SKILL.md** pour les autres) ; **Autres skills** contient les autres. Chaque version les " +
      "fournit aussi en ZIP, et elles sont dans le dépôt palaia, sous " +
      "[`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). " +
      "Une app qui affiche les prompts MCP trouve aussi la principale sur la connexion mémoire " +
      "de palaia, sous forme du prompt `palaia-memory`.",
  },
  it: {
    audienceMemory:
      "Parti da qui. Insegna a un agente entrambe le metà: consultare prima di decidere e salvare ciò che vale la pena tenere.",
    audienceCapture:
      "Per un agente più piccolo o con poco budget: solo salvare, niente consultazione.",
    audienceMessenger:
      "Per un agente che lavora insieme ad altre sessioni di AI sullo stesso lavoro: registrarsi, annunciarsi prima di iniziare e rispondere o rifiutare.",
    audienceMigrate:
      "Per portare qui una vecchia memoria una volta sola: dove la tiene ogni strumento, come estrarla e un'anteprima prima di scrivere qualsiasi cosa.",
    claudeCodeHeadline: "Installa il plugin di palaia: porta tutte le skill di palaia in un solo passaggio.",
    claudeCodeStep1:
      "In Claude Code, aggiungi il marketplace di palaia: /plugin marketplace add byte5ai/palaia",
    claudeCodeStep2:
      "Installa il plugin: /plugin install palaia@palaia — oppure esegui il comando qui sotto in un terminale.",
    claudeCodeStep3:
      "Avvia una nuova sessione; le skill si caricano da sole quando un compito ne ha bisogno. Dopo una nuova versione di palaia, /plugin marketplace update palaia scarica le nuove versioni.",
    claudeCodeStep4:
      "Senza il plugin: crea ~/.claude/skills/<nome>/ e salvaci dentro SKILL.md, una cartella per skill. Oppure scrivi /mcp__<server>__palaia-memory per caricare quella principale dalla connessione di memoria di palaia per una sessione.",
    claudeAppStep1:
      "Scarica lo ZIP della skill: Scarica ZIP, accanto a essa nella pagina App di AI di palaia.",
    claudeAppStep2:
      "In claude.ai apri Customize → Skills, clicca su + → Create skill → Upload a skill e scegli lo ZIP.",
    desktopHeadline:
      "Aggiungila come skill al tuo account Claude — la usa anche Claude Desktop.",
    desktopStep3:
      "Claude Desktop la riceve con lo stesso account — la memoria in sé ha ancora bisogno dell'estensione.",
    claudeAiHeadline: "Aggiungila come skill al tuo account Claude.",
    claudeAiStep3:
      "Vale poi sul web, sul desktop, sul telefono e in Cowork — la memoria in sé ha ancora bisogno del connettore.",
    saveIntoFolder: "Salva SKILL.md in una cartella con il nome della skill.",
    codexHeadline: "Codex legge le Agent Skills dalla propria cartella delle skill.",
    codexStep2:
      "Sposta quella cartella nella cartella delle skill che legge Codex (condivisa con i plugin di ChatGPT da luglio 2026 — la documentazione della tua versione di Codex indica il percorso esatto).",
    codexStep3: "Avvia una nuova sessione di Codex e la skill è disponibile.",
    chatgptHeadline:
      "Skill e connettori stanno in un'unica cartella dei plugin, condivisa con Codex.",
    chatgptStep2: "Aggiungila alla cartella dei plugin che ChatGPT e Codex condividono.",
    chatgptStep3:
      "La memoria in sé ha ancora bisogno del connettore, e salvare note attraverso di esso dipende dal tuo piano ChatGPT.",
    geminiHeadline: "Gemini CLI supporta le Agent Skills.",
    geminiStep2:
      "Metti quella cartella nella cartella delle skill che legge la tua versione di Gemini CLI (la sua documentazione indica il percorso).",
    geminiStep3: "Avvia una nuova sessione per farla riconoscere.",
    grokReason:
      "Grok collega server MCP personalizzati, ma non carica pacchetti SKILL.md, quindi qui non c'è nulla da installare. La memoria funziona comunque: le descrizioni degli strumenti portano con sé le proprie istruzioni; devi solo chiederle.",
    lmStudioReason:
      "LM Studio è un host MCP, non un caricatore di skill: non ha un posto dove mettere un SKILL.md. La memoria funziona comunque; metti le stesse istruzioni nel prompt di sistema del modello oppure chiedile direttamente.",
    genericNote:
      "Se il tuo strumento legge cartelle SKILL.md (una quarantina lo fanno), questi file funzionano così come sono: una cartella per skill, con dentro SKILL.md, nella cartella che il tuo strumento analizza. Se non lo fa, la memoria funziona comunque senza.",
    unknownNote: "Non abbiamo verificato se questa app di AI carica pacchetti SKILL.md.",
    filesWhere:
      "I file delle skill sono nella tua dashboard di palaia: apri **App di AI** e scegli " +
      "l'app. **Installa la skill** contiene quella principale, con **Copia la skill** e un " +
      "download (**Scarica ZIP** per le app di Claude, **Scarica SKILL.md** per le altre); " +
      "**Altre skill** contiene le altre. Ogni release le include anche come ZIP, e si trovano " +
      "nel repository di palaia, in " +
      "[`v3/clients/skills/`](https://github.com/byte5ai/palaia/tree/main/v3/clients/skills). " +
      "Un'app che mostra i prompt MCP trova quella principale anche sulla connessione di " +
      "memoria di palaia, come prompt `palaia-memory`.",
  },
});

/** One of the English texts of `skills.ts` in the language of `texts`; a
 * text the catalog does not hold (a command) is returned as it is. */
function skillText(english: string, texts: SkillTexts): string {
  for (const key of Object.keys(SKILL_TEXTS) as (keyof SkillTexts)[]) {
    if (SKILL_TEXTS[key] === english) return texts[key];
  }
  return english;
}

/** Who a skill is for, in the page's language. */
export function skillAudience(skill: SkillPackage, locale: Locale): string {
  return skillText(skill.audience, messagesFor(skillMessages, locale));
}

/** What `clientId` can do with a skill package (`skillSupportFor`), with its
 * texts in the page's language. */
export function skillSupportIn(clientId: string, locale: Locale): SkillSupport {
  const texts = messagesFor(skillMessages, locale);
  const support = skillSupportFor(clientId);
  switch (support.kind) {
    case "supported":
      return {
        kind: "supported",
        install: {
          ...support.install,
          headline: skillText(support.install.headline, texts),
          steps: support.install.steps.map((step) => skillText(step, texts)),
        },
      };
    case "unsupported":
      return { kind: "unsupported", reason: skillText(support.reason, texts) };
    case "unknown":
      return { kind: "unknown", note: skillText(support.note, texts) };
  }
}
