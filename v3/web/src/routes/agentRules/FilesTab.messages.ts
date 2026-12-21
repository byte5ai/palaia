/**
 * Agent rules › Agent files (SPEC-710 "Agent files"): the global agent text
 * and which file palaia writes for each app. The file names are the
 * `palaia` program's fixed table; they are the same in every language,
 * only the words around them change. See `lib/i18n.ts`.
 */
import { defineMessages } from "../../lib/i18n";

const FILES = {
  claudeUser: "~/.claude/CLAUDE.md",
  claudeProject: "CLAUDE.local.md",
  claudeHooks: "~/.claude/settings.json",
  codexUser: "~/.codex/AGENTS.md",
  codexProject: "AGENTS.md",
  codexHooks: "~/.codex/hooks.json",
  geminiUser: "~/.gemini/GEMINI.md",
  geminiProject: "GEMINI.md",
  geminiHooks: "~/.gemini/settings.json",
  antigravityHooks: "~/.gemini/config/hooks.json",
};

export const filesTabMessages = defineMessages("agentRulesFiles", {
  en: {
    globalTitle: "Agent text for every project",
    globalDescription:
      "Free text palaia writes into each app's own instruction file on every computer, for example how you like to work.",
    filesTitle: "Which file palaia writes",
    filesDescription:
      "palaia writes only its own marked block into these files and leaves everything else in them as it is.",
    filesCaption: "Which file palaia writes for each app",
    colApp: "App",
    colUser: "On the computer",
    colProject: "In a project",
    colHooks: "Hook settings",
    ...FILES,
    claudeUserNote: "or the same file in the folder CLAUDE_CONFIG_DIR names",
    codexUserNote: "or in the folder CODEX_HOME names",
    antigravityUser: "~/.gemini/GEMINI.md when Gemini CLI is set up too, else ~/.gemini/AGENTS.md",
    antigravityProject: "AGENTS.md when Codex is set up, else GEMINI.md when Gemini CLI is",
    noFileApps: (names: string) => `${names}: no file on your computer.`,
    previewTitle: "What palaia writes",
    previewDescription: "palaia's block as it would be written now, for the app and project you choose.",
    userBlock: "On the computer",
    projectBlock: "In the project",
    blockEmpty: "Nothing: palaia has no text for this file, so it writes no block.",
    chooseProject: "Choose a project to see the block for its instruction file.",
    noFiles: "This app reads no file on your computer, so palaia writes nothing for it.",
    rulesNote:
      "The rules are not in these blocks while the app gets them by hook. On a computer where someone chooses the file instead, palaia adds them here.",
  },
  de: {
    globalTitle: "Agent-Text für jedes Projekt",
    globalDescription:
      "Freier Text, den palaia auf jedem Computer in die eigene Anweisungsdatei jeder App schreibt, zum Beispiel wie du gern arbeitest.",
    filesTitle: "Welche Datei palaia schreibt",
    filesDescription:
      "palaia schreibt nur seinen eigenen, markierten Block in diese Dateien und lässt alles andere darin, wie es ist.",
    filesCaption: "Welche Datei palaia für jede App schreibt",
    colApp: "App",
    colUser: "Auf dem Computer",
    colProject: "In einem Projekt",
    colHooks: "Hook-Einstellungen",
    ...FILES,
    claudeUserNote: "oder dieselbe Datei in dem Ordner, den CLAUDE_CONFIG_DIR nennt",
    codexUserNote: "oder in dem Ordner, den CODEX_HOME nennt",
    antigravityUser:
      "~/.gemini/GEMINI.md, wenn auch Gemini CLI eingerichtet ist, sonst ~/.gemini/AGENTS.md",
    antigravityProject: "AGENTS.md, wenn Codex eingerichtet ist, sonst GEMINI.md, wenn Gemini CLI es ist",
    noFileApps: (names: string) => `${names}: keine Datei auf deinem Computer.`,
    previewTitle: "Was palaia schreibt",
    previewDescription: "palaias Block, wie er jetzt geschrieben würde, für die App und das Projekt deiner Wahl.",
    userBlock: "Auf dem Computer",
    projectBlock: "Im Projekt",
    blockEmpty: "Nichts: palaia hat keinen Text für diese Datei und schreibt deshalb keinen Block.",
    chooseProject: "Wähle ein Projekt, um den Block für seine Anweisungsdatei zu sehen.",
    noFiles: "Diese App liest keine Datei auf deinem Computer, deshalb schreibt palaia nichts für sie.",
    rulesNote:
      "Die Regeln stehen nicht in diesen Blöcken, solange die App sie per Hook bekommt. Auf einem Computer, auf dem jemand die Datei statt des Hooks wählt, fügt palaia sie hier hinzu.",
  },
  es: {
    globalTitle: "Texto para agentes para todos los proyectos",
    globalDescription:
      "Texto libre que palaia escribe en el archivo de instrucciones propio de cada app en todos los ordenadores, por ejemplo cómo te gusta trabajar.",
    filesTitle: "Qué archivo escribe palaia",
    filesDescription:
      "palaia solo escribe su propio bloque marcado en estos archivos y deja todo lo demás como está.",
    filesCaption: "Qué archivo escribe palaia para cada app",
    colApp: "App",
    colUser: "En el ordenador",
    colProject: "En un proyecto",
    colHooks: "Ajustes de hooks",
    ...FILES,
    claudeUserNote: "o el mismo archivo en la carpeta que indica CLAUDE_CONFIG_DIR",
    codexUserNote: "o en la carpeta que indica CODEX_HOME",
    antigravityUser:
      "~/.gemini/GEMINI.md si Gemini CLI también está configurado; si no, ~/.gemini/AGENTS.md",
    antigravityProject: "AGENTS.md si Codex está configurado; si no, GEMINI.md si lo está Gemini CLI",
    noFileApps: (names: string) => `${names}: ningún archivo en tu ordenador.`,
    previewTitle: "Qué escribe palaia",
    previewDescription: "El bloque de palaia tal como se escribiría ahora, para la app y el proyecto que elijas.",
    userBlock: "En el ordenador",
    projectBlock: "En el proyecto",
    blockEmpty: "Nada: palaia no tiene texto para este archivo, así que no escribe ningún bloque.",
    chooseProject: "Elige un proyecto para ver el bloque de su archivo de instrucciones.",
    noFiles: "Esta app no lee ningún archivo en tu ordenador, así que palaia no escribe nada para ella.",
    rulesNote:
      "Las reglas no están en estos bloques mientras la app las recibe por hook. En un ordenador donde alguien elige el archivo en lugar del hook, palaia las añade aquí.",
  },
  fr: {
    globalTitle: "Texte pour les agents de tous les projets",
    globalDescription:
      "Un texte libre que palaia écrit dans le fichier d'instructions de chaque app sur chaque ordinateur, par exemple ta façon de travailler.",
    filesTitle: "Quel fichier palaia écrit",
    filesDescription:
      "palaia n'écrit que son propre bloc balisé dans ces fichiers et laisse tout le reste tel quel.",
    filesCaption: "Quel fichier palaia écrit pour chaque app",
    colApp: "App",
    colUser: "Sur l'ordinateur",
    colProject: "Dans un projet",
    colHooks: "Réglages des hooks",
    ...FILES,
    claudeUserNote: "ou le même fichier dans le dossier qu'indique CLAUDE_CONFIG_DIR",
    codexUserNote: "ou dans le dossier qu'indique CODEX_HOME",
    antigravityUser:
      "~/.gemini/GEMINI.md quand Gemini CLI est aussi configuré, sinon ~/.gemini/AGENTS.md",
    antigravityProject: "AGENTS.md quand Codex est configuré, sinon GEMINI.md quand Gemini CLI l'est",
    noFileApps: (names: string) => `${names} : aucun fichier sur ton ordinateur.`,
    previewTitle: "Ce que palaia écrit",
    previewDescription: "Le bloc de palaia tel qu'il serait écrit maintenant, pour l'app et le projet choisis.",
    userBlock: "Sur l'ordinateur",
    projectBlock: "Dans le projet",
    blockEmpty: "Rien : palaia n'a pas de texte pour ce fichier, il n'y écrit donc aucun bloc.",
    chooseProject: "Choisis un projet pour voir le bloc de son fichier d'instructions.",
    noFiles: "Cette app ne lit aucun fichier sur ton ordinateur, palaia n'écrit donc rien pour elle.",
    rulesNote:
      "Les règles ne sont pas dans ces blocs tant que l'app les reçoit par le hook. Sur un ordinateur où quelqu'un choisit le fichier plutôt que le hook, palaia les ajoute ici.",
  },
  it: {
    globalTitle: "Testo per gli agenti di tutti i progetti",
    globalDescription:
      "Testo libero che palaia scrive nel file di istruzioni di ogni app su ogni computer, per esempio come ti piace lavorare.",
    filesTitle: "Quale file scrive palaia",
    filesDescription:
      "palaia scrive in questi file solo il proprio blocco contrassegnato e lascia tutto il resto com'è.",
    filesCaption: "Quale file scrive palaia per ogni app",
    colApp: "App",
    colUser: "Sul computer",
    colProject: "In un progetto",
    colHooks: "Impostazioni degli hook",
    ...FILES,
    claudeUserNote: "o lo stesso file nella cartella indicata da CLAUDE_CONFIG_DIR",
    codexUserNote: "o nella cartella indicata da CODEX_HOME",
    antigravityUser:
      "~/.gemini/GEMINI.md se è configurato anche Gemini CLI, altrimenti ~/.gemini/AGENTS.md",
    antigravityProject: "AGENTS.md se è configurato Codex, altrimenti GEMINI.md se lo è Gemini CLI",
    noFileApps: (names: string) => `${names}: nessun file sul tuo computer.`,
    previewTitle: "Cosa scrive palaia",
    previewDescription: "Il blocco di palaia come verrebbe scritto ora, per l'app e il progetto che scegli.",
    userBlock: "Sul computer",
    projectBlock: "Nel progetto",
    blockEmpty: "Niente: palaia non ha testo per questo file, quindi non scrive nessun blocco.",
    chooseProject: "Scegli un progetto per vedere il blocco del suo file di istruzioni.",
    noFiles: "Questa app non legge file sul tuo computer, quindi palaia non scrive nulla per lei.",
    rulesNote:
      "Le regole non sono in questi blocchi finché l'app le riceve tramite l'hook. Su un computer dove qualcuno sceglie il file invece dell'hook, palaia le aggiunge qui.",
  },
});
