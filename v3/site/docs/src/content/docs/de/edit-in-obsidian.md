---
title: In Obsidian bearbeiten
description: Dein Gedächtnis ist ein Ordner mit Markdown-Dateien in einem Git-Repository — du kannst es also in Obsidian öffnen. So liest du es von einem Hub in deinem Netzwerk, und so bearbeitest du es, wenn palaia auf deinem eigenen Rechner läuft.
translated_from:
  _frontmatter: "f036e8b9b2"
  _intro: "a18af2f2b9"
  the-normal-setup-hub-on-your-network-obsidian-on-your-machine: "1a23f15ceb"
  the-shortcut-palaia-on-the-same-machine-as-obsidian: "588d53e09f"
  good-to-know: "a2c524e8de"
---

palaia speichert jedes Gedächtnis als einfache Markdown-Dateien in einem
Git-Repository — nicht in einer Datenbank, die nur palaia lesen kann. Deshalb
kannst du dein Gedächtnis in [Obsidian](https://obsidian.md) (oder jedem
anderen Markdown-Editor) öffnen und dieselben Notizen bearbeiten wie deine
KI-Tools. Nichts wird exportiert oder kopiert: Du bearbeitest die echten
Dateien.

Es gibt zwei Wege, von Hand mit deinem Gedächtnis zu arbeiten, und palaia
ist für beide gemacht:

- **Der Standardweg — das Dashboard.** **Gedächtnisse** im Dashboard von
  palaia (zum Beispiel `http://palaia.local:8420`) liest deine Notizen und zeigt sie im Browser an, egal wo
  der Hub läuft. Nichts zu installieren. Darum geht es auf
  [Dein Gedächtnis](/memory/).
- **Der Weg für Fortgeschrittene — Obsidian.** Öffne dein Gedächtnis als
  Obsidian-Vault: eine Kopie, die Git zum Lesen auf deinen Rechner bringt,
  oder, wenn palaia auf diesem Rechner läuft, den echten Ordner zum
  Bearbeiten. Um diesen Weg geht es auf dieser Seite.

## Der Normalfall: Hub in deinem Netzwerk, Obsidian auf deinem Rechner {#the-normal-setup-hub-on-your-network-obsidian-on-your-machine}

palaia lohnt sich als Hub, der immer läuft — ein gemeinsames Gedächtnis, das
jedes KI-Tool und jedes Gerät unter einer Adresse erreicht, so wie Home
Assistant in deinem Netzwerk steht. Deshalb läuft es fast immer auf einem
**eigenen Gerät** (einem NAS, einem Homelab-Server, einem Raspberry Pi),
nicht auf dem Laptop, an dem du gerade tippst. Obsidian läuft auf diesem
Laptop.

Obsidian öffnet nur **lokale** Ordner, und palaia stellt das Gedächtnis
bewusst **nicht** als Netzlaufwerk bereit — das würde seinem Grundsatz
widersprechen, dass alles lokal liegt und die Dateien die maßgebliche Quelle
sind. Die Brücke ist **Git**, und genau deshalb macht palaia aus jedem
Gedächtnis ein echtes Git-Repository mit automatischen Commits, bei denen
klar ist, von wem sie kommen.

So sieht die Einrichtung aus:

1. **Lass palaia das Gedächtnis in ein Git-Repository kopieren.** Im
   Dashboard kopiert **Einstellungen › Backups › Notizen nach Git kopieren**
   die Notizen eines Gedächtnisses samt ihrem Verlauf in ein privates
   Repository, das dir gehört, zum Beispiel auf GitHub (die Schritte stehen
   unter [Notizen nach Git kopieren](/backup-restore/#copy-notes-to-git)).
   Es kopiert jedes Mal, wenn du auf **Jetzt kopieren** drückst, und bei
   jedem geplanten Backup.
2. **Klone dieses Repository auf deinen Laptop und öffne es in Obsidian** —
   `Open folder as vault` auf dem geklonten Ordner.
3. **Installier das Community-Plugin
   [Obsidian Git](https://github.com/Vinzent03/obsidian-git)** und richte es
   auf den Klon aus. Stell es so ein, dass es beim Start (oder in einem
   festen Abstand) einen Pull macht, damit die neuesten Notizen von palaia
   bei dir ankommen.

**Diese Kopie ist zum Lesen da.** Sie geht nur in eine Richtung, von palaia
ins Repository; palaia übernimmt nie Änderungen daraus. Eine Änderung, die
du dort committest, kommt bei palaia nicht an, und sobald der Branch einen
Commit hat, der nicht von palaia stammt, hört palaia auf, dorthin zu
kopieren, statt etwas zu überschreiben. Schalte deshalb Commit und Push von
Obsidian Git für diesen Klon aus. Um eine Notiz zu ändern, bitte eins deiner
KI-Tools darum oder lass palaia auf dem Rechner laufen, auf dem du
bearbeitest (nächster Abschnitt).

## Die Abkürzung: palaia auf demselben Rechner wie Obsidian {#the-shortcut-palaia-on-the-same-machine-as-obsidian}

palaia auf genau dem Rechner laufen zu lassen, auf dem du bearbeitest, ist
selten — ein Hub, der nur den einen Laptop bedient, auf dem er läuft, gibt
das meiste von dem auf, wofür palaia da ist (läuft immer, erreichbar von
deinem Handy und deinen anderen Tools). Wenn das aber deine Einrichtung ist,
lass Git ganz weg: Das Gedächtnis ist schon ein lokaler Ordner.

1. Such den Ordner des Gedächtnisses. palaia führt jedes Gedächtnis mit
   seinem Ordner in `vaults.yaml` in seinem Datenordner; bei den üblichen
   Einrichtungen ist das `vaults/<name>` in diesem Datenordner. Ein
   Gedächtnis, das du mit der Option **Ordner** angelegt hast, liegt in dem
   Ordner, den du gewählt hast; Einstellungen › Backups nennt ihn ebenfalls.
2. In Obsidian: `Open folder as vault` → wähl diesen Ordner.

Bearbeite nach Belieben — palaia beobachtet den Ordner und indiziert eine
geänderte Notiz innerhalb von Augenblicken neu, und es committet weiterhin
jede Änderung im Hintergrund automatisch nach Git, sodass du denselben
Verlauf zum Durchblättern behältst.

## Gut zu wissen {#good-to-know}

- **Der Zustand des Editors bleibt aus deinem Verlauf.** Die `.gitignore`
  des Gedächtnisses von palaia ignoriert die eigenen Arbeitsbereich-Dateien
  von Obsidian in `.obsidian/` (und `.trash/`), sodass die ständig neu
  geschriebene Konfiguration von Obsidian nie zu einem Commit in deinem
  Gedächtnis-Verlauf wird und nie für eine Notiz gehalten wird, die du
  geschrieben hast.
- **Es ist kein zweites Backup.** Ein Klon auf deinem Laptop ist praktisch,
  aber kein Schutz — ein echtes Backup ist eine getrennte Kopie, die sich
  wiederherstellen lässt. Siehe
  [Sichern & wiederherstellen](/backup-restore/).
- **Formatierung.** palaia und Obsidian nutzen denselben Markdown-Dialekt
  (`[[wikilinks]]`, Tags). Obsidian-eigene Extras werden in Obsidian sauber
  dargestellt; palaia liest das einfache Markdown darunter.
