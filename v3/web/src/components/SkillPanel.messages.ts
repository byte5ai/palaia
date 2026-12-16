/** The skill panel's texts in every language — see `lib/i18n.ts`, `SkillPanel.tsx`. */
import { defineMessages } from "../lib/i18n";

export const skillPanelMessages = defineMessages("skillPanel", {
  en: {
    download: "Download SKILL.md",
    downloadZip: "Download ZIP",
    downloadingZip: "Downloading…",
    copy: "Copy the skill",
    showText: "Show the skill text",
    copied: "Skill copied. Paste it into a file named SKILL.md.",
    copyFailed: "Couldn't copy. Open the skill text below and copy it yourself.",
    title: "Skills",
    cantLoad: (app: string) => `${app} can't load a skill.`,
    notAvailable: "Not available",
    recommended: "Recommended: install the palaia skill",
    teaches: (app: string) =>
      `Teaches ${app} to look things up before answering and to save decisions.`,
    install: "Install skill",
    moreSkills: "More skills",
  },
  de: {
    download: "SKILL.md herunterladen",
    downloadZip: "ZIP herunterladen",
    downloadingZip: "Wird heruntergeladen…",
    copy: "Skill kopieren",
    showText: "Skill-Text anzeigen",
    copied: "Skill kopiert. Füg ihn in eine Datei namens SKILL.md ein.",
    copyFailed:
      "Das Kopieren hat nicht geklappt. Öffne den Skill-Text unten und kopiere ihn selbst.",
    title: "Skills",
    cantLoad: (app: string) => `${app} kann keinen Skill laden.`,
    notAvailable: "Nicht verfügbar",
    recommended: "Empfohlen: den palaia-Skill installieren",
    teaches: (app: string) =>
      `Bringt ${app} bei, vor einer Antwort nachzuschlagen und Entscheidungen zu speichern.`,
    install: "Skill installieren",
    moreSkills: "Weitere Skills",
  },
  es: {
    download: "Descargar SKILL.md",
    downloadZip: "Descargar ZIP",
    downloadingZip: "Descargando…",
    copy: "Copiar la skill",
    showText: "Mostrar el texto de la skill",
    copied: "Skill copiada. Pégala en un archivo llamado SKILL.md.",
    copyFailed:
      "No se pudo copiar. Abre el texto de la skill de abajo y cópialo tú mismo.",
    title: "Skills",
    cantLoad: (app: string) => `${app} no puede cargar una skill.`,
    notAvailable: "No disponible",
    recommended: "Recomendado: instala la skill de palaia",
    teaches: (app: string) =>
      `Enseña a ${app} a consultar antes de responder y a guardar las decisiones.`,
    install: "Instalar la skill",
    moreSkills: "Más skills",
  },
  fr: {
    download: "Télécharger SKILL.md",
    downloadZip: "Télécharger le ZIP",
    downloadingZip: "Téléchargement…",
    copy: "Copier la skill",
    showText: "Afficher le texte de la skill",
    copied: "Skill copiée. Colle-la dans un fichier nommé SKILL.md.",
    copyFailed:
      "Impossible de copier. Ouvre le texte de la skill ci-dessous et copie-le toi-même.",
    title: "Skills",
    cantLoad: (app: string) => `${app} ne peut pas charger de skill.`,
    notAvailable: "Non disponible",
    recommended: "Recommandé : installe la skill palaia",
    teaches: (app: string) =>
      `Apprend à ${app} à consulter avant de répondre et à enregistrer les décisions.`,
    install: "Installer la skill",
    moreSkills: "Autres skills",
  },
  it: {
    download: "Scarica SKILL.md",
    downloadZip: "Scarica ZIP",
    downloadingZip: "Download in corso…",
    copy: "Copia la skill",
    showText: "Mostra il testo della skill",
    copied: "Skill copiata. Incollala in un file chiamato SKILL.md.",
    copyFailed:
      "Non è stato possibile copiare. Apri il testo della skill qui sotto e copialo tu.",
    title: "Skill",
    cantLoad: (app: string) => `${app} non può caricare una skill.`,
    notAvailable: "Non disponibile",
    recommended: "Consigliato: installa la skill di palaia",
    teaches: (app: string) =>
      `Insegna a ${app} a consultare prima di rispondere e a salvare le decisioni.`,
    install: "Installa la skill",
    moreSkills: "Altre skill",
  },
});
