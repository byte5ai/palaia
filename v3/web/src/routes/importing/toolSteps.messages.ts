/**
 * How an export is made in each tool, for the import page of that tool — in
 * every language, see `lib/i18n.ts`. Menu names are the tools' own English
 * ones where they differ by language version. The same steps for an AI
 * assistant: `importers/migration_guide.md` in the hub.
 */
import { defineMessages } from "../../lib/i18n";

export const toolStepsMessages = defineMessages("importToolSteps", {
  en: {
    notion: [
      "In Notion, open Settings › General and choose “Export all workspace content”.",
      "Choose the format “Markdown & CSV” and include subpages.",
      "Notion gives you a .zip. Drop it here as it is.",
    ],
    obsidian: [
      "Find the folder that holds your notes: in Obsidian, right-click a note and choose “Show in system explorer” or “Reveal in Finder”.",
      "Compress the whole folder into a .zip.",
      "Drop the .zip here.",
    ],
    evernote: [
      "In Evernote on your computer, right-click a notebook and choose “Export”.",
      "Choose the format “ENEX”.",
      "Drop the .enex file here. Several notebooks: one after another, or all together in a .zip.",
    ],
    bear: [
      "On the Mac, choose File › Backup Notes in Bear. On iPhone and iPad: the menu in the sidebar, “Backup all notes”.",
      "Drop the .bear2bk file here as it is.",
    ],
    joplin: [
      "In Joplin on your computer, choose File › Export all › “MD - Markdown + Front Matter”.",
      "Compress the exported folder into a .zip.",
      "Drop the .zip here.",
    ],
    logseq: [
      "Find the folder of your graph. It holds “pages”, “journals” and “logseq”.",
      "Compress the whole folder into a .zip.",
      "Drop the .zip here.",
    ],
    roam: [
      "In Roam, open the menu ••• and choose “Export All”.",
      "Choose the format “JSON”.",
      "Drop the .zip here as it is.",
    ],
    folder: [
      "Find the folder that holds your notes.",
      "Compress the whole folder into a .zip.",
      "Drop the .zip here.",
    ],
    other: (tool: string) => `How to get your notes out of ${tool}:`,
    guide: "Step by step in the guide",
  },
  de: {
    notion: [
      "Öffne in Notion Einstellungen › Allgemein und wähl „Alle Workspace-Inhalte exportieren“.",
      "Wähl das Format „Markdown & CSV“ und nimm Unterseiten mit.",
      "Notion gibt dir eine .zip. Zieh sie so, wie sie ist, hierher.",
    ],
    obsidian: [
      "Such den Ordner mit deinen Notizen: In Obsidian eine Notiz mit rechts anklicken und im Dateimanager oder Finder anzeigen lassen.",
      "Pack den ganzen Ordner in eine .zip.",
      "Zieh die .zip hierher.",
    ],
    evernote: [
      "Klick in Evernote auf deinem Rechner ein Notizbuch mit rechts an und wähl „Exportieren“.",
      "Wähl das Format „ENEX“.",
      "Zieh die .enex-Datei hierher. Mehrere Notizbücher: nacheinander oder zusammen in einer .zip.",
    ],
    bear: [
      "Wähl in Bear auf dem Mac Ablage › „Backup Notes“. Auf iPhone und iPad: das Menü in der Seitenleiste, „Backup all notes“.",
      "Zieh die .bear2bk-Datei so, wie sie ist, hierher.",
    ],
    joplin: [
      "Wähl in Joplin auf deinem Rechner Datei › Alles exportieren › „MD - Markdown + Front Matter“.",
      "Pack den exportierten Ordner in eine .zip.",
      "Zieh die .zip hierher.",
    ],
    logseq: [
      "Such den Ordner deines Graphen. Darin liegen „pages“, „journals“ und „logseq“.",
      "Pack den ganzen Ordner in eine .zip.",
      "Zieh die .zip hierher.",
    ],
    roam: [
      "Öffne in Roam das Menü ••• und wähl „Export All“.",
      "Wähl das Format „JSON“.",
      "Zieh die .zip so, wie sie ist, hierher.",
    ],
    folder: [
      "Such den Ordner mit deinen Notizen.",
      "Pack den ganzen Ordner in eine .zip.",
      "Zieh die .zip hierher.",
    ],
    other: (tool: string) => `So bekommst du deine Notizen aus ${tool}:`,
    guide: "Schritt für Schritt in der Anleitung",
  },
  es: {
    notion: [
      "En Notion, abre Ajustes › General y elige «Exportar todo el contenido del espacio de trabajo».",
      "Elige el formato «Markdown & CSV» e incluye las subpáginas.",
      "Notion te da un .zip. Suéltalo aquí tal cual.",
    ],
    obsidian: [
      "Busca la carpeta de tus notas: en Obsidian, haz clic derecho en una nota y muéstrala en el explorador o en Finder.",
      "Comprime la carpeta entera en un .zip.",
      "Suelta el .zip aquí.",
    ],
    evernote: [
      "En Evernote en tu ordenador, haz clic derecho en una libreta y elige «Exportar».",
      "Elige el formato «ENEX».",
      "Suelta el archivo .enex aquí. Varias libretas: una tras otra, o todas juntas en un .zip.",
    ],
    bear: [
      "En el Mac, elige Archivo › «Backup Notes» en Bear. En iPhone y iPad: el menú de la barra lateral, «Backup all notes».",
      "Suelta el archivo .bear2bk aquí tal cual.",
    ],
    joplin: [
      "En Joplin en tu ordenador, elige Archivo › Exportar todo › «MD - Markdown + Front Matter».",
      "Comprime la carpeta exportada en un .zip.",
      "Suelta el .zip aquí.",
    ],
    logseq: [
      "Busca la carpeta de tu grafo. Contiene «pages», «journals» y «logseq».",
      "Comprime la carpeta entera en un .zip.",
      "Suelta el .zip aquí.",
    ],
    roam: [
      "En Roam, abre el menú ••• y elige «Export All».",
      "Elige el formato «JSON».",
      "Suelta el .zip aquí tal cual.",
    ],
    folder: [
      "Busca la carpeta de tus notas.",
      "Comprime la carpeta entera en un .zip.",
      "Suelta el .zip aquí.",
    ],
    other: (tool: string) => `Así sacas tus notas de ${tool}:`,
    guide: "Paso a paso en la guía",
  },
  fr: {
    notion: [
      "Dans Notion, ouvre Paramètres › Général et choisis « Exporter tout le contenu de l'espace de travail ».",
      "Choisis le format « Markdown & CSV » et inclus les sous-pages.",
      "Notion te donne un .zip. Dépose-le ici tel quel.",
    ],
    obsidian: [
      "Trouve le dossier de tes notes : dans Obsidian, fais un clic droit sur une note et affiche-la dans l'explorateur ou le Finder.",
      "Compresse le dossier entier en .zip.",
      "Dépose le .zip ici.",
    ],
    evernote: [
      "Dans Evernote sur ton ordinateur, fais un clic droit sur un carnet et choisis « Exporter ».",
      "Choisis le format « ENEX ».",
      "Dépose le fichier .enex ici. Plusieurs carnets : l'un après l'autre, ou tous ensemble dans un .zip.",
    ],
    bear: [
      "Sur Mac, choisis Fichier › « Backup Notes » dans Bear. Sur iPhone et iPad : le menu de la barre latérale, « Backup all notes ».",
      "Dépose le fichier .bear2bk ici tel quel.",
    ],
    joplin: [
      "Dans Joplin sur ton ordinateur, choisis Fichier › Tout exporter › « MD - Markdown + Front Matter ».",
      "Compresse le dossier exporté en .zip.",
      "Dépose le .zip ici.",
    ],
    logseq: [
      "Trouve le dossier de ton graphe. Il contient « pages », « journals » et « logseq ».",
      "Compresse le dossier entier en .zip.",
      "Dépose le .zip ici.",
    ],
    roam: [
      "Dans Roam, ouvre le menu ••• et choisis « Export All ».",
      "Choisis le format « JSON ».",
      "Dépose le .zip ici tel quel.",
    ],
    folder: [
      "Trouve le dossier de tes notes.",
      "Compresse le dossier entier en .zip.",
      "Dépose le .zip ici.",
    ],
    other: (tool: string) => `Pour sortir tes notes de ${tool} :`,
    guide: "Pas à pas dans le guide",
  },
  it: {
    notion: [
      "In Notion, apri Impostazioni › Generali e scegli «Esporta tutti i contenuti del workspace».",
      "Scegli il formato «Markdown & CSV» e includi le sottopagine.",
      "Notion ti dà uno .zip. Trascinalo qui così com'è.",
    ],
    obsidian: [
      "Trova la cartella delle tue note: in Obsidian, fai clic destro su una nota e mostrala in Esplora risorse o nel Finder.",
      "Comprimi l'intera cartella in uno .zip.",
      "Trascina qui lo .zip.",
    ],
    evernote: [
      "In Evernote sul computer, fai clic destro su un taccuino e scegli «Esporta».",
      "Scegli il formato «ENEX».",
      "Trascina qui il file .enex. Più taccuini: uno dopo l'altro, o tutti insieme in uno .zip.",
    ],
    bear: [
      "Sul Mac, scegli File › «Backup Notes» in Bear. Su iPhone e iPad: il menu nella barra laterale, «Backup all notes».",
      "Trascina qui il file .bear2bk così com'è.",
    ],
    joplin: [
      "In Joplin sul computer, scegli File › Esporta tutto › «MD - Markdown + Front Matter».",
      "Comprimi la cartella esportata in uno .zip.",
      "Trascina qui lo .zip.",
    ],
    logseq: [
      "Trova la cartella del tuo grafo. Contiene «pages», «journals» e «logseq».",
      "Comprimi l'intera cartella in uno .zip.",
      "Trascina qui lo .zip.",
    ],
    roam: [
      "In Roam, apri il menu ••• e scegli «Export All».",
      "Scegli il formato «JSON».",
      "Trascina qui lo .zip così com'è.",
    ],
    folder: [
      "Trova la cartella delle tue note.",
      "Comprimi l'intera cartella in uno .zip.",
      "Trascina qui lo .zip.",
    ],
    other: (tool: string) => `Così esporti le tue note da ${tool}:`,
    guide: "Passo dopo passo nella guida",
  },
});
