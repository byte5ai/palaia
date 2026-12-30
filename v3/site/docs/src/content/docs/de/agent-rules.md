---
title: Agent-Regeln
description: Schreib die Regeln, an die sich deine KI-Agenten halten müssen, einmal in palaia. Jede App bekommt sie zu Beginn jeder Sitzung, und deine Dateien AGENTS.md und CLAUDE.md bleiben auf jedem Computer synchron.
translated_from:
  _frontmatter: "d1e61164f6"
  _intro: "23e0e9d05f"
  what-palaia-promises: "d40d1e8eef"
  write-your-rules: "ff254554a4"
  how-each-app-gets-them: "a7279c5762"
  keep-agentsmd-and-claudemd-in-sync: "132f4af6b0"
  hooks-for-every-app: "635609a053"
  set-up-a-computer: "444570c954"
  let-your-ai-manage-the-rules: "bcc5a300be"
---

Du sagst deinen KI-Agenten immer wieder dasselbe: Commit-Nachrichten auf
Englisch, nie auf main pushen, die Tests laufen lassen, bevor sie sagen, sie
seien fertig. Mit **Agent-Regeln** schreibst du sie einmal, im Dashboard von
palaia. Jede KI-App, die du verbindest, bekommt sie zu Beginn jeder Sitzung,
ohne dass du sie darum bitten musst. Auch die Anweisungsdateien, die deine
Apps lesen, wie `AGENTS.md`, `CLAUDE.md` und `GEMINI.md`, werden in palaia
geschrieben und auf jedem Computer gleich gehalten.

## Was palaia verspricht {#what-palaia-promises}

- **Nur du änderst eine Regel.** Eine Regel, ein Agententext oder ein Hook
  lässt sich nur mit deiner Dashboard-Anmeldung ändern, oder mit einem
  Admin-Tool, das dir vorher genau zeigt, was sich ändern wird. Ein Agent
  kann seine Regeln lesen, aber nicht schreiben.
- **Jede Änderung ist eine Version.** Jede Regel und jeder Text behält
  seinen Verlauf, mit dem, der sie geändert hat, und dem Zeitpunkt, und du
  kannst zu jeder Version zurückgehen.
- **Jede App bekommt ihre Regeln einmal pro Sitzung**, so, wie diese App sie
  tatsächlich liest, und nie mehr, als sie auf einmal aufnimmt. palaia prüft
  jede Änderung gegen diese Grenze und sagt dir, bei welcher App und
  welchem Projekt sie überschritten würde.
- **Dein eigener Text bleibt deiner.** In einer Anweisungsdatei schreibt
  palaia nur innerhalb seines eigenen markierten Blocks. Was du darum herum
  geschrieben hast, wird nie angerührt, und wenn du den Block von palaia von
  Hand änderst, meldet palaia das und lässt ihn so, wie er ist, bis du
  entscheidest.
- **Auf einem Computer passiert nichts, bevor du ihn dort eingerichtet
  hast.** palaia ändert keine Datei und fügt keinen Hook hinzu, bevor du
  `palaia agents setup` auf diesem Computer ausgeführt hast, und du kannst
  es pro Computer jederzeit stoppen.

## Schreib deine Regeln {#write-your-rules}

Öffne **Agent-Regeln** im Dashboard. Eine Regel ist eine Anweisung mit bis
zu 1.000 Zeichen. Für jede legst du fest:

- **Für welche Apps**: jede App oder nur einige (zum Beispiel nur Codex).
- **Für welches Projekt**: jedes Projekt oder eines. Ein Projekt ist ein
  Repository, erkannt an seinem Git-Remote oder, wenn es keinen hat, an
  seinem Ordner. Deine Projekte fügst du auf dem Tab **Projekte** hinzu.
- **Immer oder in einer Situation**: Eine *Immer*-Regel wird ganz gesendet.
  Eine *Situations*-Regel besteht aus einer Zeile, sagt, wann sie gilt und
  was zuerst im Gedächtnis von palaia nachzuschlagen ist, zum Beispiel „Vor
  einem Release: die Release-Checkliste nachschlagen“. Nutze sie für lange
  Abläufe: Sie bleiben in deinem Gedächtnis, und der Agent liest sie, wenn
  er sie braucht.
- **Einen Grund und ein Prüfdatum**, wenn du magst. Eine Regel, deren
  Prüfdatum verstrichen ist, wird auf der Seite markiert.

Wenn zwei Regeln sich widersprechen, gewinnt die speziellere: Eine Regel
für ein Projekt in einer App kommt nach einer Regel für jede App, und der
Agent liest sie zuletzt. Eine Regel kann auch eine weniger spezielle
**ersetzen**: „Antworte auf Deutsch“ für ein Projekt kann dort „Antworte auf
Englisch“ ersetzen, während jedes andere Projekt die allgemeine Regel
behält.

Hast du schon Regeln in einer Datei? Füg sie unter **Aus Text importieren** ein:
palaia macht aus jedem Aufzählungspunkt oder Absatz eine Regel, zeigt dir
die Liste und fügt sie erst hinzu, wenn du bestätigst.

Die Vorschau auf der Seite zeigt genau, was eine App für ein Projekt
bekommt und wie lang es ist.

## Wie jede App sie bekommt {#how-each-app-gets-them}

| App | So kommen die Regeln an |
|---|---|
| Claude Code | zu Sitzungsbeginn über seinen Hook (oder in `CLAUDE.md`, wenn du das lieber magst) |
| Codex | zu Sitzungsbeginn über seinen Hook (oder in `AGENTS.md`) |
| Gemini CLI | zu Sitzungsbeginn über seinen Hook (oder in `GEMINI.md`) |
| Antigravity | zu Sitzungsbeginn über seinen Hook (oder in `GEMINI.md` oder `AGENTS.md`) |
| Claude Desktop, claude.ai, ChatGPT, Grok, LM Studio und andere Verbindungen | eine kurze Zusammenfassung der allgemeinen Regeln in den Anweisungen des Servers und jede zutreffende Regel mit dem Tool `rules_briefing` |

Die ersten vier Apps laufen auf deinem Computer und brauchen dort das
Programm `palaia` (siehe unten). Die anderen lesen keine Dateien auf deinem
Computer. Für sie gibt es zwei Wege:

- **Eine kurze Zusammenfassung beim Verbinden.** Die Anweisungen, die palaia
  dann schickt, enthalten deine *Immer*-Regeln für jede App und jedes
  Projekt, so viele wie hineinpassen, und bitten den Agenten, den Rest
  abzurufen. Du kannst das auf dem Tab **So bekommt jede App die Regeln** mit **Die Regeln für jede
  App senden, wenn sich eine KI-App verbindet** ausschalten; dann enthalten
  die Anweisungen keine Regeln.
- **Das Tool `rules_briefing`.** Es liefert jede zutreffende Regel, auch die
  für Situationen und die für eine App oder ein Projekt.

Ob eine App den Anweisungen des Servers folgt, entscheidet die App.

Startet ein Agent trotzdem ohne seine Regeln, sag es ihm einmal: „Hol dir
deine Regeln von palaia.“ Der palaia-Skill sagt ihm dasselbe.

## AGENTS.md und CLAUDE.md synchron halten {#keep-agentsmd-and-claudemd-in-sync}

Auf dem Tab **Agent-Dateien** schreibst du einen **globalen Agententext**,
für jede Sitzung, und auf dem Tab **Projekte** einen Text pro Projekt, jeweils bis zu 8.000 Zeichen. Auf
jedem Computer, den du einrichtest, schreibt palaia sie in die Dateien, die
jede App liest:

| App | Für jede Sitzung | In einem registrierten Projekt |
|---|---|---|
| Claude Code | `~/.claude/CLAUDE.md` | `CLAUDE.local.md` |
| Codex | `~/.codex/AGENTS.md` | `AGENTS.md` |
| Gemini CLI | `~/.gemini/GEMINI.md` | `GEMINI.md` |
| Antigravity | `~/.gemini/GEMINI.md` oder `~/.gemini/AGENTS.md` | `AGENTS.md` oder `GEMINI.md` |

Der Text von palaia steht zwischen zwei Markierungszeilen:

```
<!-- palaia:begin — managed by palaia (Agent rules). Edit it there; changes here are reported, not kept. -->
…
<!-- palaia:end -->
```

Alles außerhalb davon gehört dir. Eine Datei, die palaia in einem Repository
anlegt, bleibt aus deinen Commits heraus: palaia trägt sie in die lokale
Ausschlussdatei dieses Repositorys ein, nie in `.gitignore`.

Wurde ein Block auf einem Computer von Hand geändert oder entfernt, lässt
palaia ihn, wie er ist, und zeigt ihn auf dem Tab **Computer**. Du
entscheidest auf diesem Computer:

```
palaia agents diff
palaia agents resolve ~/.codex/AGENTS.md --take-palaia
palaia agents resolve ~/.codex/AGENTS.md --keep-mine
```

`--take-palaia` schreibt die Version von palaia zurück; `--keep-mine`
behält deine und pausiert palaia für diese Datei, bis du wieder die Version
von palaia übernimmst.

## Hooks für jede App {#hooks-for-every-app}

Auf dem Tab **Hooks** fügst du Befehle hinzu, die deine Apps zu festen
Zeitpunkten ausführen: wenn eine Sitzung beginnt, bevor oder nachdem ein
Tool läuft, wenn der Agent stoppt. palaia richtet jeden Hook für jede App
ein, die du wählst und die diesen Zeitpunkt hat, im eigenen Format dieser
App.

Ein Hook ist ein Befehl, der auf deinem Computer läuft, daher **führt jeder
Computer einen neuen oder geänderten Hook erst aus, nachdem du ihn dort
freigegeben hast**:

```
palaia agents approve
```

zeigt dir jeden wartenden Hook mit seinem Befehl und fragt dich. Bis dahin
läuft die Version weiter, die du zuvor freigegeben hast, oder keine.

Codex führt einen Hook-Eintrag außerdem erst aus, wenn du ihm in `/hooks`
vertraust, und fragt erneut, wenn sich der Eintrag ändert:

- **Der eigene Eintrag von palaia**, der die Regeln zu Beginn einer Sitzung
  bringt, bleibt gleich, wenn sich deine Regeln, Texte oder Hooks ändern. Du
  vertraust ihm einmal pro Computer.
- **Der Eintrag jedes deiner eigenen Hooks** ändert sich, wenn du für ihn ein
  neues Ereignis, einen neuen Tool-Filter, einen neuen Befehl oder ein
  neues Zeitlimit freigibst. Codex fragt dich dann erneut und führt den Hook
  erst aus, wenn du dem neuen Eintrag vertraust.

## Einen Computer einrichten {#set-up-a-computer}

Installiere zuerst das kleine Programm `palaia` und melde den Computer an:
Öffne im Dashboard **Einstellungen › Geräte** und kopiere unter **Gerät
hinzufügen** die Zeile für das System des Computers in sein Terminal. Dann
führst du aus:

```
palaia agents setup
```

Es findet die Apps auf diesem Computer und fragt bei jeder, ob die Regeln
per Hook oder in der Datei kommen, ob palaia den Agententext schreiben
darf und, für jede Anweisungsdatei, die schon existiert, ob palaia seinen
Block hinzufügen darf. Ein Repository für seinen Projekttext registrierst
du so:

```
palaia agents repo add ~/code/my-project
```

Bei einer App, die ihre Regeln per Hook bekommt, bringt palaia die Dateien
auch zu Beginn einer Sitzung auf den neuesten Stand, wenn der letzte Sync
mehr als zehn Minuten her ist. Sonst, und wann immer
du willst, führst du `palaia agents sync` aus, von Hand oder aus deinem
eigenen Scheduler; `palaia agents status` zeigt jede Datei und jeden Hook
mit seinem Zustand. `palaia agents remove` entfernt alles, was palaia auf
diesem Computer hinzugefügt hat.

Um palaia auf einem Computer zu stoppen, ohne zu ihm hinzugehen, nutze
**Auf diesem Computer stoppen** auf dem Tab **Computer**: Bei seinem
nächsten Sync nimmt palaia dort seine Blöcke und Hooks heraus, und der
Computer bekommt keine Regeln, Dateien oder Hooks, bis du **Fortsetzen**
wählst. Führe dann auf ihm einmal `palaia agents sync` aus, um alles wieder
einzurichten. Das Stoppen entfernt dort auch deine Freigaben; gib deine
eigenen Hooks deshalb mit `palaia agents approve` neu frei.

## Lass deine KI die Regeln verwalten {#let-your-ai-manage-the-rules}

Mit eingeschalteten Admin-Tools kann eine KI-App Regeln, Projekte und Hooks
für dich auflisten, hinzufügen, ändern und entfernen, die Agententexte
schreiben und Regeln aus deinen alten Notizen importieren. Eine frühere
Version kann sie bei Regeln und Agententexten zurückholen, bei Projekten und
Hooks nicht. Jede
Änderung zeigt dir zuerst, was sich ändern wird, und wartet auf deine
Bestätigung. Siehe [Lass deine KI palaia verwalten](/manage-palaia/).
