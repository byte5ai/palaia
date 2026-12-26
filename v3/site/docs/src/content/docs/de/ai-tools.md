---
title: Die KI-Werkzeuge auf deinem palaia-Server nutzen
description: Lass palaia dein Gedächtnis mit Claude Code, Codex, Antigravity oder Grok Build aufräumen, angemeldet auf deinem Server mit deinem eigenen Tarif, oder mit einem API-Schlüssel.
translated_from:
  _frontmatter: "5ffea00879"
  _intro: "c3093c8288"
  which-tools: "88c6d05752"
  install-and-sign-in-from-the-dashboard: "5f88e50b7f"
  what-palaia-never-touches: "a7cff2003f"
  what-runs-cost: "cb1d89c4c4"
  if-something-doesnt-work: "11aedf0fbc"
---

palaia kann neue Notizen einsortieren und dein Gedächtnis im Hintergrund
aufräumen. Dafür braucht es ein Modell. Am besten nimmst du ein KI-Werkzeug, für
das du schon bezahlst, angemeldet **auf deinem palaia-Server** mit deinem
eigenen Tarif. Ein API-Schlüssel geht auch, dann bezahlst du den Anbieter
aber für jeden Lauf.

Du wählst unter **Einstellungen › Modell**. Ohne Modell räumt palaia
einfach nicht auf; alles andere funktioniert wie vorher. Bis du ein Modell
wählst oder „Nicht aufräumen“ antwortest, erinnert dich die Übersicht daran,
und ihr Knopf **Einrichten** öffnet **Aufräumen einrichten**: das Modell,
dann wann jedes Gedächtnis aufgeräumt wird, dann was jetzt passiert. Ist
das gewählte KI-Werkzeug abgemeldet oder nicht mehr da, oder hat der
API-Schlüssel sein Monatslimit erreicht, warnt dich die Übersicht, und
**Beheben** führt zurück zum Modell.

## Welche Tools {#which-tools}

| Tool | Anmeldung | Hinweise |
|---|---|---|
| Claude Code (Anthropic) | dein Claude-Tarif | verlangt 4 GB Arbeitsspeicher auf dem Server |
| Codex (OpenAI) | dein ChatGPT-Tarif | braucht eingeschaltete Geräte-Anmeldung, siehe unten |
| Antigravity (Google) | dein Google-Konto | Abmelden geht nur in Antigravity selbst |
| Grok Build (xAI) | dein Grok-Tarif | braucht ein neueres Linux (glibc 2.28 oder neuer) |

Alle vier laufen auf Linux-Servern mit Intel/AMD- (x86-64) oder ARM-
(arm64) Prozessoren, auch auf einem Raspberry Pi.

## Im Dashboard installieren und anmelden {#install-and-sign-in-from-the-dashboard}

Öffne **Einstellungen › KI-Werkzeuge**. Jedes Tool hat eine Zeile:

- **Nicht installiert**: *Installieren* führt den offiziellen Installer des
  Tools auf deinem Server aus. Du siehst seine Ausgabe, während er läuft.
- **Nicht angemeldet**: *Anmelden* öffnet ein kleines Terminalfenster, in
  dem nur die eigene Anmeldung des Tools läuft. Das Tool gibt einen Link und
  oft einen Code aus. palaia macht aus dem Link einen Knopf und zeigt den
  Code groß mit einem Kopierknopf an: Öffne den Link, melde dich mit deinem
  Konto an, gib den Code ein. Bei Claude Code und Antigravity zeigt der
  Browser danach einen Code, den du zurück ins Terminalfenster einfügst.
  Das Fenster schließt sich, wenn die Anmeldung fertig ist, spätestens nach
  15 Minuten.
- **Angemeldet**: Die Zeile zeigt deinen Tarif. *Abmelden* führt die eigene
  Abmeldung des Tools aus.
- **Anmeldung nicht geprüft**: palaia konnte die Anmeldung gerade nicht
  prüfen, zum Beispiel weil die Prüfung zu lange gedauert hat. Gut möglich,
  dass es angemeldet ist. *Erneut prüfen* fragt noch einmal; bis diese
  Prüfung klappt, kannst du das Tool nicht als Modell für palaia wählen.
- **Wird geprüft**: palaia stellt sicher, dass sich das Tool beschränken
  lässt, bevor es angeboten wird (siehe unten). Das läuft nach der ersten
  Anmeldung und nach jedem Update des Tools und dauert bis zu 5 Minuten.
- **Prüfung nicht fertig**: Die Prüfung ist ohne Ergebnis abgebrochen, nach
  ihren 5 Minuten oder an der Nutzungsgrenze des Tools. palaia versucht es
  nach 10 Minuten erneut; *Erneut prüfen* in der Zeile startet sie sofort.
- **Nicht nutzbar**: Das Tool hat bei der Prüfung etwas getan, was es nicht
  tun sollte. palaia bietet es nicht an.

**Codex:** Bevor du dich anmeldest, schalte in den Sicherheitseinstellungen
deines ChatGPT-Kontos *device code sign-in* ein, sonst wird die Anmeldung
abgelehnt.

**Grok Build:** palaia hält seine eigene Grok-Anmeldung getrennt von der,
die du auf dem Server vielleicht schon nutzt, weil sich Grok nur so
beschränken lässt. Melde dich einmal über das Dashboard an, auch wenn du
Grok dort schon nutzt: Wähl im Anmeldefenster *Sign in with Grok*
(Pfeiltasten, dann Enter) und öffne den Link; auf der Seite kann Cursor
stehen. Wegen dieser Auswahl kann eine KI-App Grok Build nicht für dich
anmelden.

**Aus deiner KI-App:** Eine App, der du erlaubt hast,
[palaia zu verwalten](/manage-palaia/), kann das Gleiche für dich tun. Bitte
sie zum Beispiel, Claude Code anzumelden: Sie gibt dir den Link und den
Code, und bei Claude Code und Antigravity fragt sie danach nach dem Code,
den dir der Browser zeigt. Dein Passwort oder die Anmeldedaten des Tools
sieht sie nie.

Schickt eine [Netzwerkroute](/network-route/) ein Tool über einen Proxy oder
einen Exit-Node, steht in seiner Zeile, ob palaia jeden anderen Weg ins Internet
sperren kann. Ein Tool, dessen Route nicht funktioniert, wird nicht gestartet.

Die Zeilen erscheinen nur, wenn palaia mit dem Installer
(`get.palaia.ai`) oder dem Raspberry-Pi-Image installiert wurde. Bei Docker
Compose, Synology oder einem App-Store gibt es auf dem Server nichts zum
Anmelden; nimm dort einen API-Schlüssel.

## Was palaia nie anfasst {#what-palaia-never-touches}

- **Deine Anmeldungen.** Jedes Tool behält seine eigene Anmeldung dort, wo
  es sie immer hat. palaia fragt nie nach einem Passwort, Token oder einer
  Sitzung dieser Tools, liest, kopiert oder speichert sie nicht, und nichts
  aus dem Anmeldefenster wird gespeichert oder protokolliert.
- **Deine Dateien und Einstellungen.** Jeder Lauf startet das Tool in einem
  leeren Ordner, mit allen eingebauten Fähigkeiten ausgeschaltet: keine
  Befehle, kein Dateizugriff, kein Web, keine deiner eigenen Einstellungen,
  Plugins oder anderen Verbindungen. Das Einzige, was es nutzen kann, ist
  dein palaia-Gedächtnis, über einen Passierschein, der nur für diesen
  einen Lauf gilt und nur zum Einsortieren und Aufräumen.
- **Alles, woran sich ein Tool nicht hält.** Bevor eine Version eines Tools
  zum ersten Mal genutzt wird, bittet palaia es, einen Befehl auszuführen
  und eine Datei zu schreiben. Passiert dabei irgendetwas, wird das Tool
  nicht angeboten. Diese Prüfung kostet pro Version eines Tools eine kleine
  Anfrage auf deinem Tarif.

Das erledigt ein kleiner Helfer auf dem Server. Der Installer richtet ihn
ein (überspring ihn mit `PALAIA_NO_AI_TOOLS=1`; spätere Durchläufe und
Updates merken sich das). Er läuft als der Benutzer, der palaia installiert
hat, und findet so die Tools, bei denen dieser Benutzer schon angemeldet
ist; installierst du als `root`, läuft er als eigener Benutzer ohne
besondere Rechte. Auf einem Server, den palaia
[abgesichert](/install/#a-new-server) hat, läuft er immer als eigener
Benutzer: Tools, die du unter deinem Konto installiert hattest, werden für
ihn noch einmal installiert, und die Übersicht und diese Seite nennen die
Tools, bei denen du dich erneut anmelden musst, denn deine eigenen
Anmeldungen bleiben bei deinem Konto. Er hat keinen Netzwerk-Port; nur
palaia kann mit ihm sprechen.

## Was Läufe kosten {#what-runs-cost}

- **Mit deinem Tarif:** nichts extra. Aber jeder Lauf zählt auf dieselben
  Nutzungsgrenzen wie deine eigene Nutzung des Tools. Ist eine Grenze
  erreicht, hört palaia sauber auf und versucht es später noch einmal.
- **Mit einem API-Schlüssel:** Der Anbieter berechnet jeden Lauf. palaia
  zeigt die Kosten des laufenden Monats, gezählt aus dem, was der Anbieter
  meldet, und hört auf, wenn das monatliche Limit erreicht ist, das du
  festgelegt hast. Unterstützt werden: Anthropic, OpenAI, Google Gemini,
  xAI und jeder Dienst, der die API von OpenAI spricht (auch ein Modell, das
  auf deinem eigenen Computer läuft). Der Schlüssel kommt in palaias
  verschlüsselten Geheimnis-Speicher und wird nie wieder angezeigt. Kann
  palaia nicht lesen, was über den Schlüssel ausgegeben wurde, macht es
  damit keine Läufe, bis es das wieder kann, und **Einstellungen › Modell**
  sagt das.

## Wenn etwas nicht funktioniert {#if-something-doesnt-work}

- **Keine Zeilen unter Einstellungen › KI-Werkzeuge:** Dieses palaia hat
  keinen Helfer. Führ den Installer noch einmal mit `PALAIA_NO_AI_TOOLS=0`
  aus, oder nimm einen API-Schlüssel.
- **Der Anmeldelink funktioniert nicht:** Anmeldelinks gelten nur kurz.
  Schließ das Fenster und starte *Anmelden* noch einmal.
- **Das Anmeldefenster hat mit einer Meldung über zu viel Ausgabe
  aufgehört:** Eine Anmeldung, die viel mehr ausgibt, als eine Anmeldung je
  tut, wird gestoppt. Starte *Anmelden* noch einmal.
- **„Nicht nutzbar“:** Aktualisiere das Tool (noch einmal *Installieren*)
  und wähle *Erneut prüfen*. Bleibt es dabei, nimm ein anderes Tool oder
  einen API-Schlüssel.
