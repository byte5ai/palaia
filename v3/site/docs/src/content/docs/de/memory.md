---
title: Dein Gedächtnis
description: Was eine Notiz eigentlich ist, wie aus etwas, das du sagst, eine wird, und wie du selbst darin stöberst.
translated_from:
  _frontmatter: "99e5354839"
  _intro: "1807753f9d"
  notes-are-files: "07ffaeb3c6"
  open-them-in-your-own-editor-today: "ae1d4ad927"
  manage-your-notes: "a5a415bca3"
  how-something-you-say-becomes-a-note: "20ebe44cc0"
  when-a-new-note-looks-like-an-old-one: "0d2acaa0d1"
  when-a-note-has-a-known-problem: "429209c557"
  finding-things-again: "ac46b4e61c"
  is-your-ai-tool-actually-using-it: "95e8788bd6"
  more-than-one-memory: "4f074dedfa"
  a-temporary-memory-for-one-task: "9fff55769a"
  starting-from-something-instead-of-nothing: "a450daa089"
---

Alles, was palaia speichert, ist eine einfache Textdatei auf deinem Rechner —
nichts liegt nur in einer Datenbank, für die du spezielle Software bräuchtest.
Diese Seite erklärt, was dabei wirklich passiert, in der Reihenfolge, in der
es passiert.

## Notizen sind Dateien {#notes-are-files}

Eine Notiz ist ein kurzes Dokument: ein Titel, ein Text, ein paar Tags und
ein Ordner, in dem sie liegt. Öffne eine in einem beliebigen Texteditor, und
du erkennst sie sofort — sie liest sich wie eine gepflegte Wiki-Seite, nicht
wie eine Zeile in einer Tabelle. Jede Änderung an jeder Notiz wird
festgehalten, so wie bei Quellcode, sodass du genau sehen kannst, was sich
wann geändert hat, und nichts wird je stillschweigend überschrieben.

Notizen können aufeinander verweisen — „siehe auch“-Links im Text —, sodass
zusammengehörige Gedanken verbunden bleiben, ohne dass eine Ordnerstruktur
jede mögliche Beziehung abbilden muss. Die Seite **Gedächtnisse** im
Dashboard zeigt eine Notiz zusammen mit den paar anderen, mit denen sie
direkt verbunden ist, sodass du einem Faden folgen kannst, ohne dich in
allem anderen zu verlieren, was je gespeichert wurde.

## Öffne sie in deinem eigenen Editor, schon heute {#open-them-in-your-own-editor-today}

Weil ein Gedächtnis nur ein Ordner mit Markdown-Dateien ist, kannst du eine
Notiz-App direkt darauf ansetzen — Obsidian öffnet den Ordner als
funktionierenden Vault, ohne Export, ohne Umwandlung und ohne Plugin, und die
Links zwischen den Notizen leuchten in seinem Graphen auf wie in jedem
anderen Vault. Jeder andere Markdown-Editor funktioniert genauso; ein
einfacher Texteditor auch, und `grep` ebenso.

Zwei Dinge solltest du dabei wissen:

- **Bearbeite nach Belieben.** palaia beobachtet den Ordner, sodass eine
  Notiz, die du in Obsidian änderst, innerhalb von Augenblicken übernommen
  und durchsuchbar ist — du bearbeitest keine Kopie.
- **Es ist kein zweites Backup.** Den Ordner aus einer anderen App zu lesen
  ist praktisch, aber kein Schutz: Derselbe Festplattenausfall trifft beides.
  Nutze dafür [Sichern & wiederherstellen](/backup-restore/).

Der Ordner liegt dort, wo dein Hub seine Daten aufbewahrt: bei den üblichen
Einrichtungen `vaults/<name>` darin (`/data/vaults/<name>` in Docker).
`vaults.yaml` im Datenordner führt jedes Gedächtnis mit seinem Ordner auf.

Die vollständige Einrichtung — eine Kopie zum Lesen über Git, wenn der Hub
auf einem eigenen Gerät läuft (der Normalfall), oder Obsidian direkt auf den
Ordner richten, wenn palaia auf deinem eigenen Rechner läuft — findest du
unter [In Obsidian bearbeiten](/edit-in-obsidian/).

## Deine Notizen verwalten {#manage-your-notes}

**Gedächtnisse › Durchsuchen** zeigt die Ordner eines Gedächtnisses mit der
Zahl ihrer Notizen und daneben die Notizen des gewählten Ordners. Klick auf
eine Spalte, um zu sortieren, oder grenze die Liste nach Typ und Tag ein.
Hake eine Notiz an, mehrere hintereinander (mit gedrückter Umschalttaste)
oder alle, und wähle **Verschieben** oder **Löschen**. In einer geöffneten
Notiz gibt es dieselben zwei Knöpfe.
Links in anderen Notizen folgen einer verschobenen Notiz.

Eine gelöschte Notiz verschwindet sofort aus dem Gedächtnis und aus jeder
Suche. Im Dashboard lässt sie sich nicht zurückholen.

**Gedächtnis leeren** unter den Ordnern löscht alles in einem Gedächtnis auf
einmal: alle Notizen, ihren Verlauf und den Suchindex. Danach wird das
Gedächtnis unter demselben Namen neu angelegt, und deine KI-Apps bleiben
verbunden. Zur Bestätigung gibst du den Namen ein. So wiederholst du einen
Import von vorn. Ein Gedächtnis in einem eigenen Ordner oder eines, das in
ein Git-Repository übertragen wird, lässt sich so nicht leeren.

## Wie aus etwas, das du sagst, eine Notiz wird {#how-something-you-say-becomes-a-note}

Wenn eine verbundene KI-App etwas für dich speichert — eine Entscheidung,
eine Korrektur, ein Detail, das sich zu behalten lohnt —, schreibt sie nicht
direkt eine fertige Notiz. Sie legt einen kurzen, strukturierten Eintrag ab:
worum es geht, warum es sich zu behalten lohnt, den eigentlichen Inhalt und
woher es kommt. Stell dir das als Stapel schneller, ungeprüfter Einträge vor,
nicht als fertiges Dokument.

Ein Hintergrundprozess liest diesen Stapel und macht eins von zwei Dingen.
Er nutzt ein KI-Modell, startet also erst, wenn du unter
**Einstellungen › Modell** eins auswählst: ein KI-Werkzeug, das auf deinem
palaia-Server mit deinem eigenen Tarif angemeldet ist, oder einen API-Schlüssel
(siehe [KI-Werkzeuge auf deinem Server](/ai-tools/)). Bis dahin warten die
Einträge unter **Einzusortieren** in den Gedächtnissen. Wenn er läuft, dann:

- **sortiert er den Eintrag selbst ein**, wenn die Aufgabe einfach ist: eine
  neue Notiz anlegen oder ein neues Detail zu einer Notiz hinzufügen, die es
  schon gibt. Das passiert, ohne dass er dich etwas fragt.
- **schlägt er eine Änderung vor, statt sie zu machen**, sobald die Aufgabe
  etwas Bestehendes stärker berühren würde — zwei Notizen zusammenführen,
  eine umbenennen, eine veraltete in den Ruhestand schicken. So etwas passiert
  nie automatisch. Du siehst den Vorschlag und nimmst ihn selbst an oder
  lehnst ihn ab — im Dashboard unter **Gedächtnisse › Zu prüfen** oder in der
  Prüfansicht, die dir deine KI-App zeigen kann.

Diese Aufteilung ist Absicht: Etwas Neues hinzuzufügen ist risikoarm und
passiert ständig, also bleibt es automatisch; etwas Bestehendes zu ändern
kann Informationen verlieren, wenn es schiefgeht, also entscheidet dabei
jedes Mal ein Mensch mit.

![Ein Vorschlag unter Zu prüfen: palaia will zwei Notizen zusammenführen und zeigt, warum; darunter Genehmigen und Ablehnen](./images/memory-review.webp)

### Wenn eine neue Notiz wie eine alte aussieht {#when-a-new-note-looks-like-an-old-one}

Wissen veraltet leise: Eine KI-App speichert „der Health-Check liefert 404“,
während eine ältere Notiz noch „liefert 200“ sagt, und von da an kommen beide
Antworten zurück, wenn jemand fragt. Um diesen Moment abzufangen, vergleicht
palaia jede neue Notiz mit dem, was schon in deinem Gedächtnis steht. Wenn
eine fast dasselbe bedeutet, bekommt die KI-App zusammen mit der Bestätigung
„gespeichert“ einen kurzen Hinweis, der die bestehende Notiz nennt — so kann
es diese Notiz aktualisieren, statt zwei Fassungen nebeneinander zu behalten.

Die neue Notiz wird so oder so gespeichert; der Hinweis ist ein Rat, keine
Sperre. Er funktioniert erst, wenn die Suche nach Bedeutung läuft (siehe
unten), und er kann eine Aktualisierung nicht von einer Notiz unterscheiden,
die bloß genauso geschrieben ist, etwa zwei Protokolle vom wöchentlichen
Meeting — deshalb spricht er von *möglicher* Überschneidung. Wie nah als
„fast dasselbe“ gilt, oder ob die Prüfung ganz aus ist, stellst du in
`config.yaml` auf dem Rechner ein, auf dem palaia läuft:

```yaml
nudges:
  similar_note_check: true
  similar_note_threshold: 0.7   # 0.5-1.0; higher = fewer, surer warnings
```

### Wenn eine Notiz ein bekanntes Problem hat {#when-a-note-has-a-known-problem}

Manche Probleme einer Notiz sieht man ihrem Text nicht an. Ein Link kann noch
den alten Namen einer inzwischen umbenannten Notiz nutzen, zwei Notizen
können dieselbe Adresse beanspruchen, oder eine Datei in einer alten
Textkodierung lässt sich über palaia nicht bearbeiten. Der Hub prüft dein
Gedächtnis bei jedem Start einmal auf solche Fälle. Liest eine KI-App dann
eine dieser Notizen, bekommt sie einen einzeiligen Hinweis, was als Nächstes
zu tun ist: den Link reparieren (und in welcher Zeile) oder die Änderung in
eine neue Notiz schreiben, statt zu bearbeiten.

Bevor der Hinweis erscheint, gleicht palaia ihn mit dem aktuellen Stand
deines Gedächtnisses ab — ein Link, den inzwischen jemand repariert hat, oder
eine doppelte Adresse, die aufgelöst wurde, wird nicht erwähnt —, und sobald
sich eine Notiz ändert, vergisst palaia, was es über sie wusste. Probleme,
die nach dem Start des Hubs entstehen, tauchen nach dem nächsten Neustart
auf. Für die vollständige Prüfung führ `palaia doctor` aus (siehe
[Fehlerbehebung](/troubleshooting/)).

## Dinge wiederfinden {#finding-things-again}

Die Suchleiste im Dashboard sucht sowohl nach den Wörtern, die du tippst, als
auch nach Notizen, die ungefähr dasselbe bedeuten, auch wenn sie anders
formuliert sind — so kann „Deploy-Ablauf“ eine Notiz mit dem Titel
„Release-Checkliste“ finden, wenn die die Frage tatsächlich beantwortet.
Dieselbe Suche nutzt eine KI-App, wenn sie dein Gedächtnis prüft, bevor sie für
dich etwas beantwortet; wie das aus Sicht der KI aussieht, zeigt
[Dein erstes gemeinsames Gedächtnis](/first-shared-memory/).

Die Suche nach Bedeutung braucht ein kleines Modell (etwa 90 MB). palaia lädt
es einmal herunter, wenn es zum ersten Mal gebraucht wird, in seinen eigenen
Datenordner (`/data/models` bei der Docker-Installation), und lädt es nach
jedem Neustart von dort. Solange das Modell nicht da ist, zum Beispiel wenn
der Rechner kein Internet hat, findet die Suche Notizen nur über ihre Wörter
und sagt das auch.

Der Anfang eines Wortes genügt, und eine Notiz, die keines deiner Wörter
enthält, ist in der Liste mit **Ähnlicher Inhalt** gekennzeichnet. Solange
palaia nach einem Update seine Suche neu aufbaut, findet es Notizen nur über
ihre Wörter.

Um alle Gedächtnisse auf einmal zu durchsuchen, drück irgendwo im Dashboard
Strg+K (⌘K auf einem Mac) oder `/`, oder nutze das Suchfeld oben in der
Seitenleiste. Tipp ein paar Buchstaben und wähl eine Notiz: Sie öffnet sich
in ihrem Gedächtnis. Über dasselbe Feld kommst du auch zu jeder Seite des
Dashboards.

Wenn eine KI-App etwas nachschlägt und mehrere Notizen etwa gleich gut
passen, kommen die zuerst, die deine Tools immer wieder abrufen — und eine
Notiz, nach der seit Monaten niemand gefragt hat, gibt diesen Platz langsam
wieder ab. Dafür wird nichts gelöscht oder verschoben: Es ändert nur die
Reihenfolge ähnlich guter Treffer, nie, ob eine Notiz überhaupt gefunden
werden kann.

## Nutzt deine KI-App es wirklich? {#is-your-ai-tool-actually-using-it}

Die Seite **KI-Apps** im Dashboard zeigt für jede KI-App, wie oft sie in den
letzten sieben Tagen etwas nachgeschlagen und wie oft sie etwas gespeichert
hat. Sie sagt auch, wie viele ihrer Sitzungen gespeichert haben, bevor sie
irgendetwas nachgeschlagen haben — das Zeichen für ein Tool, das schreibt,
ohne zu lesen, was schon da ist. Gespeichert werden nur Zahlen, nie, wonach
gesucht oder was gespeichert wurde, und sie überstehen einen Neustart des
Hubs.

Eine KI-App, die unsicher ist, ob sie dein Gedächtnis erreicht, kann den Hub
direkt fragen: Jede Verbindung hat eine Statusabfrage, die die Gedächtnisse
auflistet, die sie lesen und beschreiben darf.

## Mehr als ein Gedächtnis {#more-than-one-memory}

Du kannst getrennte Gedächtnisse haben — Arbeit und Privates ist die übliche
Aufteilung — und pro KI-App oder pro Verbindung festlegen, welches sie sehen
kann. Sie bleiben wirklich getrennt: Nichts wandert von selbst vom einen ins
andere. Wie du das einrichtest, steht unter [Tool-Sets & Zugang](/access/).

## Ein temporäres Gedächtnis für eine Aufgabe {#a-temporary-memory-for-one-task}

Manche Arbeit braucht viel Lesestoff, der nur kurz nützlich ist: Recherche
für eine Reise, die Quellen hinter einem Bericht, der Hintergrund für eine
Umstellung. All das in dein Alltags-Gedächtnis zu packen, würde die Dinge
verschütten, die du wirklich behalten willst. Gib der Aufgabe stattdessen ein
eigenes Gedächtnis — ein temporäres:

1. **Leg es an**, wenn du willst, mit einem Enddatum. Deine KI-Apps sehen es
   als eigenes Gedächtnis mit eigenem Namen, sodass ihre Suchen darin bei der
   Aufgabe bleiben und sich nie mit deinen Alltagsnotizen mischen.
2. **Arbeite darin.** Bitte deine KI-App, die Quellen und Notizen für die
   Aufgabe dort zu sammeln und daraus zu antworten.
3. **Behalte, was zählt.** Wenn die Aufgabe erledigt ist, wähl die paar
   Notizen aus, die sich zu behalten lohnen, und kopier sie in dein
   Alltags-Gedächtnis. Sie kommen mit Titeln, Tags und Links an; gibt es dort
   schon eine Notiz mit demselben Namen, wird nichts kopiert, und du erfährst,
   welche kollidiert.
4. **Schließ es.** Beim Schließen wird das temporäre Gedächtnis jeder KI-App
   entzogen, und sein Ordner wandert in ein Archiv neben den Daten deines
   Hubs. Nichts wird gelöscht — du kannst den archivierten Ordner weiter
   öffnen oder ihn selbst löschen, wenn du sicher bist.

Wenn das Enddatum verstreicht, passiert nichts von selbst: Das Gedächtnis
funktioniert weiter, und der Health-Check des Hubs führt es als überfällig,
bis du es schließt. Nur ein temporäres Gedächtnis lässt sich so schließen;
deine Alltags-Gedächtnisse werden dadurch nie entzogen.

Alles davon passiert auf der Seite **Gedächtnisse** im Dashboard:

- **Leg eins an** mit **Neues temporäres Gedächtnis** neben der
  Gedächtnis-Auswahl: ein Name (er wird Teil der Tool-Namen, die deine
  KI-Apps sehen), wofür es ist und in wie vielen Tagen es fällig ist.
- **Wähl es** in der Gedächtnis-Auswahl aus. Ein Banner über seinen Notizen
  sagt, wann es fällig ist oder dass es überfällig ist.
- **Notizen behalten …** listet seine Notizen auf: Hak die an, die sich zu
  behalten lohnen, wähl das Alltags-Gedächtnis, in das sie kopiert werden
  sollen, und kopier sie.
- **Schließen …** bittet dich, den Namen des Gedächtnisses einzutippen, und
  schließt es dann.

## Mit etwas anfangen statt mit nichts {#starting-from-something-instead-of-nothing}

Wenn du von einer bestehenden Einrichtung umziehst, statt leer anzufangen,
kann palaia mitnehmen, was du hast: deine alten palaia-Notizen, deine
basic-memory-Notizen, die Gedächtnis- und Regeldateien von Claude Code,
Codex, Gemini CLI, Cline, Cursor, Windsurf, OpenClaw, Hermes Agent, Letta und
MemPalace, was claude.ai, ChatGPT und Gemini sich über dich gemerkt haben,
was die Gedächtnis-Dienste Mem0, Zep, Graphiti, Supermemory, Honcho,
Hindsight, OpenViking und Holographic enthalten, die Notizen aus Obsidian,
Logseq, Foam, Dendron, Joplin, Notion, Evernote, Roam Research, Bear und
Apple Notes oder einen beliebigen Ordner mit Markdown-Dateien, jeweils mit
Titeln, Tags, Links zwischen den Notizen und ihren ursprünglichen Daten. Am
einfachsten bittest du eine verbundene KI: „Hol mein altes Gedächtnis nach
palaia“. Sie fragt, wo dein Gedächtnis liegt, zeigt dir, was sie anlegen
würde und was sie nicht übernehmen kann, und importiert erst, wenn du es
freigibst. Im alten Tool ändert sich nichts.
[Dein bisheriges Gedächtnis mitbringen](/bring-your-memory/) listet jede
Quelle mit ihrem Stand und die drei Wege: deine KI-App, das Dashboard
(**Gedächtnisse › Importieren**, mit einem ZIP des Ordners oder der
Exportdatei) oder die Kommandozeile auf dem Rechner, auf dem dein Hub läuft
(`palaia import auto <folder> --vault <memory folder> --dry-run`, um nur
zu berichten, ohne `--dry-run`, um zu importieren).
[Für Entwickler](/developers/) hat die technischen Einzelheiten zum
Dateiformat selbst, für alle, die direkt dagegen skripten wollen.

Eine Grenze gilt für jede Notiz, ob importiert oder geschrieben: Der Block
mit Feldern am Anfang einer Notiz darf höchstens 256 KB groß und nicht zu
tief verschachtelt sein, sonst könnte palaia die Notiz nicht wieder lesen.
Ein Import meldet eine solche Datei als defekt und lässt sie weg, und eine
Notiz, die eine KI-App so speichert oder bearbeitet, wird mit einem Hinweis
abgelehnt, was zu korrigieren ist, sodass die Notiz bleibt, wie sie war.
