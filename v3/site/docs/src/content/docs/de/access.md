---
title: Tool-Sets & Zugang
description: Wie weit dein Gedächtnis reicht, wer sich anmelden kann und was jedes verbundene Tool tatsächlich tun darf.
translated_from:
  _frontmatter: "930463ee16"
  _intro: "4dba5b2f72"
  where-your-hub-can-be-reached-from: "ca81b2ba9e"
  who-can-sign-in: "cd2bfdc79b"
  what-each-connected-tool-can-do: "cb41f509cf"
  tool-sets: "5e1f560994"
  apps-that-sign-in-with-your-account: "7055ef7015"
  if-something-looks-wrong: "8f4a392543"
---

Auf dieser Seite geht es um drei getrennte Fragen, und es hilft, sie
getrennt zu halten: **von wo** dein Hub erreichbar ist, **wer** sich
anmelden kann, um ihn zu verwalten, und **was** jedes einzelne verbundene
Tool tun darf, sobald es drin ist.

## Von wo dein Hub erreichbar ist {#where-your-hub-can-be-reached-from}

Das legst du bei der Ersteinrichtung fest und kannst es später im Dashboard
unter **Einstellungen › Zugang & Anmeldung** ändern:

- **Privat** — nur Geräte in deinem eigenen Netzwerk oder VPN. Nichts
  außerhalb davon kann ihn erreichen, Punkt. Das ist die sichere
  Voreinstellung und die richtige Wahl, wenn jede KI-App, die du nutzt,
  auch auf deinem eigenen Rechner oder in deinem Netzwerk läuft.
- **Cloud** — KI-Apps können sich aus dem Internet verbinden; das Dashboard
  bleibt privat. Für Tools, die sich vom Dienst einer Firma aus verbinden
  statt von deinem Gerät — eine Handy-App, ein Assistent im Web — und eine
  Adresse brauchen, die sie wirklich erreichen. Die Anmeldung schaltet sich
  im selben Moment ein; ohne sie lässt sich dein Gedächtnis nicht ins
  Internet stellen.
- **Öffentlich** — wie Cloud, und zusätzlich ist das Verwaltungs-Dashboard
  selbst aus dem Internet erreichbar, nicht nur der Verbindungspunkt deines
  Gedächtnisses. Bevor das erlaubt wird, läuft eine strengere Checkliste,
  und es ist in weniger Fällen die richtige Wahl als Cloud: Die meisten, die
  ihr Gedächtnis aus dem Internet erreichen wollen, brauchen nicht auch noch
  das Dashboard im Netz.

Was du auch wählst, [Deine KI verbinden](/connect/) sagt dir für jedes Tool
genau, was es braucht, um dich zu erreichen: Manchen reicht Privat, andere
brauchen den eingeschalteten Modus Cloud.

## Wer sich anmelden kann {#who-can-sign-in}

Das Dashboard selbst — der Bildschirm, auf dem du dein Gedächtnis
durchsiehst, Vorschläge annimmst, Tools hinzufügst und all das hier änderst
— hat eine eigene Anmeldung, getrennt von allem, womit sich eine KI-App
verbindet. Bei der Ersteinrichtung wird eine Person als Administrator
angelegt, direkt im Browser. palaia hat genau ein solches Konto: Um später
sein Passwort zu ändern, führ `palaia oauth set-password --username <name>`
dort aus, wo der Hub läuft (in Docker mit `docker exec -it palaia` davor),
oder verbinde stattdessen einen Anmeldedienst (GitHub oder das
OpenID Connect deiner Firma). Dann entscheidet die Freigabeliste dieses
Dienstes, wer sich anmelden darf.

## Was jedes verbundene Tool tun kann {#what-each-connected-tool-can-do}

Jede KI-App, die du verbindest, bekommt eine eigene, benannte Verbindung
— „Claude Code auf meinem Laptop“, „der Büro-Assistent“ — statt eines
gemeinsamen Passworts für alle. Jede lässt sich auf genau das beschränken,
was sie braucht:

- Welches Gedächtnis oder welche Gedächtnisse sie sehen kann, wenn du mehr
  als eins hast.
- Ob sie nur nachschlagen oder auch speichern und ändern darf.

![Die Seite KI-Apps: drei verbundene Apps mit Status und letzter Anfrage, darunter die Apps, die du noch verbinden kannst](./images/access-apps.webp)

Das zählt am meisten, wenn ein Tool an einer weniger vertrauenswürdigen
Stelle sitzt als dein eigener Laptop — ein geteilter Dienst, etwas, das du
gerade ausprobierst —, wo es zwar nachschlagen, aber nie etwas schreiben
soll. Entziehst du einer Verbindung den Zugriff, wirkt das sofort und
berührt keine der anderen.

## Tool-Sets {#tool-sets}

Ein Tool-Set legt fest, was eine KI-App sieht: welche Gedächtnisse, welche
[Add-ons](/marketplace/) und ob sie die Notizblock- und Telegram-Tools
bekommt. Jede App verbindet sich über eines. Eine App, die keines gewählt
hat, nutzt das Tool-Set **default**, das jedes Gedächtnis enthält; die
meisten Einrichtungen brauchen nur dieses.

Für ein weiteres öffne **Einstellungen › Erweitert › Tool-Sets** und klick
auf **Neues Tool-Set**. Sein Name in der Adresse wird Teil der Adresse
der App (`…/mcp/` gefolgt vom Namen) und lässt sich später nicht ändern. Im
Tool-Set hakst du an:

- **Gedächtnisse, die dieses Tool-Set sehen kann** und **Add-ons, die dieses
  Tool-Set nutzen kann**.
- **Notizblock-Tools einbeziehen**, für kurze geteilte Werte.
- **Telegram-Tools einbeziehen**, damit Apps mit diesem Tool-Set über deine
  Bots senden können, aber nur in den Chats, die [Telegram](/telegram/)
  diesem Tool-Set erlaubt.
- Unter **Einzelne Tools ausblenden** jedes Tool, das aus der Liste der App
  verschwinden soll.

Auch andere Seiten vergeben Dinge nach Tool-Set: wenn du ein Add-on
installierst (**Tool-Sets, die es bekommen**, sichtbar ab dem zweiten Tool-Set) und wenn du
festlegst, wer [Zugangsdaten](/credentials/) nutzen darf (**Wer sie nutzen
darf › Verbindungen von KI-Apps**). Änderst du ein Tool-Set, verbinden sich
die Apps daran neu.

## Apps, die sich mit deinem Konto anmelden {#apps-that-sign-in-with-your-account}

Apps, die sich aus dem Internet verbinden, etwa Claude und ChatGPT, melden
sich mit deinem palaia-Konto an, statt einen Schlüssel zu benutzen. Sobald
der Cloud-Zugang an ist, kann Claude Code das auch, über palaias
Cloud-Adresse (siehe [Claude Code CLI](/connect/clients/claude-code-cli/)).
Für so eine Anmeldung gibt es keinen Schlüssel zum Widerrufen. Jede
angemeldete App gilt auf der Seite **KI-Apps** als verbunden. Ihr Bereich
dort zeigt, wann sie sich angemeldet oder zuletzt etwas angefragt hat, und
bietet **Abmelden** an. Danach kann die App ihre Anmeldung nicht mehr
erneuern und hört auf zu lesen und zu speichern, sobald die aktuelle
abläuft, standardmäßig innerhalb von 15 Minuten.

Eine App bleibt nur angemeldet, wenn sie das beim ersten Verbinden verlangt
hat oder gar keine Anmeldeverfahren genannt hat. Claude, Claude Code, Codex
und die Erweiterung für Claude Desktop bleiben angemeldet. Eine App, die es
nicht verlangt hat, meldet sich jedes Mal neu an, wenn ihr Zugriff abläuft,
standardmäßig nach 15 Minuten.

## Wenn etwas falsch aussieht {#if-something-looks-wrong}

Den Verbindungsstatus eines Tools prüfen das Tool und dein Hub unabhängig
voneinander, und die beiden Prüfungen stimmen genau im Moment der Anmeldung
nicht immer überein: Ein Tool kann kurz „not connected“ melden, direkt bevor
es sich erfolgreich verbindet.
[Fehlerbehebung & FAQ](/troubleshooting/) behandelt das und die anderen
Ecken und Kanten, die man vorher kennen sollte.
