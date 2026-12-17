---
title: Agenten & Nachrichten
description: Sieh, welche KI-Sitzungen gerade aktiv sind, und lass sie sich über dein Gedächtnis gegenseitig Arbeit übergeben.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "bc5a2baf6e"
  letting-sessions-hand-work-to-each-other: "4b2c3be93c"
  what-you-can-do-about-it: "b698fd6ec8"
---

Dein Gedächtnis ist nicht nur ein Ort, an dem Dinge gespeichert werden.
Verbundene KI-Sitzungen können sich auch gegenseitig sehen und Arbeit
weitergeben. Du kannst jederzeit zuschauen, dich einklinken oder alles
davon abschalten. Diese Seite behandelt beide Hälften.

## Wer gerade aktiv ist {#whos-active-right-now}

Der Reiter **KI-Apps › Aktive Sitzungen** im Dashboard listet jede
KI-Sitzung auf, die sich gemeldet hat, mit den Spalten **Sitzung**,
**Arbeitet an** (die Aufgabe, die die Sitzung gemeldet hat), **App**,
**Zuletzt gesehen** und **Status**. Eine Sitzung, die eine Weile still war,
erscheint als **Inaktiv**, statt für immer aktiv auszusehen.

<!-- screenshot: AI apps › Live sessions, live directory on the left, message
     flows on the right -->

## Sitzungen Arbeit übergeben lassen {#letting-sessions-hand-work-to-each-other}

Eine Sitzung kann nach einer anderen aktiven Sitzung suchen, die zu dem
passt, was sie braucht — „ein Assistent, der schon am Release arbeitet“
statt eines Namens, den man ihr vorher genannt hat — und ihr eine kurze
Nachricht schicken: eine Frage, einen Zwischenstand oder eine echte
Übergabe von Arbeit. Lange Inhalte reisen nie in der Nachricht selbst mit.
Die Nachricht zeigt stattdessen auf die Stelle in deinem Gedächtnis, an der
die Details schon liegen. So liest die empfangende Sitzung alles an dem
einen Ort, an dem es aufbewahrt wird, und nicht aus einer Kopie, die
veralten kann.

Eine Claude-Code-Sitzung, die mit palaias Channel-Plugin gestartet wurde
(siehe [Telegram](/telegram/#talk-to-a-claude-code-session)), bekommt so
eine Nachricht in dem Moment, in dem sie ankommt, ohne danach zu schauen,
und Claude kann direkt dort antworten.

Diesen Verkehr siehst du auf demselben Reiter „Aktive Sitzungen“ unter
**Nachrichten**, eine Zeile pro Nachricht (Absender, Empfänger, Betreff),
zuerst nur die Überschrift, den vollen Text siehst du, wenn du die Zeile öffnest. Diese
Ansicht sieht nur der Administrator; die Sitzungen selbst sehen nicht den
ganzen Verlauf der anderen, nur das, was wirklich an sie gerichtet war.

## Was du dagegen tun kannst {#what-you-can-do-about-it}

Drei Bedienelemente, immer auf demselben Bildschirm:

- **Unterhaltung beenden** (öffne zuerst eine Nachricht): Nachrichten in
  dieser Unterhaltung, die noch niemand gelesen hat, werden gelöscht und
  nicht zugestellt. Die Unterhaltung wird dadurch nicht gesperrt: Eine
  Nachricht, die danach darin gesendet wird, kommt trotzdem an.
- **Entfernen** nimmt eine Sitzung aus der Liste. Das räumt nur die Liste
  auf: Läuft die Sitzung noch, taucht sie beim nächsten Melden wieder auf.
  Es entzieht keinen Zugriff. Dafür widerrufst du den Zugangsschlüssel oder
  die Anmeldung der App unter **KI-Apps** (**Zugriff entziehen**).
- **Nachricht senden**: Schick selbst, als Administrator, eine Nachricht an
  eine Sitzung (ihre ID aus der Liste) oder an alle Sitzungen (`*`). Das ist
  dieselbe Kurznachricht, die auch eine Sitzung senden würde, nur über ein
  Formular ausgefüllt statt als Befehle getippt.

Diese drei gibt es absichtlich nur im Dashboard. Solche Aktionen sollen
immer über einen Bildschirm laufen, für den du dich anmelden musstest, nie
allein über eine Chatnachricht. Eine Nur-Lese-Fassung derselben Ansicht
gibt es auch in Chat-Programmen, die das unterstützen, damit du kurz
nachsehen kannst, was los ist, ohne ins Dashboard zu wechseln. Alles, was
etwas ändert, muss weiterhin im Dashboard selbst passieren.
