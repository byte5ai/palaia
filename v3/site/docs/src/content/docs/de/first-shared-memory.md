---
title: Dein erstes gemeinsames Gedächtnis
description: Installieren, zwei KI-Apps verbinden und zusehen, wie sie sich ein Wissen teilen — der ganze Sinn, in einem Durchgang.
translated_from:
  _frontmatter: "f00c3b9b31"
  _intro: "417bc2f9b9"
  1-install-about-five-minutes: "09d334533e"
  2-connect-your-first-ai-tool: "07623c19fa"
  3-connect-a-second-different-ai-tool: "b1f286fe80"
  4-what-just-happened: "5ef374dd8a"
---

Dafür gibt es palaia: Zwei verschiedene KI-Apps bekommen dieselbe Frage und
geben dieselbe Antwort — weil sie sich ein Gedächtnis teilen, statt jedes Mal
bei null anzufangen. Fünfzehn Minuten von Anfang bis Ende, die meiste Zeit
davon wartest du auf Downloads.

## 1. Installieren (etwa fünf Minuten) {#1-install-about-five-minutes}

Folge [Installieren](/install/), falls du das noch nicht getan hast: ein
Befehl, danach legt die Einrichtung im Browser dein erstes Gedächtnis an.
Dieser Durchgang geht davon aus, dass du ihm einen Namen gegeben hast, den du
wiedererkennst, etwa „work“ oder „home“.

## 2. Deine erste KI-App verbinden {#2-connect-your-first-ai-tool}

Wähl eine aus [Deine KI verbinden](/connect/) — [Claude Code
CLI](/connect/clients/claude-code-cli/) ist ein guter Anfang, wenn du es
schon installiert hast. Öffne im Dashboard **KI-Apps** und klick neben
Claude Code CLI auf **Verbinden**. Das Fenster zeigt dir einen Schritt nach
dem anderen, schon mit der Adresse deines eigenen Hubs ausgefüllt:

- **Mit eingeschaltetem Cloud-Zugang** meldet sich Claude Code mit deinem
  palaia-Konto an. Füg die Zeilen aus dem Fenster in ein Terminal ein und
  drück Enter. Dein Browser öffnet sich: Melde dich an und klick auf
  **Erlauben**. Es gibt keinen Schlüssel zu kopieren.
- **Ohne Cloud-Zugang** klickst du auf **Zugangsschlüssel erstellen** und
  fügst dann den Befehl aus dem Fenster in ein Terminal ein. Der Schlüssel
  steckt schon darin, und palaia zeigt ihn nur ein einziges Mal.

Das Fenster zeigt „Warte auf Claude Code CLI …“, bis palaia davon hört, dann
**Verbunden**. Frag Claude Code jetzt, was es in deinem palaia-Gedächtnis
findet. Es sollte sagen, dass die Verbindung steht und dein Gedächtnis noch
leer ist — das ist so gewollt, du hast ja noch nichts gespeichert.

Gib ihm jetzt etwas, das sich zu behalten lohnt:

> Wir nennen dieses Projekt „Fieldnotes“. Commit-Nachrichten beginnen mit der
> Ticketnummer in eckigen Klammern, etwa `[FN-42] fix the export bug`. Darauf
> haben wir uns geeinigt, nachdem ein PR ohne Nummer gemergt wurde und
> niemand sagen konnte, zu welchem Release er gehört.

Ein gut verbundenes Tool speichert das von selbst, in derselben Antwort,
ohne dass du darum bittest. Falls nicht, kannst du direkt sagen: „Bitte
speichere das.“

## 3. Eine zweite, andere KI-App verbinden {#3-connect-a-second-different-ai-tool}

Darauf kommt es an — ein Gedächtnis, das nur ein Tool nutzt, sind bloß die
Notizen dieses Tools. Wähl ein *anderes* Tool aus derselben Liste —
[Codex](/connect/clients/codex/) passt gut als zweites, wenn das erste
Claude Code war, oder nimm irgendein anderes aus der Liste. Gleiches Muster:
Klick auf der Seite **KI-Apps** daneben auf **Verbinden** und folge dem
Schritt im Fenster (die Seite jedes Tools unter
[Deine KI verbinden](/connect/) hat die Einzelheiten).

Frag es dann etwas, das dem ersten Tool nie direkt gesagt wurde:

> Was weißt du über das Format der Commit-Nachrichten im Projekt Fieldnotes?

Wenn die Verbindung klappt, antwortet es richtig — `[FN-42] fix the export
bug` — obwohl *dieses* Tool das Gespräch nie gesehen hat. Es hat es
gefunden, weil das erste Tool es gespeichert hat und beide Tools auf
dasselbe Gedächtnis zeigen.

## 4. Was gerade passiert ist {#4-what-just-happened}

Zwischen den beiden Tools wurde nichts kopiert. Es gibt ein Gedächtnis;
beide Tools haben direkt daraus gelesen und hineingeschrieben, über ihre
eigene Verbindung, genau dann, wenn sie es gebraucht haben. Füg morgen ein
drittes Tool hinzu, und es weiß von Anfang an alles, was die ersten beiden
ihm beigebracht haben.

![Die Seite Gedächtnisse mit der geöffneten Notiz Fieldnotes: in der Mitte der Text, rechts Felder, Links und Verlauf](./images/first-memory-note.webp)

Wie es weitergeht:

- [Dein Gedächtnis](/memory/) erklärt, was genau passiert, wenn etwas
  gespeichert wird, und wie du selbst darin stöberst.
- [Dein bisheriges Gedächtnis mitbringen](/bring-your-memory/) holt, was
  deine anderen KI-Apps und Notiz-Apps sich gemerkt haben, nach palaia. Ein
  KI-Assistent, der palaia für dich einrichtet, fragt am Ende einmal danach;
  jede verbundene KI-App startet es, wenn du sagst: „Hol mein altes
  Gedächtnis nach palaia“.
- [Bring ihm bei, selbst nachzuschlagen und zu speichern](/connect/) (die
  Verbindungsseite jedes Tools hat diesen Abschnitt) macht das Verhalten
  oben automatisch, statt dass du jedes Mal darum bitten musst.
- [Fehlerbehebung & FAQ](/troubleshooting/) sagt dir, was du prüfen kannst,
  wenn Schritt 2 oder 3 nicht so lief, wie diese Seite es beschreibt.
