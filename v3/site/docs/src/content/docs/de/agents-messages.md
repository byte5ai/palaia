---
title: Agenten & Nachrichten
description: Sieh, welche KI-Sitzungen gerade aktiv sind, und lass sie sich über dein Gedächtnis gegenseitig Arbeit übergeben.
translated_from:
  _frontmatter: "17f8114202"
  _intro: "4eada4495d"
  whos-active-right-now: "76dd3a750e"
  letting-sessions-hand-work-to-each-other: "a40bd9d029"
  what-you-can-do-about-it: "f76bdfd1dc"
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

![Aktive Sitzungen unter KI-Apps: drei Sitzungen und woran sie arbeiten, darunter die Nachrichten zwischen ihnen](./images/agents-sessions.webp)

## Sitzungen Arbeit übergeben lassen {#letting-sessions-hand-work-to-each-other}

Eine Sitzung kann nach einer anderen aktiven Sitzung suchen, die zu dem
passt, was sie braucht — „ein Assistent, der schon am Release arbeitet“
statt eines Namens, den man ihr vorher genannt hat — und ihr eine kurze
Nachricht schicken: eine Frage, einen Zwischenstand oder eine echte
Übergabe von Arbeit. Lange Inhalte reisen nie in der Nachricht selbst mit.
Die Nachricht zeigt stattdessen auf die Stelle in deinem Gedächtnis, an der
die Details schon liegen. So liest die empfangende Sitzung alles an dem
einen Ort, an dem es aufbewahrt wird, und nicht aus einer Kopie, die
veralten kann. Eine Nachricht
bleibt 24 Stunden erhalten (der Absender kann bis zu sieben Tage verlangen)
und wird dann gelöscht, ob gelesen oder nicht.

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
- **Entfernen** (der Papierkorb-Knopf) nimmt eine Sitzung aus der Liste. Ihre ID gilt dann nicht
  mehr: Sie kann sich nicht mehr melden und nicht mehr lesen, was an sie
  geschickt wurde. Läuft sie noch, kann sie sich neu registrieren und
  erscheint dann mit einer neuen ID. Entfernen entzieht keinen Zugriff. Dafür widerrufst du den Zugangsschlüssel oder
  die Anmeldung der App unter **KI-Apps** (**Zugriff entziehen**).
- **Nachricht senden**: Schick selbst, als Administrator, eine Nachricht an
  eine Sitzung (ihre ID aus der Liste) oder an alle Sitzungen (`*`). Das ist
  dieselbe Kurznachricht, die auch eine Sitzung senden würde, nur über ein
  Formular ausgefüllt statt als Befehle getippt. Eine Nachricht an alle
  Sitzungen wird abgelehnt, wenn mehr als 20 sie bekämen.

Eine App, die [palaia verwalten](/manage-palaia/) darf, kann diese drei
Dinge auch für dich tun. Dieselbe Ansicht gibt es außerdem in
Chat-Programmen, die das unterstützen: Sie zeigt die Sitzungen und die
Überschriften der Nachrichten, und eine Sitzung kann von dort eine Nachricht
senden. Eine Unterhaltung beenden oder eine Sitzung entfernen geht dort
nicht; dafür führt sie dich ins Dashboard.
