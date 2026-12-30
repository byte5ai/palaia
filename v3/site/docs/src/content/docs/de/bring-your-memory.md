---
title: Dein bisheriges Gedächtnis mitbringen
description: Hol nach palaia, was deine KI-Apps und Notiz-Apps schon wissen. Am einfachsten bittest du deine KI darum.
translated_from:
  _frontmatter: "5de1c9086a"
  _intro: "a9af8b58c5"
  the-easiest-way-ask-your-ai: "570b09613e"
  what-you-can-count-on: "7a2437a1c5"
  four-ways-in: "c95f0c73ec"
  every-source: "82fd4c14db"
---

Deine KI-Apps und Notiz-Apps wissen schon eine Menge über dich und deine
Arbeit. palaia kann das meiste davon mitnehmen, aus mehreren Tools
gleichzeitig, ohne dort etwas zu ändern.

## Am einfachsten: Frag deine KI {#the-easiest-way-ask-your-ai}

Öffne irgendeine KI-App, die mit palaia verbunden ist, und sag:

> Hol mein altes Gedächtnis nach palaia

Auf Englisch funktioniert „bring my old memory into palaia“ genauso, ebenso
„trae mi memoria antigua a palaia“, „rapatrie mon ancienne mémoire dans
palaia“ und „porta la mia vecchia memoria in palaia“. Die KI fragt, in
welchen Tools dein Gedächtnis lag, wo es ist und in welches
palaia-Gedächtnis es soll, und zeigt dir dann, was hereinkäme, bevor
irgendetwas geschrieben wird. palaia gibt jeder verbundenen KI dafür
dieselbe Anleitung, du musst die Details unten also nicht kennen.

## Worauf du dich verlassen kannst {#what-you-can-count-on}

- **In deinem alten Tool ändert sich nichts.** palaia liest eine Kopie und
  löscht oder bearbeitet nie das Original.
- **Du siehst es zuerst.** Bevor etwas geschrieben wird, bekommst du eine
  Vorschau: wie viele Notizen hereinkämen, was weggelassen wird und warum,
  und ein paar Beispieltitel. Jede Datei, die der Import nicht liest, wird
  ebenfalls aufgeführt (ein versteckter Ordner wie `.obsidian/` als eine
  Zeile). Es wird nichts geschrieben, bis du Ja sagst.
- **Es fragt, wenn es sich nicht sicher ist.** Wenn die Dateien aus mehr
  als einem Tool stammen könnten, etwa eine Notizsammlung, in der auch die
  Gedächtnisdateien von Claude Code liegen, wirst du gefragt, welches du
  meinst, statt dass palaia rät und deine Notizen weglässt.
- **Es fügt nur hinzu.** Notizen landen in einem eigenen Ordner,
  `imported/<source>/`, in dem Gedächtnis, das du gewählt hast. Was sich
  eine Chat-App oder ein Gedächtnisdienst über dich gemerkt hat (claude.ai,
  ChatGPT, Gemini, MemPalace, Mem0, Zep, Supermemory, OpenClaws
  LanceDB-Gedächtnis und andere Gedächtnisdienste), kommt als kurze Einträge
  herein, die auf der Seite Gedächtnisse unter **Einzusortieren** stehen.
  Ein Hintergrundprozess sortiert sie in Notizen ein (siehe [Dein
  Gedächtnis](/memory/)). Dieser Prozess nutzt ein KI-Modell und startet
  deshalb erst, wenn du eines unter **Einstellungen › Modell** wählst (siehe
  [KI-Werkzeuge auf deinem Server](/ai-tools/)); bis dahin bleiben diese
  Einträge unter **Einzusortieren**. Diese Einträge können stattdessen auch
  als fertige Notizen ankommen: Bitte deine KI darum, oder häng auf der
  Kommandozeile `--as note` an.
- **Ein zweiter Durchlauf ist sicher.** Was schon hereingekommen ist, wird
  übersprungen. Du kannst einen Import also wiederholen, nachdem du im alten
  Tool etwas ergänzt hast. Wo das Tool jedem Eintrag eine eigene ID gibt
  (eine Notion-Seite, eine Mem0-Erinnerung, ein Eintrag aus palaia v2),
  erkennt palaia ihn auch, wenn du ihn umbenannt oder verschoben hast, und
  Links darauf führen zu der Notiz, die es schon hat. Eine Notiz ohne
  eigene ID (eine Markdown-Datei, eine Evernote-Notiz) erkennt es nach einem
  Umzug wieder, solange Titel und Text gleich sind. Ein Eintrag, dessen
  Text sich geändert hat, wird nie ein zweites Mal importiert: Die Vorschau
  nennt die Notiz, die du von Hand aktualisieren solltest (bei einem Eintrag, der mit einem früheren
  palaia hereinkam oder dessen Eintrag unter **Einzusortieren** schon
  einsortiert wurde, sagt sie nur, dass er schon importiert ist). Eine
  Seite, die zweimal in einem Export steckt, kommt einmal herein. Notizen
  aus palaia v2 und basic-memory, die mit einem früheren palaia hereinkamen,
  nennt die Vorschau auch, wenn ihr Text in palaia und im alten Tool
  verschieden ist. Eine Notiz aus basic-memory erkennt palaia an ihrer
  Adresse dort (ihrem `permalink`): Hat die sich geändert und hast du die
  Notiz außerdem bearbeitet, kann sie als neue Notiz hereinkommen.
- **Du entscheidest, ob danach aufgeräumt wird.** Bevor der Import etwas
  schreibt, wirst du gefragt, ob palaia das Gedächtnis danach aufräumen
  soll: Doppeltes zusammenführen, die importierten Notizen dort einsortieren,
  wo sie hingehören, und veraltete als überholt markieren, oder das nur
  vorschlagen, damit du entscheidest, oder alles lassen, wie es ist. Es wird
  nichts gelöscht, und jede Änderung lässt sich rückgängig machen (siehe
  [Dein Gedächtnis aufräumen](/tidy-up/)).
- **Deine KI sieht nie ein Passwort oder einen Schlüssel.** Wo ein Tool für
  den Export einen Schlüssel braucht, führst du den Export auf deinem eigenen
  Computer aus, und nur die exportierten Dateien kommen bei palaia an. Oder
  du gibst den Schlüssel selbst auf der Import-Seite ein (siehe unten
  **palaia direkt mit dem alten Tool verbinden**): Dein Hub bewahrt ihn
  verschlüsselt auf, solange er liest, und löscht ihn dann.

## Vier Wege hinein {#four-ways-in}

Deine KI wählt den passenden; du kannst auch selbst einen nehmen.

- **Deine KI liest die Dateien.** Wenn die KI Dateien auf dem Computer
  lesen kann, auf dem dein altes Gedächtnis liegt (Claude Code, Codex,
  Gemini CLI und ähnliche), liest sie sie und schickt sie an palaia. Die
  Sammlung einer Notiz-App oder einen Export, der für einen Durchgang zu
  groß ist, schickt sie in Portionen innerhalb einer Import-Sitzung: palaia
  behandelt sie als einen Import, sodass Links zwischen Notizen weiter
  funktionieren. Der Import läuft auf deinem Hub, auch nachdem der Chat
  vorbei ist.
- **palaia direkt mit dem alten Tool verbinden.** Bei basic-memory brauchst
  du gar keinen Export: Wähl unter **Gedächtnisse › Importieren**
  basic-memory, gib die Adresse ein, die deine KI-App dafür nutzt, und
  wähl **Verbinden und lesen**. Ein Server, den palaia schon kennt, steht
  oben auf der Seite bereit. Wenn es eine Anmeldung verlangt, meldest du dich
  dort an; dein Hub bewahrt die Anmeldung verschlüsselt auf, bis du die
  Verbindung trennst. Nach dem Import fragt palaia, ob sie bleiben soll. palaia liest alle
  Notizen selbst und ändert dort nichts. Die Fakten von MemPalace kommen
  genauso herein. Hindsight, Honcho, Mem0, OpenViking, Roam, Supermemory und
  Zep brauchen statt einer Anmeldung einen Zugangsschlüssel, den du im Tool
  erstellst und neben der Adresse eingibst. Kann palaia nicht alles lesen,
  importiert es nichts und sagt, warum. Läuft der Schlüssel oder deine
  Anmeldung unterwegs ab, gib innerhalb eines Tages einen neuen Schlüssel ein
  oder melde dich neu an: palaia macht dort weiter, wo es aufgehört hat. Solange palaia noch liest, kannst du
  abbrechen: Was bis dahin gelesen ist und der Zugangsschlüssel werden
  entfernt. Dein Hub muss die Adresse erreichen;
  ein Tool, das nur auf deinem Rechner läuft, kommt auf einem der anderen
  Wege herein.
- **Den Export im Dashboard hochladen.** Wenn du deine KI nur im Browser
  oder auf dem Handy nutzt, lade den Export (ein Zip des Ordners oder die
  eine Exportdatei) unter **Gedächtnisse › Importieren** hoch. Du siehst
  dieselbe Vorschau und importierst mit einem Klick (bis zu 8 GB, solange
  dein Hub den Speicherplatz hat). Der Hub importiert selbstständig: Du
  kannst die Seite schließen und bekommst eine Benachrichtigung, wenn er
  fertig ist.
- **Die Kommandozeile auf deinem Hub.** Wenn du auf dem Rechner, auf dem
  palaia läuft, ein Terminal öffnen kannst, zeigt `palaia import <source> <folder, zip or file>
  --vault <memory folder> --dry-run` die Vorschau; führ es ohne `--dry-run`
  noch einmal aus, um zu importieren. Bei der Docker-Installation kopier den
  Export zuerst in den Container: Die
  [Deploy-Anleitung](https://github.com/byte5ai/palaia/blob/main/v3/deploy/README.md#importing-memory-from-another-tool-issue-739)
  zeigt die Schritte.

KI-Apps wie Claude Code legen Dateien mit demselben Namen in mehreren
Ordnern ab: eine `CLAUDE.md` in deinem Home-Ordner und eine in jedem
Projekt. Deine KI schickt sie mit ihrem Pfad ab deinem Home-Ordner, sodass
sie getrennt bleiben; eine von außerhalb deines Home-Ordners behält ihren
vollständigen Pfad. Für das Dashboard oder die Kommandozeile kopier sie
zuerst unter diesen Pfaden in einen Ordner; sonst wird die zweite Datei
eines Namens als schon importiert weggelassen. Die
[Import-Referenz](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md#ai-tools)
sagt, ab welchem Ordner jedes Tool zählt.

Chat-Apps (claude.ai, ChatGPT, Gemini) bieten keinen Download für ihr
Gedächtnis. Deine KI gibt dir eine kurze Bitte, die du in einen neuen Chat
in dieser App einfügst; die Antwort gibst du zurück, und sie geht durch
dieselbe Vorschau. Hast du gerade keine KI zur Hand, wähl die App unter
**Gedächtnisse › Importieren**: Dort kannst du die Bitte kopieren und die
Antwort einfügen.

## Alle Quellen {#every-source}

**Unterstützt**: palaia importiert es heute. **Auf Anfrage**: noch kein
Importer; er wird gebaut, wenn Leute danach fragen. **Kein Weg heraus**: Das
Tool bietet überhaupt keinen Export.

| Quelle | Status | So holst du es herein |
|---|---|---|
| palaia v2 | unterstützt | Der Ordner `.palaia/` deiner v2-Installation. |
| basic-memory | unterstützt | palaia direkt damit verbinden, oder sein Projektordner, standardmäßig `~/basic-memory`. |
| MemPalace-Fakten (sein Wissensgraph) | unterstützt | palaia direkt damit verbinden, oder eine Liste seiner Fakten, die deine KI mit den eigenen Tools von MemPalace erstellt. |
| MemPalace-Schubladen | unterstützt | Der Ordner, den `mempalace export` schreibt. |
| Mem0 | unterstützt | palaia direkt mit dem gehosteten Dienst von Mem0 verbinden, oder eine Liste, die du mit Hilfe deiner KI auf deinem eigenen Computer erstellst, damit dein Schlüssel dort bleibt. |
| Zep | unterstützt | palaia direkt damit verbinden, oder eine Liste, die du mit Hilfe deiner KI auf deinem eigenen Computer mit Zeps eigenen Tools erstellst, damit dein Schlüssel dort bleibt. |
| Graphiti | unterstützt | Eine Liste, erstellt dort, wo deine App läuft, mit Graphitis eigenen Lesefunktionen. |
| Supermemory | unterstützt | palaia direkt damit verbinden, oder eine Liste, die du mit Hilfe deiner KI auf deinem eigenen Computer erstellst, damit dein Schlüssel dort bleibt. |
| OpenClaw-LanceDB-Gedächtnis (Plugin `memory-lancedb`) | unterstützt | Eine Liste, die deine KI mit OpenClaws `openclaw ltm list` auf deinem Computer erstellt, eine Datei pro Agent. |
| OpenClaw-Honcho-Gedächtnis (Plugin `openclaw-honcho`) | unterstützt | Eine Liste, die du mit Hilfe deiner KI auf deinem eigenen Computer erstellst, wie bei Honcho mit Hermes. |
| OpenClaw Standing Intents | unterstützt | Eine Liste, die deine KI aus dem laufenden Gateway von OpenClaw auf deinem Computer erstellt, eine Datei pro Agent; sein Schlüssel bleibt dort. |
| Letta-Agentendatei (`.af`) | unterstützt | Die `.af`-Datei, die Letta exportiert; ihre Gedächtnisblöcke kommen herein, nicht der Chatverlauf. |
| Hermes-Gedächtnisanbieter Honcho | unterstützt | palaia direkt damit verbinden, oder eine Liste, die du mit Hilfe deiner KI auf deinem eigenen Computer erstellst, damit dein Schlüssel dort bleibt. |
| Hermes-Gedächtnisanbieter Hindsight | unterstützt | palaia direkt damit verbinden, oder eine Liste, erstellt mit dem eigenen Kommandozeilen-Tool von Hindsight. |
| Hermes-Gedächtnisanbieter OpenViking | unterstützt | palaia direkt damit verbinden, oder das Paket, das OpenVikings eigenes `ov export` schreibt. |
| Hermes-Gedächtnisanbieter Holographic | unterstützt | Eine Liste, erstellt mit Holographics eigener Gedächtniskarte dort, wo Hermes läuft. |
| Claude Code | unterstützt | Seine Gedächtnis- und Anweisungsdateien in `~/.claude/` und in deinen Projekten. |
| OpenAI Codex | unterstützt | Seine Erinnerungen in `~/.codex/`. |
| Gemini CLI | unterstützt | `GEMINI.md` und seine Erinnerungen in `~/.gemini/`. |
| Cline | unterstützt | Die Memory Bank und die Regeldateien in deinem Projekt. |
| Cursor | unterstützt | Die Regeldateien in deinem Projekt. |
| OpenClaw | unterstützt | Die Gedächtnisdateien des Workspace jedes Agenten, sein memory-wiki und seine Knowledge Vaults, alles unter `~/.openclaw`. |
| Hermes Agent | unterstützt | Seine Gedächtnisdateien in `~/.hermes/memories/`. |
| Letta | unterstützt | Der Gedächtnisordner des Agenten in `~/.letta/agents/`. |
| Windsurf-Regeln | unterstützt | Die Regeldateien, als einfaches Markdown. |
| claude.ai | unterstützt | Seine Antwort auf eine Bitte, die dir deine KI gibt, einmal pro Projekt. |
| ChatGPT | unterstützt | Seine Antwort auf eine Bitte, die dir deine KI gibt. |
| Gemini-App | unterstützt | Ihre Antwort auf eine Bitte, die dir deine KI gibt. |
| GitHub-Copilot-Gedächtnis | kein Weg heraus | — |
| Windsurf-Erinnerungen | kein Weg heraus | — |
| Obsidian | unterstützt | Dein Bibliotheksordner. |
| Logseq | unterstützt | Dein Graph-Ordner. |
| Logseq-DB-Version | unterstützt | Sein Markdown Mirror (Desktop-App: Settings, Markdown Mirror), der Ordner `mirror/markdown/` des Graphen. |
| Foam | unterstützt | Dein Workspace-Ordner. |
| Dendron | unterstützt | Dein Workspace-Ordner. |
| Joplin | unterstützt | Ein Export als Markdown. |
| Joplin JEX | unterstützt | Eine JEX-Datei, in einen Ordner entpackt, oder Joplins RAW-Export. |
| Notion | unterstützt | Notions Export als Markdown & CSV, in einem Import: das Dashboard, die Kommandozeile oder eine Import-Sitzung deiner KI. |
| Evernote | unterstützt | `.enex`-Dateien, exportiert aus der Evernote-Desktop-App. |
| Roam Research | unterstützt | palaia direkt damit verbinden, oder sein JSON-Export. |
| Bear | unterstützt | Ein Bear-Backup (`.bear2bk`): File, Backup Notes. |
| Apple Notes | unterstützt | Der Ordner, den palaias Export-Skript auf deinem Mac schreibt; das Skript gibt dir deine KI. |
| Jeder Markdown-Ordner | unterstützt | Jeder Ordner mit `.md`-Dateien. |

Anhänge (Bilder, PDFs) kommen nicht mit; die Vorschau nennt jeden, der
weggelassen wird. [Für Entwickler](/developers/) und die
[Import-Referenz](https://github.com/byte5ai/palaia/blob/main/v3/docs/import-mappings.md)
sagen genau, was jede Quelle behält und verliert.
