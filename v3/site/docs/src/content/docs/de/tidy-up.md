---
title: Dein Gedächtnis aufräumen
description: Wie palaia Doppeltes zusammenführt, importierte Notizen einsortiert und veraltete markiert, was es nie tut und wie du es rückgängig machst.
translated_from:
  _frontmatter: "654c47ad92"
  _intro: "62b9e08533"
  you-decide-per-memory: "64f98e216b"
  what-a-run-does: "658e0600c8"
  what-it-never-does: "845504508a"
  the-journal-and-undo: "9e578bc1d5"
  which-model-and-what-it-costs: "47de214ea9"
---

Ein Gedächtnis franst mit der Zeit aus. Dieselbe Tatsache steht in drei
Notizen, importierte Notizen bleiben in `imported/<source>/` liegen statt
dort, wo sie hingehören, und eine alte Notiz sagt etwas, dem eine neuere
widerspricht. palaia kann das für dich aufräumen. Es tut das aber erst,
wenn du für jedes Gedächtnis gesagt hast, ob und wie.

## Du entscheidest, für jedes Gedächtnis {#you-decide-per-memory}

palaia fragt an vier Stellen und ändert nichts, bis du geantwortet hast:

- wenn du palaia einrichtest (der Schritt **Wann aufräumen**),
- in der Übersicht: Ohne Modell sagt sie, dass palaia noch nicht aufräumt,
  mit **Einrichten** (öffnet **Aufräumen einrichten**) und **Nicht
  aufräumen**; nach dieser Antwort sagt sie nichts mehr. Mit Modell nennt
  sie jedes Gedächtnis, für das noch nicht feststeht, wann aufgeräumt wird,
  und führt zu diesem Schritt. Gedächtnisse, die palaia nur lesen kann,
  zählen nie mit,
- vor jedem Import (auf der Import-Seite im Dashboard, bei deiner KI im
  Chat oder mit `palaia import` auf der Kommandozeile),
- jederzeit unter **Gedächtnisse › Aufräumen**.

Es gibt drei Antworten:

| Antwort | Was passiert |
|---|---|
| **Nicht aufräumen** | palaia ändert deine Notizen nie von selbst. |
| **Änderungen vorschlagen, ich entscheide** | palaia schlägt vor, was zu tun ist; jeder Vorschlag wartet unter **Gedächtnisse › Zu prüfen**, bis du ihn annimmst oder ablehnst. |
| **Automatisch aufräumen** | palaia nimmt die Änderungen selbst vor und listet jede davon im Journal auf, wo du sie rückgängig machen kannst. |

Du wählst auch, wann: nach jedem Import in das Gedächtnis, jeden Tag oder
jede Woche zu einer Uhrzeit deiner Wahl, oder nur, wenn du auf **Jetzt
aufräumen** klickst. Auch deine KI kann einen Lauf starten, wenn du sie
darum bittest (`<memory>_memory_consolidate_run`), und auf der
Kommandozeile tut `palaia consolidate <memory>` dasselbe.

Die Zeiten gelten in der Zeitzone, die unter **Einstellungen › Zeitzone**
gewählt ist (ohne Wahl in der deines palaia-Servers), und folgen der Sommerzeit.
Steht ein Lauf an, während noch ein Import in das Gedächtnis läuft, wartet er
darauf, und zuerst zählt deine Antwort für diesen Import: Bei „Nicht
aufräumen“ bricht der wartende Lauf ab, bei „Änderungen vorschlagen, ich
entscheide“ macht er nur Vorschläge. Läuft der Import nach sechs Stunden
immer noch, bricht der Lauf ab, ohne etwas zu ändern.

## Was ein Lauf tut {#what-a-run-does}

palaia sucht nach Notizen, die zusammengehören: exakte Doppel, Notizen mit
demselben Titel, Notizen mit sehr ähnlichem Inhalt, Notizen, die noch unter
`imported/` liegen, und Links, die ins Leere führen. Es schaut sich nur
Notizen an, die sich seit dem letzten Lauf geändert haben. Ein Lauf über ein
Gedächtnis, das sich nicht geändert hat, kostet also nichts.

Für jede Gruppe beurteilt ein KI-Modell, was zu tun ist. Es kann
vorschlagen:

- zwei Notizen zu einer **zusammenzuführen** (jede Tatsache und jeder Link
  aus beiden bleibt erhalten),
- eine Notiz in den Ordner zu **verschieben**, in den sie gehört,
- eine Notiz **umzubenennen**,
- einer Notiz eine fehlende Zeile **hinzuzufügen**,
- den Text einer Notiz **neu zu schreiben**, solange jede Tatsache, jeder
  Link und jede Quelle bleibt; von selbst ordnet palaia nur um und ergänzt,
  ein Neuschreiben, bei dem Text wegfällt, ist immer ein Vorschlag, den du
  annehmen musst,
- eine Notiz als **überholt** durch eine neuere **zu markieren**.

Das Modell liest nur; es kann nichts schreiben. palaia prüft jeden Vorschlag
mit festem Programmcode, bevor es eine Notiz ändert, und lehnt ihn ab, wenn
dabei eine Tatsache, ein Link oder eine Quelle verloren ginge, ein Link auf
die Notiz kaputtginge, etwas außerhalb der Gruppe berührt würde oder er in
`inbox/`, `review/` oder `meta/` landen würde. Was das Modell in Ruhe lässt,
dazu wird es erst wieder gefragt, wenn sich eine dieser Notizen ändert.

## Was es nie tut {#what-it-never-does}

- **Es löscht nie eine Notiz.** Eine zusammengeführte oder veraltete Notiz
  wird als `superseded` markiert und wandert nach `archive/`, mit einem Link
  auf die Notiz, die sie ersetzt. Links auf die alte Notiz funktionieren
  weiter.
- **Es fasst keine Notizen an, die du selbst geschrieben hast.** Eine Notiz,
  die zuletzt ein Mensch bearbeitet hat, bleibt, wie sie ist, außer du
  erlaubst es unter **Gedächtnisse › Aufräumen**. Dazu zählen auch
  Änderungen, die du selbst mit git committest: Nur eine Notiz, die palaia
  selbst zuletzt geändert hat, zählt als palaias. Eine Notiz mit der Zeile
  `consolidation: locked` im Kopf wird nie geändert.
- **Es fasst keine kurzen Einträge an, die noch auf das Einsortieren
  warten.** Einträge unter **Einzusortieren** sortiert palaias
  Hintergrundprozess ein, siehe [Dein Gedächtnis](/memory/).
- **Es macht höchstens 50 Änderungen pro Lauf** (einstellbar von 1 bis 500)
  und fragt das Modell zu höchstens 200 Gruppen, oder zu so vielen, wie du
  Änderungen erlaubst, wenn das mehr sind. Der Rest wartet auf den nächsten
  Lauf, auch eine Gruppe, deren Änderungen nicht mehr in den Rest eines
  Laufs passen.
- **Es überschreibt nie eine neuere Änderung.** Ändern du oder eine deiner
  Apps eine Notiz, während palaia sie ansieht, lässt palaia die Notiz in
  Ruhe und schaut beim nächsten Mal wieder hin. Ein Vorschlag, den du später
  annimmst, wird nicht angewendet, wenn sich eine seiner Notizen inzwischen
  geändert hat.

## Das Journal und Rückgängigmachen {#the-journal-and-undo}

Jeder Lauf erscheint im Journal unter **Gedächtnisse › Aufräumen**, der
neueste zuerst, und nennt, wie viele Gruppen palaia angesehen hat und wie
viele beim nächsten Mal folgen. Hat ein Lauf etwas geändert, steht er auch
als Notiz in `meta/consolidation/`. **Details anzeigen** listet jede Änderung
und was unverändert blieb, beides mit der Begründung des Modells. **Diese
Änderung rückgängig machen** nimmt eine Änderung zurück, **Alle diese
Änderungen rückgängig machen** den ganzen Lauf.

palaia macht eine Änderung nur rückgängig, wenn seitdem niemand die Notiz
bearbeitet hat. Haben du oder eine KI-App sie danach geändert, wird das
Rückgängigmachen abgelehnt, und du erfährst, welche spätere Änderung im Weg
steht. So geht nichts verloren, was du später gemacht hast. Das
Rückgängigmachen stellt jede Notiz genau so wieder her, wie sie war, samt den
Kommentaren in ihrem Kopf, und es stellt entweder alle Notizen einer Änderung
wieder her oder keine.

## Welches Modell, und was es kostet {#which-model-and-what-it-costs}

Ein Lauf nutzt das Modell, das du unter **Einstellungen › Modell** gewählt
hast (siehe [KI-Werkzeuge auf deinem Server](/ai-tools/)); ein Gedächtnis
kann auch ein eigenes Modell nutzen. Ohne Modell wird nichts aufgeräumt,
egal was du geantwortet hast. Mit einem API-Schlüssel gilt das monatliche
Ausgabenlimit, das du dort festlegst: Ist es erreicht, pausieren die Läufe
bis zum nächsten Monat, und das Journal sagt das. Jede Gruppe von Notizen
ist ein kurzer Modellaufruf; ein unverändertes Gedächtnis macht keinen.

Kann das gewählte Modell nicht arbeiten (das KI-Werkzeug ist abgemeldet oder
nicht mehr installiert, palaia kann es auf diesem Server nicht sicher
ausführen, oder der API-Schlüssel hat sein Monatslimit erreicht), steht auf
der Übersicht **palaia kann gerade nicht aufräumen**, mit **Beheben**.
